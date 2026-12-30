"""Agent runtime lifecycle primitives for Magic Whiteboard."""

from __future__ import annotations

from whiteboard.agent.state import (
    ALLOWED_TRANSITIONS,
    LEGACY_STATE_MAP,
    TERMINAL_OR_IDLE_STATES,
    AgentState,
    AgentStateMachine,
    normalize_state,
)

__all__ = [
    "ALLOWED_TRANSITIONS",
    "LEGACY_STATE_MAP",
    "TERMINAL_OR_IDLE_STATES",
    "AgentState",
    "AgentStateMachine",
    "normalize_state",
]
