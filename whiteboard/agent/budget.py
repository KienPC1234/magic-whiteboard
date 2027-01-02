"""Shared limits for model requests, retries and tool executions."""

from __future__ import annotations

from dataclasses import dataclass, field
from time import monotonic


@dataclass
class ExecutionBudget:
    tool_rounds: int
    retry_limit: int = 2
    seconds: float = 480
    retries: int = 0
    tools: int = 0
    max_tools_override: int | None = None
    deadline: float = field(init=False)

    def __post_init__(self) -> None:
        self.deadline = monotonic() + self.seconds

    @property
    def tool_limit(self) -> int:
        if self.max_tools_override is not None:
            return max(1, min(32, self.max_tools_override))
        return min(24, self.tool_rounds * 4)

    def time_left(self, cap: float) -> float:
        return max(0, min(cap, self.deadline - monotonic()))

    def can_retry(self, delay: float) -> bool:
        if self.retries >= self.retry_limit or self.deadline - monotonic() <= delay:
            return False
        self.retries += 1
        return True

    @classmethod
    def for_task(
        cls,
        max_steps: int,
        *,
        intent_name: str = "",
        expected_outputs: int = 1,
        has_document_scope: bool = False,
        retry_limit: int = 2,
    ) -> ExecutionBudget:
        """Select a bounded budget proportional to task complexity without exceeding user max_steps."""
        bounded_steps = max(1, min(int(max_steps), 20))
        if intent_name in {"QUICK_EXPLANATION", "WHY_QUESTION"} and not has_document_scope:
            return cls(tool_rounds=min(bounded_steps, 4), retry_limit=retry_limit, max_tools_override=min(8, bounded_steps * 4))
        if has_document_scope or expected_outputs >= 4:
            # Allow enough tool calls to complete requested exercises/PDF chunks within a hard ceiling.
            needed = max(bounded_steps * 4, expected_outputs + 6)
            return cls(tool_rounds=bounded_steps, retry_limit=retry_limit, max_tools_override=min(32, needed))
        return cls(tool_rounds=bounded_steps, retry_limit=retry_limit)
