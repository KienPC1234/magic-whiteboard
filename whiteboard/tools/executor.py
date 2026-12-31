"""Resolve registered handlers and expose the current turn to them."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any

from . import board, drawing, lecture, resources, simulation, study
from .registry import TOOL_REGISTRY

if TYPE_CHECKING:
    from whiteboard.models import SessionInfo
    from whiteboard.openai_agent import OpenAICompatAgentSession


@dataclass
class ToolCall:
    agent: OpenAICompatAgentSession
    name: str
    args: dict[str, Any]
    turn: dict[str, Any]

    @cached_property
    def session(self) -> SessionInfo:
        return self.agent.db.get_session(self.agent.session_id)

    @cached_property
    def page_id(self) -> str:
        page_id = self.turn.get("pageId") or self.session.activePageId
        if page_id:
            return page_id
        pages = self.agent.db.list_pages(self.session.id)
        return pages[0].id if pages else self.agent.db.create_page(self.session.id).id


ToolHandler = Callable[[ToolCall], Awaitable[dict[str, Any]]]


def build_handler_registry(*groups: dict[str, ToolHandler]) -> dict[str, ToolHandler]:
    handlers: dict[str, ToolHandler] = {}
    for group in groups:
        for name, handler in group.items():
            if name in handlers:
                raise ValueError(f"Duplicate tool handler: {name}")
            handlers[name] = handler
    missing = {spec.name for spec in TOOL_REGISTRY} - handlers.keys()
    extras = {name for name in handlers if name not in TOOL_REGISTRY}
    if missing or extras:
        raise ValueError(f"Tool handlers and schemas differ. Missing: {sorted(missing)}, extra: {sorted(extras)}")
    return handlers


TOOL_HANDLERS = build_handler_registry(
    board.HANDLERS, drawing.HANDLERS, lecture.HANDLERS, resources.HANDLERS, simulation.HANDLERS, study.HANDLERS,
)


async def execute_tool(
    agent: OpenAICompatAgentSession, name: str, args: dict[str, Any], context: dict[str, Any],
) -> dict[str, Any]:
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return {"ok": False, "error": f"Unknown tool: {name}"}
    call = ToolCall(agent, name, args, context)
    if name in {"search_web", "fetch_web"}:
        return await handler(call)
    try:
        return await handler(call)
    except Exception as exc:  # noqa: BLE001 - Tool boundary returns structured errors to the model.
        return {"ok": False, "error": str(exc)}
