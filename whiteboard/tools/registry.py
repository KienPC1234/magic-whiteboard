"""Unified tool specification registry, validation, and deduplication policy."""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from whiteboard.agent_policy import (
    READ_TOOLS,
    STABLE_READ_TOOLS,
    TOOL_GROUPS,
)
from whiteboard.agent_tool_schemas import TOOL_SCHEMAS

DedupPolicy = Literal["stable_read", "revision_read", "idempotent_write", "never"]
RetryPolicy = Literal["none", "transient_only"]

RENDER_ACK_TOOLS: frozenset[str] = frozenset({
    "add_formula",
    "add_text",
    "add_sticky",
    "add_shape",
    "add_flowchart",
    "add_mermaid_diagram",
    "add_arrow",
    "add_plot",
    "add_python_figure",
    "add_simulation",
    "annotate_selection",
    "highlight_region",
    "set_simulation_params",
    "update_element",
})

PAUSE_EXECUTION_TOOLS: frozenset[str] = frozenset({
    "ask_student",
})

TOOL_TIMEOUT_OVERRIDES: dict[str, float] = {
    "verify_math_python": 30.0,
    "inspect_board_visual": 20.0,
    "add_simulation": 15.0,
    "add_plot": 15.0,
    "search_documents": 15.0,
}

DEFAULT_READ_TIMEOUT_SECONDS = 10.0
DEFAULT_WRITE_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class ToolSpec:
    """Metadata and execution contract for a single agent tool."""

    name: str
    category: str
    schema: dict[str, Any]
    mutates_state: bool
    dedup_policy: DedupPolicy
    retry_policy: RetryPolicy
    timeout_seconds: float
    requires_render_ack: bool
    pauses_execution: bool


def _validate_schema_structure(schema: Any) -> str:
    """Validate an OpenAI function tool schema and return its function name."""
    if not isinstance(schema, dict):
        raise TypeError(f"Tool schema must be a dict, got {type(schema).__name__}")
    if schema.get("type") != "function":
        raise ValueError(f"Tool schema type must be 'function', got {schema.get('type')!r}")
    fn = schema.get("function")
    if not isinstance(fn, dict):
        raise TypeError("Tool schema must contain a 'function' dict")
    name = fn.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"Tool schema function.name must be a non-empty string, got {name!r}")
    params = fn.get("parameters")
    if not isinstance(params, dict):
        raise TypeError(f"Tool '{name}' must define a 'parameters' dict")
    if params.get("type") != "object":
        raise ValueError(f"Tool '{name}' parameters.type must be 'object', got {params.get('type')!r}")
    if "properties" in params and not isinstance(params["properties"], dict):
        raise ValueError(f"Tool '{name}' parameters.properties must be a dict")
    if "required" in params and not isinstance(params["required"], list):
        raise ValueError(f"Tool '{name}' parameters.required must be a list")
    return name


def validate_registry(
    schemas: list[dict[str, Any]] | None = None,
    groups: dict[str, tuple[str, ...]] | None = None,
) -> None:
    """Validate tool schemas and group mappings for consistency and uniqueness.

    Raises TypeError/ValueError on duplicate tool names, invalid OpenAI function schemas,
    orphan group entries, or ungrouped schemas.
    """
    target_schemas = TOOL_SCHEMAS if schemas is None else schemas
    target_groups = TOOL_GROUPS if groups is None else groups

    schema_names: list[str] = []
    seen_schemas: set[str] = set()
    for schema in target_schemas:
        name = _validate_schema_structure(schema)
        if name in seen_schemas:
            raise ValueError(f"Duplicate tool name in schemas: '{name}'")
        seen_schemas.add(name)
        schema_names.append(name)

    group_names: set[str] = set()
    for group_name, tool_names in target_groups.items():
        for tool_name in tool_names:
            if tool_name in group_names:
                raise ValueError(
                    f"Tool '{tool_name}' appears in multiple groups (duplicate in '{group_name}')"
                )
            group_names.add(tool_name)

    orphan_group_entries = sorted(group_names - seen_schemas)
    if orphan_group_entries:
        raise ValueError(
            f"Tools listed in TOOL_GROUPS but missing from TOOL_SCHEMAS: {orphan_group_entries}"
        )

    ungrouped_schemas = sorted(set(schema_names) - group_names)
    if ungrouped_schemas:
        raise ValueError(
            f"Tools defined in TOOL_SCHEMAS but missing from TOOL_GROUPS: {ungrouped_schemas}"
        )


