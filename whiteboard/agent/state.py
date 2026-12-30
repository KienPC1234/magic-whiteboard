"""Deterministic agent execution state machine with stale-request protection."""

from __future__ import annotations

from enum import Enum
from typing import Final


class AgentState(str, Enum):
    """Canonical lifecycle states for a Magic Whiteboard classroom agent."""

    IDLE = "IDLE"
    PLANNING = "PLANNING"
    THINKING = "THINKING"
    STREAMING = "STREAMING"
    EXECUTING_TOOL = "EXECUTING_TOOL"
    WAITING_FOR_RENDER = "WAITING_FOR_RENDER"
    WAITING_FOR_STUDENT = "WAITING_FOR_STUDENT"
    EVALUATING_RESPONSE = "EVALUATING_RESPONSE"
    PAUSED = "PAUSED"
    CANCELLING = "CANCELLING"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"


LEGACY_STATE_MAP: Final[dict[str, AgentState]] = {
    "READY": AgentState.IDLE,
    "CONNECTING": AgentState.PLANNING,
    "QUEUED": AgentState.PLANNING,
    "READING_BOARD": AgentState.EXECUTING_TOOL,
    "PROCESSING": AgentState.THINKING,
    "CALCULATING": AgentState.THINKING,
    "WRITING": AgentState.EXECUTING_TOOL,
    "GENERATING_VISUAL": AgentState.EXECUTING_TOOL,
    "RENDERING_FORMULA": AgentState.EXECUTING_TOOL,
    "CREATING_SIMULATION": AgentState.EXECUTING_TOOL,
    "RUNNING_PYTHON": AgentState.EXECUTING_TOOL,
    "CHECKING_RESULT": AgentState.EVALUATING_RESPONSE,
    "EXPORTING_DOCUMENT": AgentState.EXECUTING_TOOL,
    "WAITING_APPROVAL": AgentState.PAUSED,
    "RECONNECTING": AgentState.PLANNING,
}

TERMINAL_OR_IDLE_STATES: Final[frozenset[AgentState]] = frozenset({
    AgentState.IDLE,
    AgentState.COMPLETED,
    AgentState.CANCELLED,
    AgentState.ERROR,
})

ALLOWED_TRANSITIONS: Final[dict[str, set[str]]] = {
    AgentState.IDLE.value: {
        AgentState.IDLE.value,
        AgentState.PLANNING.value,
        AgentState.THINKING.value,
        AgentState.STREAMING.value,
        AgentState.EXECUTING_TOOL.value,
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.PAUSED.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.ERROR.value,
    },
    AgentState.PLANNING.value: {
        AgentState.PLANNING.value,
        AgentState.THINKING.value,
        AgentState.STREAMING.value,
        AgentState.EXECUTING_TOOL.value,
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.PAUSED.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.COMPLETED.value,
        AgentState.ERROR.value,
        AgentState.IDLE.value,
    },
    AgentState.THINKING.value: {
        AgentState.THINKING.value,
        AgentState.PLANNING.value,
        AgentState.STREAMING.value,
        AgentState.EXECUTING_TOOL.value,
        AgentState.WAITING_FOR_RENDER.value,
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.PAUSED.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.COMPLETED.value,
        AgentState.ERROR.value,
        AgentState.IDLE.value,
    },
    AgentState.STREAMING.value: {
        AgentState.STREAMING.value,
        AgentState.THINKING.value,
        AgentState.EXECUTING_TOOL.value,
        AgentState.WAITING_FOR_RENDER.value,
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.PAUSED.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.COMPLETED.value,
        AgentState.ERROR.value,
        AgentState.IDLE.value,
    },
    AgentState.EXECUTING_TOOL.value: {
        AgentState.EXECUTING_TOOL.value,
        AgentState.THINKING.value,
        AgentState.STREAMING.value,
        AgentState.WAITING_FOR_RENDER.value,
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.PAUSED.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.COMPLETED.value,
        AgentState.ERROR.value,
        AgentState.IDLE.value,
    },
    AgentState.WAITING_FOR_RENDER.value: {
        AgentState.WAITING_FOR_RENDER.value,
        AgentState.THINKING.value,
        AgentState.STREAMING.value,
        AgentState.EXECUTING_TOOL.value,
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.PAUSED.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.COMPLETED.value,
        AgentState.ERROR.value,
        AgentState.IDLE.value,
    },
    # WAITING_FOR_STUDENT can only leave via student response (EVALUATING_RESPONSE),
    # cancellation, pause, or error. A stray IDLE or COMPLETED transition is rejected.
    AgentState.WAITING_FOR_STUDENT.value: {
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.PAUSED.value,
        AgentState.ERROR.value,
    },
    AgentState.EVALUATING_RESPONSE.value: {
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.PLANNING.value,
        AgentState.THINKING.value,
        AgentState.STREAMING.value,
        AgentState.EXECUTING_TOOL.value,
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.PAUSED.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.COMPLETED.value,
        AgentState.ERROR.value,
        AgentState.IDLE.value,
    },
    AgentState.PAUSED.value: {
        AgentState.PAUSED.value,
        AgentState.PLANNING.value,
        AgentState.THINKING.value,
        AgentState.STREAMING.value,
        AgentState.EXECUTING_TOOL.value,
        AgentState.WAITING_FOR_STUDENT.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.ERROR.value,
        AgentState.IDLE.value,
    },
    AgentState.CANCELLING.value: {
        AgentState.CANCELLING.value,
        AgentState.CANCELLED.value,
        AgentState.ERROR.value,
        AgentState.IDLE.value,
    },
    AgentState.CANCELLED.value: {
        AgentState.CANCELLED.value,
        AgentState.IDLE.value,
        AgentState.PLANNING.value,
        AgentState.THINKING.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.ERROR.value,
    },
    AgentState.COMPLETED.value: {
        AgentState.COMPLETED.value,
        AgentState.IDLE.value,
        AgentState.PLANNING.value,
        AgentState.THINKING.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.ERROR.value,
    },
    AgentState.ERROR.value: {
        AgentState.ERROR.value,
        AgentState.IDLE.value,
        AgentState.PLANNING.value,
        AgentState.THINKING.value,
        AgentState.EVALUATING_RESPONSE.value,
        AgentState.CANCELLED.value,
    },
}


