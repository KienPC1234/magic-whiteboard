"""Shared interface contract for classroom agent session backends."""

from __future__ import annotations

from typing import Any, Protocol

MAX_QUEUED_REQUESTS = 32


class AgentQueueFull(RuntimeError):
    """A new classroom request must wait for an existing one to leave the queue."""


class AgentSessionProtocol(Protocol):
    session_id: str

    def snapshot(self) -> dict[str, Any]: ...

    async def ensure_started(self, resume: bool = True) -> bool: ...

    async def stop(self) -> None: ...

    async def shutdown(self) -> None: ...
    async def cancel_active(self, request_id: str | None = None) -> dict[str, Any]: ...

    async def set_status(
        self,
        status: str,
        message: str | None = None,
        task: dict[str, Any] | None = None,
    ) -> None: ...

    async def enqueue_message(
        self,
        prompt: str,
        request_id: str | None = None,
        context: dict[str, Any] | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]: ...

    async def respond_to_prompt(
        self,
        prompt_id: str,
        *,
        action: str = "answer",
        response: str = "",
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...