def _matches_json_type(value: Any, expected_type: str) -> bool:
    if expected_type == "null":
        return value is None
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def _validate_value(value: Any, prop_schema: dict[str, Any], path: str) -> str | None:
    if isinstance(value, float) and not math.isfinite(value):
        return f"Parameter '{path}' must be a finite number."
    expected = prop_schema.get("type")
    if isinstance(expected, str):
        if not _matches_json_type(value, expected):
            return f"Parameter '{path}' must be of type '{expected}', got {type(value).__name__}"
    elif isinstance(expected, list) and not any(_matches_json_type(value, t) for t in expected):
        return (
            f"Parameter '{path}' must be one of types {expected}, "
            f"got {type(value).__name__}"
        )

    if "enum" in prop_schema and value not in prop_schema["enum"]:
        return f"Parameter '{path}' must be one of {prop_schema['enum']}, got {value!r}"

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in prop_schema and value < prop_schema["minimum"]:
            return f"Parameter '{path}' must be >= {prop_schema['minimum']}, got {value}"
        if "maximum" in prop_schema and value > prop_schema["maximum"]:
            return f"Parameter '{path}' must be <= {prop_schema['maximum']}, got {value}"

    if isinstance(value, list) and isinstance(prop_schema.get("items"), dict):
        item_schema = prop_schema["items"]
        for idx, item in enumerate(value):
            err = _validate_value(item, item_schema, f"{path}[{idx}]")
            if err is not None:
                return err

    if isinstance(value, dict):
        nested_props = prop_schema.get("properties")
        nested_required = prop_schema.get("required")
        if isinstance(nested_required, list):
            for req in nested_required:
                if req not in value or value[req] is None:
                    return f"Missing required parameter '{path}.{req}'"
        if isinstance(nested_props, dict):
            for key, subval in value.items():
                if key in nested_props and isinstance(nested_props[key], dict):
                    err = _validate_value(subval, nested_props[key], f"{path}.{key}")
                    if err is not None:
                        return err

    return None


def _build_spec(name: str, category: str, schema: dict[str, Any]) -> ToolSpec:
    if name in STABLE_READ_TOOLS:
        dedup_policy: DedupPolicy = "stable_read"
        mutates_state = False
        retry_policy: RetryPolicy = "transient_only"
        default_timeout = DEFAULT_READ_TIMEOUT_SECONDS
    elif name in READ_TOOLS:
        dedup_policy = "revision_read"
        mutates_state = False
        retry_policy = "transient_only"
        default_timeout = DEFAULT_READ_TIMEOUT_SECONDS
    else:
        dedup_policy = "never"
        mutates_state = True
        retry_policy = "none"
        default_timeout = DEFAULT_WRITE_TIMEOUT_SECONDS

    return ToolSpec(
        name=name,
        category=category,
        schema=schema,
        mutates_state=mutates_state,
        dedup_policy=dedup_policy,
        retry_policy=retry_policy,
        timeout_seconds=TOOL_TIMEOUT_OVERRIDES.get(name, default_timeout),
        requires_render_ack=name in RENDER_ACK_TOOLS,
        pauses_execution=name in PAUSE_EXECUTION_TOOLS,
    )


class ToolRegistry:
    """Validated registry of all Magic Whiteboard agent tools."""

    def __init__(
        self,
        schemas: list[dict[str, Any]],
        groups: dict[str, tuple[str, ...]],
    ) -> None:
        validate_registry(schemas, groups)
        category_by_name = {
            tool_name: group_name
            for group_name, tool_names in groups.items()
            for tool_name in tool_names
        }
        self._specs: dict[str, ToolSpec] = {}
        for schema in schemas:
            name = schema["function"]["name"]
            self._specs[name] = _build_spec(name, category_by_name[name], schema)

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    def __contains__(self, name: object) -> bool:
        return name in self._specs

    def __iter__(self) -> Iterator[ToolSpec]:
        return iter(self._specs.values())

    def __len__(self) -> int:
        return len(self._specs)

    def all_specs(self) -> tuple[ToolSpec, ...]:
        return tuple(self._specs.values())

    def specs_by_category(self, category: str) -> tuple[ToolSpec, ...]:
        return tuple(spec for spec in self._specs.values() if spec.category == category)

    def schemas(self) -> list[dict[str, Any]]:
        return [spec.schema for spec in self._specs.values()]


TOOL_REGISTRY = ToolRegistry(TOOL_SCHEMAS, TOOL_GROUPS)


def get_tool_spec(name: str) -> ToolSpec | None:
    """Return the ToolSpec for a tool name, or None if unregistered."""
    return TOOL_REGISTRY.get(name)


def validate_tool_args(name: str, args: dict[str, Any]) -> tuple[bool, str | None]:
    """Validate tool call arguments against the registered OpenAI JSON schema."""
    spec = TOOL_REGISTRY.get(name)
    if spec is None:
        return False, f"Unknown tool: '{name}'"
    if not isinstance(args, dict):
        return False, f"Tool '{name}' arguments must be a dict, got {type(args).__name__}"

    params = spec.schema["function"]["parameters"]
    required = params.get("required") or []
    properties = params.get("properties") or {}

    for key in required:
        if key not in args or args[key] is None:
            return False, f"Tool '{name}' missing required parameter '{key}'"

    for key, value in args.items():
        prop_schema = properties.get(key)
        if isinstance(prop_schema, dict):
            err = _validate_value(value, prop_schema, key)
            if err is not None:
                return False, f"Tool '{name}': {err}"

    return True, None


def call_dedup_key(
    name: str,
    args: dict[str, Any],
    state_revision: int,
) -> tuple[str, str, int] | None:
    """Compute a deduplication key for a tool call, or None if it must always execute.

    - ``stable_read``: invariant across revisions -> ``(name, canonical_args, 0)``.
    - ``revision_read``: scoped to board state revision -> ``(name, canonical_args, state_revision)``.
    - ``never`` (all mutating tools): returns ``None``.
    """
    spec = TOOL_REGISTRY.get(name)
    if spec is None or spec.dedup_policy == "never":
        return None
    canonical_args = json.dumps(args, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    if spec.dedup_policy == "stable_read":
        return (name, canonical_args, 0)
    if spec.dedup_policy == "revision_read":
        return (name, canonical_args, state_revision)
    return None