def normalize_state(state: str | AgentState) -> AgentState:
    """Convert a canonical or legacy status string into an AgentState."""
    if isinstance(state, AgentState):
        return state
    upper = str(state).strip().upper()
    if upper in LEGACY_STATE_MAP:
        return LEGACY_STATE_MAP[upper]
    return AgentState(upper)


class AgentStateMachine:
    """Enforces legal agent state transitions and guards against stale runs."""

    def __init__(self, initial_state: AgentState = AgentState.IDLE) -> None:
        self.current_state: AgentState = normalize_state(initial_state)
        self.active_run_id: str | None = None
        self.active_request_id: str | None = None

    def can_transition(self, new_state: str | AgentState) -> bool:
        try:
            target = normalize_state(new_state)
        except ValueError:
            return False
        allowed = ALLOWED_TRANSITIONS.get(self.current_state.value, set())
        return target.value in allowed

    def bind_run(self, *, run_id: str | None = None, request_id: str | None = None) -> None:
        self.active_run_id = run_id
        self.active_request_id = request_id

    def clear_run(self) -> None:
        self.active_run_id = None
        self.active_request_id = None

    def transition(
        self,
        new_state: str | AgentState,
        *,
        run_id: str | None = None,
        request_id: str | None = None,
        force: bool = False,
    ) -> bool:
        """Attempt a state transition. Returns True if applied, False if rejected."""
        try:
            target = normalize_state(new_state)
        except ValueError:
            return False

        if not force:
            # Stale run/request protection while an active run owns the state machine
            if self.current_state not in TERMINAL_OR_IDLE_STATES:
                if (
                    run_id is not None
                    and self.active_run_id is not None
                    and run_id != self.active_run_id
                ):
                    return False
                if (
                    request_id is not None
                    and self.active_request_id is not None
                    and request_id != self.active_request_id
                ):
                    return False

            if target.value not in ALLOWED_TRANSITIONS.get(self.current_state.value, set()):
                return False

        self.current_state = target
        if target in TERMINAL_OR_IDLE_STATES:
            self.active_run_id = None
            self.active_request_id = None
        else:
            if run_id is not None:
                self.active_run_id = run_id
            if request_id is not None:
                self.active_request_id = request_id
        return True
