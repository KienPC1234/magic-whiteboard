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
    deadline: float = field(init=False)

    def __post_init__(self) -> None:
        self.deadline = monotonic() + self.seconds

    @property
    def tool_limit(self) -> int:
        return min(24, self.tool_rounds * 4)

    def time_left(self, cap: float) -> float:
        return max(0, min(cap, self.deadline - monotonic()))

    def can_retry(self, delay: float) -> bool:
        if self.retries >= self.retry_limit or self.deadline - monotonic() <= delay:
            return False
        self.retries += 1
        return True
