"""Unified simulation & lesson registry loader shared by UI, OpenAI agent, and MCP."""

from __future__ import annotations

import json
from typing import Any

from .context import ENGINE_DIR

REGISTRY_PATH = ENGINE_DIR / "core" / "registry.json"

SIMULATION_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "matter-scene": (
        "read_config", "update_params", "start", "pause", "reset",
        "add_object", "remove_object", "update_object",
    ),
    "mafs-scene": (
        "read_config", "update_params", "add_object", "remove_object", "update_object",
    ),
    "function-plot": (
        "read_config", "update_params", "add_series", "remove_series",
    ),
    "plotly-chart": (
        "read_config", "update_params", "add_series", "remove_series",
    ),
    "step-sequence": ("read_config", "update_params"),
    "data-table": ("read_config", "update_params"),
    "recall-card": ("read_config", "update_params"),
    "formula-explorer": ("read_config", "update_params"),
}


def simulation_capabilities(widget_key: str) -> list[str]:
    """Return only the implemented capabilities for a simulation widget."""
    return list(SIMULATION_CAPABILITIES.get(widget_key.strip(), ("read_config", "update_params")))


def load_simulation_registry() -> dict[str, Any]:
    """Load `visualization-engine/core/registry.json` safely."""
    if not REGISTRY_PATH.exists():
        return {"version": "0.0.0", "components": [], "lessons": []}
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("components", [])
            data.setdefault("lessons", [])
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"version": "0.0.0", "components": [], "lessons": []}


def find_simulation_entry(sim_key: str) -> dict[str, Any] | None:
    """Resolve a simulation entry by exact `id` or `widgetKey`."""
    key = sim_key.strip()
    if not key:
        return None
    registry = load_simulation_registry()
    components = registry.get("components") or []
    for item in components:
        if item.get("id") == key:
            return item
    for item in components:
        if item.get("widgetKey") == key:
            return item
    return None


def simulation_context_lines(context: dict[str, Any]) -> list[str]:
    """Describe the live controls the current Whiteboard client sent with its question."""
    states = context.get("activeSimStates")
    if not isinstance(states, dict):
        return []
    lines = []
    for element_id, state in states.items():
        if not isinstance(state, dict):
            continue
        controls = {
            key[:50]: value[:120] if isinstance(value, str) else value
            for key, value in list(state.items())[:20]
            if isinstance(value, (int, float, bool, str)) and not key.startswith("_")
        }
        if controls:
            lines.append(f"- Simulation {str(element_id)[:80]}: {json.dumps(controls, ensure_ascii=False)}")
        if len(lines) >= 8:
            break
    return lines
