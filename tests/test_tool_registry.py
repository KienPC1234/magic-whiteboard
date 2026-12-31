"""Tests for the unified tool registry, schema validation, and dedup policy."""

from __future__ import annotations

import copy

import pytest

from whiteboard.agent_policy import (
    LOAD_TOOLS,
    MUTATION_TOOLS,
    READ_TOOLS,
    STABLE_READ_TOOLS,
    TOOL_GROUPS,
    available_tools,
    history_messages,
    initial_tool_groups,
    short_text,
)
from whiteboard.agent_tool_schemas import TOOL_SCHEMAS
from whiteboard.tools import (
    TOOL_REGISTRY,
    call_dedup_key,
    get_tool_spec,
    validate_registry,
    validate_tool_args,
)
from whiteboard.tools.executor import TOOL_HANDLERS, build_handler_registry


def test_no_duplicate_tool_names_in_schemas() -> None:
    names = [schema["function"]["name"] for schema in TOOL_SCHEMAS]
    assert len(names) == len(set(names)), f"Duplicate tools found: {[n for n in names if names.count(n) > 1]}"
    assert names.count("ask_student") == 1


def test_validate_registry_passes_for_default_config() -> None:
    validate_registry()
    assert len(TOOL_REGISTRY) == len(TOOL_SCHEMAS)


def test_executable_catalog_matches_the_schema_registry() -> None:
    assert TOOL_HANDLERS.keys() == {spec.name for spec in TOOL_REGISTRY}
    name, handler = next(iter(TOOL_HANDLERS.items()))
    with pytest.raises(ValueError, match="Duplicate tool handler"):
        build_handler_registry(TOOL_HANDLERS, {name: handler})
    with pytest.raises(ValueError, match="Missing"):
        build_handler_registry({name: handler})


def test_validate_registry_rejects_duplicate_schema() -> None:
    dup_schemas = list(TOOL_SCHEMAS) + [copy.deepcopy(TOOL_SCHEMAS[0])]
    with pytest.raises(ValueError, match="Duplicate tool name"):
        validate_registry(dup_schemas, TOOL_GROUPS)


def test_validate_registry_rejects_invalid_schema_structure() -> None:
    bad_type = [{"type": "tool", "function": {"name": "x", "parameters": {"type": "object"}}}]
    with pytest.raises(ValueError, match="type must be 'function'"):
        validate_registry(bad_type, {"board": ("x",)})

    bad_params = [{"type": "function", "function": {"name": "x", "parameters": {"type": "array"}}}]
    with pytest.raises(ValueError, match="parameters.type must be 'object'"):
        validate_registry(bad_params, {"board": ("x",)})


def test_validate_registry_rejects_orphan_and_ungrouped_tools() -> None:
    extra_group = dict(TOOL_GROUPS)
    extra_group["board"] = extra_group["board"] + ("ghost_tool",)
    with pytest.raises(ValueError, match="missing from TOOL_SCHEMAS"):
        validate_registry(TOOL_SCHEMAS, extra_group)

    trimmed_group = dict(TOOL_GROUPS)
    trimmed_group["compute"] = ()
    with pytest.raises(ValueError, match="missing from TOOL_GROUPS"):
        validate_registry(TOOL_SCHEMAS, trimmed_group)


def test_tool_groups_and_registry_stay_in_sync() -> None:
    group_tools = {name for names in TOOL_GROUPS.values() for name in names}
    registry_tools = {spec.name for spec in TOOL_REGISTRY}
    assert group_tools == registry_tools


def test_ask_student_spec() -> None:
    spec = get_tool_spec("ask_student")
    assert spec is not None
    assert spec.pauses_execution is True
    assert spec.dedup_policy == "never"
    assert spec.mutates_state is True
    assert spec.category == "study"


def test_render_ack_flags() -> None:
    expected_render_ack = {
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
        "update_element",
        "set_simulation_params",
    }
    actual_render_ack = {spec.name for spec in TOOL_REGISTRY if spec.requires_render_ack}
    assert actual_render_ack == expected_render_ack


def test_dedup_key_never_deduplicates_mutations() -> None:
    assert call_dedup_key("update_element", {"elementId": "A", "x": 100}, state_revision=1) is None
    assert call_dedup_key("update_element", {"elementId": "A", "x": 500}, state_revision=2) is None
    assert call_dedup_key("update_element", {"elementId": "A", "x": 100}, state_revision=3) is None

    for name in MUTATION_TOOLS:
        assert call_dedup_key(name, {}, state_revision=42) is None, f"Mutating tool '{name}' must return None"


def test_dedup_key_revision_read_tracks_state_revision() -> None:
    k1 = call_dedup_key("get_board_state", {"kind": "formula"}, state_revision=1)
    k2 = call_dedup_key("get_board_state", {"kind": "formula"}, state_revision=2)
    assert k1 is not None and k2 is not None
    assert k1 != k2
    assert k1[2] == 1
    assert k2[2] == 2


def test_dedup_key_stable_read_invariant_across_revisions() -> None:
    for name in STABLE_READ_TOOLS:
        k1 = call_dedup_key(name, {"subject": "math"}, state_revision=1)
        k2 = call_dedup_key(name, {"subject": "math"}, state_revision=99)
        assert k1 is not None and k2 is not None
        assert k1 == k2
        assert k1[2] == 0

    k_order_a = call_dedup_key("get_simulation_catalog", {"a": 1, "b": 2}, state_revision=5)
    k_order_b = call_dedup_key("get_simulation_catalog", {"b": 2, "a": 1}, state_revision=5)
    assert k_order_a == k_order_b


def test_validate_tool_args_cases() -> None:
    ok, err = validate_tool_args("add_formula", {"latex": "x^2 + 1", "x": 10, "y": 20.5})
    assert ok is True and err is None

    ok, err = validate_tool_args("add_formula", {"x": 10})
    assert ok is False and err is not None and "latex" in err

    ok, err = validate_tool_args("get_board_state", {"limit": "10"})
    assert ok is False and err is not None and "integer" in err

    ok, err = validate_tool_args("get_board_state", {"limit": True})
    assert ok is False and err is not None and "integer" in err

    ok, err = validate_tool_args("add_shape", {"shapeType": "triangle"})
    assert ok is False and err is not None and "must be one of" in err

    ok, err = validate_tool_args("nonexistent_tool", {})
    assert ok is False and err is not None and "Unknown tool" in err

    ok, err = validate_tool_args("add_plot", {
        "title": "Test",
        "x": [0, 1, 2],
        "series": [{"label": "y", "values": [1.0, None, 3.0]}],
    })
    assert ok is True and err is None

    ok, err = validate_tool_args("add_plot", {
        "title": "Test",
        "x": [0, 1],
        "series": [{"label": "y", "values": ["bad"]}],
    })
    assert ok is False and err is not None


def test_backward_compatible_policy_exports() -> None:
    assert callable(initial_tool_groups)
    assert callable(available_tools)
    assert callable(short_text)
    assert callable(history_messages)
    assert LOAD_TOOLS["function"]["name"] == "load_tools"
    assert "get_board_state" in READ_TOOLS
    assert "get_simulation_catalog" in STABLE_READ_TOOLS
    assert "update_element" in MUTATION_TOOLS
