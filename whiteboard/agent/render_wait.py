"""Render acknowledgement wait helpers for the Magic Whiteboard agent runtime."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from time import monotonic
from typing import Any

from whiteboard.models import new_id
from whiteboard.realtime import (
    DEFAULT_EXPECTED_ACK_STATUSES,
    ConnectionHub,
    RenderExpectation,
)

DEFAULT_RENDER_TIMEOUT = 2.0
MIN_RENDER_TIMEOUT = 0.05
MAX_RENDER_TIMEOUT = 30.0

RENDER_WAIT_ELEMENT_TYPES = frozenset(
    {
        "text",
        "formula",
        "sticky",
        "image",
        "pdf_page",
        "stroke",
        "highlight",
        "step_group",
        "question_marker",
        "latex",
        "markdown",
        "note",
        "card",
        "callout",
        "graph",
        "diagram",
        "simulation",
        "embed",
        "table",
        "chart",
        "code",
        "shape",
        "arrow",
        "line",
        "rect",
        "ellipse",
        "draw",
    }
)

NON_RENDER_WAIT_TOOLS = frozenset(
    {
        "get_state",
        "whiteboard_get_state",
        "get_selection",
        "whiteboard_get_selection",
        "get_pending_questions",
        "whiteboard_get_pending_questions",
        "list_pages",
        "list_simulations",
        "search_elements",
        "delete_element",
        "whiteboard_delete_element",
        "remove_element",
        "clear_page",
        "undo",
        "redo",
    }
)

RENDER_WAIT_TOOL_PREFIXES = (
    "add_",
    "create_",
    "update_",
    "edit_",
    "write_",
    "draw_",
    "insert_",
    "batch_",
    "replace_",
    "whiteboard_add",
    "whiteboard_update",
    "whiteboard_write",
    "whiteboard_batch",
    "whiteboard_insert",
)


async def broadcast_board_render_events(
    hub: ConnectionHub | None,
    broadcast: Callable[[dict[str, Any]], Awaitable[Any]],
    events: Sequence[dict[str, Any]],
    *,
    run_id: str | None = None,
    client_id: str | None = None,
    timeout: float = DEFAULT_RENDER_TIMEOUT,
) -> dict[str, Any]:
    """Publish persisted board mutations and wait concurrently for their browser renders."""
    if not events:
        return {}
    if hub is None or hub.client_count == 0:
        for event in events:
            await broadcast(event)
        return {
            "persisted": True, "rendered": False, "renderStatus": "skipped", "renderReason": "no_clients",
            **({"revision": events[0]["element"]["revision"]} if len(events) == 1 else {}),
        }

    pending: list[RenderWaitItem] = []
    started = monotonic()
    try:
        for event in events:
            element = event["element"]
            payload = dict(
                event,
                eventId=event.get("eventId") or new_id("evt"),
                sessionId=element["sessionId"],
                pageId=element["pageId"],
            )
            expectation = hub.register_render_expectation(
                element["id"],
                expected_revision=element["revision"],
                session_id=payload["sessionId"],
                page_id=payload["pageId"],
                event_id=payload["eventId"],
                client_id=client_id,
                run_id=run_id,
            )
            pending.append(RenderWaitItem(element["id"], expected_revision=element["revision"], expectation=expectation))
            await broadcast(payload)
        batch = await wait_for_render_batch(hub, pending, timeout=timeout)
    finally:
        for item in pending:
            if item.expectation and not item.expectation.future.done():
                item.expectation.cancel()

    results = batch["results"]
    outcome = results[0] if len(results) == 1 else next(
        (result for result in results if not result["rendered"]), results[0]
    )
    return {
        "persisted": True,
        "rendered": batch["allRendered"],
        "renderStatus": outcome["status"],
        "renderWaitMs": round((monotonic() - started) * 1000, 1),
        **({"revision": outcome["revision"]} if len(results) == 1 else {
            "renderResults": [{key: result[key] for key in ("elementId", "revision", "rendered", "renderStatus")}
                              for result in results],
        }),
        **({"renderError": outcome["renderError"]} if outcome.get("renderError") else {}),
        **({"renderReason": outcome["reason"]} if outcome.get("reason") else {}),
    }


def _clamp_timeout(timeout: float) -> float:
    try:
        value = float(timeout)
    except (TypeError, ValueError):
        return DEFAULT_RENDER_TIMEOUT
    return max(MIN_RENDER_TIMEOUT, min(MAX_RENDER_TIMEOUT, value))


def should_wait_for_render(
    tool_name: str | None = None,
    element_type: str | None = None,
) -> bool:
    """Return True if a tool call or element type expects a client render ack."""
    norm_tool = (tool_name or "").strip().lower()
    if norm_tool in NON_RENDER_WAIT_TOOLS:
        return False

    norm_type = (element_type or "").strip().lower()
    if norm_type in RENDER_WAIT_ELEMENT_TYPES:
        return True

    if norm_tool:
        if "delete" in norm_tool or "remove" in norm_tool or "clear" in norm_tool:
            return False
        if norm_tool.startswith(RENDER_WAIT_TOOL_PREFIXES):
            return True

    return False


def _skipped_result(element_id: str, *, persisted: bool = True, reason: str = "no_clients") -> dict[str, Any]:
    return {
        "status": "skipped",
        "reason": reason,
        "elementId": element_id,
        "persisted": persisted,
        "rendered": False,
        "renderStatus": "skipped",
        "renderError": None,
        "ok": False,
    }


def _build_render_result(
    ack: dict[str, Any],
    *,
    element_id: str,
    persisted: bool = True,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    status = str(ack.get("status") or "timeout").strip().lower() or "timeout"
    rendered = status in ("rendered", "visible")
    return {
        "status": status,
        "elementId": element_id,
        "persisted": persisted,
        "rendered": rendered,
        "renderStatus": status,
        "renderError": ack.get("error"),
        "reason": ack.get("reason"),
        "revision": ack.get("revision") if ack.get("revision") is not None else expected_revision,
        "sessionId": ack.get("sessionId"),
        "pageId": ack.get("pageId"),
        "clientId": ack.get("clientId"),
        "eventId": ack.get("eventId"),
        "ok": persisted and rendered,
    }


@dataclass(frozen=True)
class RenderWaitItem:
    element_id: str
    expected_revision: int | None = None
    session_id: str | None = None
    page_id: str | None = None
    event_id: str | None = None
    persisted: bool = True
    expectation: RenderExpectation | None = None


def _coerce_item(item: RenderWaitItem | Mapping[str, Any]) -> RenderWaitItem:
    if isinstance(item, RenderWaitItem):
        return item
    el_id = str(item.get("element_id") or item.get("elementId") or "").strip()
    raw_rev = item.get("expected_revision", item.get("revision"))
    rev = raw_rev if isinstance(raw_rev, int) and not isinstance(raw_rev, bool) else None
    return RenderWaitItem(
        element_id=el_id,
        expected_revision=rev,
        session_id=item.get("session_id") or item.get("sessionId"),
        page_id=item.get("page_id") or item.get("pageId"),
        event_id=item.get("event_id") or item.get("eventId"),
        persisted=bool(item.get("persisted", True)),
        expectation=item.get("expectation"),
    )


async def register_and_wait_for_render(
    hub: ConnectionHub,
    element_id: str,
    *,
    broadcast_fn: Callable[[], Awaitable[Any]] | None = None,
    expected_revision: int | None = None,
    session_id: str | None = None,
    page_id: str | None = None,
    event_id: str | None = None,
    run_id: str | None = None,
    expected_status: tuple[str, ...] = DEFAULT_EXPECTED_ACK_STATUSES,
    timeout: float = DEFAULT_RENDER_TIMEOUT,
    persisted: bool = True,
) -> dict[str, Any]:
    """Pre-register a render expectation, optionally broadcast, and wait for ack.

    Immediately returns a ``status: "skipped", reason: "no_clients"`` payload when
    no WebSocket clients are connected.
    """
    if hub.client_count == 0:
        if broadcast_fn is not None:
            await broadcast_fn()
        return _skipped_result(element_id, persisted=persisted, reason="no_clients")

    bounded_timeout = _clamp_timeout(timeout)
    expectation = hub.register_render_expectation(
        element_id,
        expected_revision=expected_revision,
        session_id=session_id,
        page_id=page_id,
        event_id=event_id,
        run_id=run_id,
        expected_status=expected_status,
    )

    try:
        if broadcast_fn is not None:
            try:
                await broadcast_fn()
            except (RuntimeError, OSError, ValueError, TypeError) as exc:
                expectation.cancel(reason="broadcast_failed")
                return {
                    "status": "failed",
                    "reason": "broadcast_failed",
                    "elementId": element_id,
                    "persisted": persisted,
                    "rendered": False,
                    "renderStatus": "failed",
                    "renderError": str(exc),
                    "revision": expected_revision,
                    "sessionId": session_id,
                    "pageId": page_id,
                    "eventId": event_id,
                    "ok": False,
                }

        ack = await hub.wait_for_expectation(expectation, timeout=bounded_timeout)
        return _build_render_result(
            ack,
            element_id=element_id,
            persisted=persisted,
            expected_revision=expected_revision,
        )
    except asyncio.CancelledError:
        expectation.cancel(reason="cancelled")
        raise


async def wait_for_render_batch(
    hub: ConnectionHub,
    items: Sequence[RenderWaitItem | Mapping[str, Any]],
    *,
    run_id: str | None = None,
    expected_status: tuple[str, ...] = DEFAULT_EXPECTED_ACK_STATUSES,
    timeout: float = DEFAULT_RENDER_TIMEOUT,
) -> dict[str, Any]:
    """Wait for a batch of element render acknowledgements concurrently."""
    coerced = [_coerce_item(item) for item in items]
    if not coerced:
        return {
            "ok": True,
            "allPersisted": True,
            "allRendered": True,
            "skipped": False,
            "summary": {
                "total": 0,
                "rendered": 0,
                "failed": 0,
                "timeout": 0,
                "cancelled": 0,
                "skipped": 0,
            },
            "results": [],
        }

    if hub.client_count == 0 and all(it.expectation is None for it in coerced):
        results = [_skipped_result(it.element_id, persisted=it.persisted, reason="no_clients") for it in coerced]
        all_persisted = all(it.persisted for it in coerced)
        return {
            "ok": False,
            "allPersisted": all_persisted,
            "allRendered": False,
            "skipped": True,
            "summary": {
                "total": len(results),
                "rendered": 0,
                "failed": 0,
                "timeout": 0,
                "cancelled": 0,
                "skipped": len(results),
            },
            "results": results,
        }

    bounded_timeout = _clamp_timeout(timeout)
    expectations: list[tuple[RenderWaitItem, RenderExpectation]] = []
    for it in coerced:
        exp = it.expectation or hub.register_render_expectation(
            it.element_id,
            expected_revision=it.expected_revision,
            session_id=it.session_id,
            page_id=it.page_id,
            event_id=it.event_id,
            run_id=run_id,
            expected_status=expected_status,
        )
        expectations.append((it, exp))

    async def _await_one(it: RenderWaitItem, exp: RenderExpectation) -> dict[str, Any]:
        ack = await hub.wait_for_expectation(exp, timeout=bounded_timeout)
        return _build_render_result(
            ack,
            element_id=it.element_id,
            persisted=it.persisted,
            expected_revision=it.expected_revision,
        )

    try:
        raw_results = await asyncio.gather(
            *(_await_one(it, exp) for it, exp in expectations),
            return_exceptions=False,
        )
    except asyncio.CancelledError:
        for _, exp in expectations:
            exp.cancel(reason="cancelled")
        raise

    counts = {
        "total": len(raw_results),
        "rendered": 0,
        "failed": 0,
        "timeout": 0,
        "cancelled": 0,
        "skipped": 0,
    }
    for res in raw_results:
        st = res.get("renderStatus")
        if st in ("rendered", "visible"):
            counts["rendered"] += 1
        elif st == "failed":
            counts["failed"] += 1
        elif st == "timeout":
            counts["timeout"] += 1
        elif st == "cancelled":
            counts["cancelled"] += 1
        elif st == "skipped":
            counts["skipped"] += 1

    all_persisted = all(res["persisted"] for res in raw_results)
    all_rendered = counts["rendered"] == counts["total"]
    return {
        "ok": all_persisted and all_rendered,
        "allPersisted": all_persisted,
        "allRendered": all_rendered,
        "skipped": counts["skipped"] == counts["total"] and counts["total"] > 0,
        "summary": counts,
        "results": raw_results,
    }


class RenderWaitManager:
    """Thin stateful wrapper around ConnectionHub for agent render ack waits."""

    def __init__(self, hub: ConnectionHub, default_timeout: float = DEFAULT_RENDER_TIMEOUT) -> None:
        self.hub = hub
        self.default_timeout = _clamp_timeout(default_timeout)

    def register(
        self,
        element_id: str,
        *,
        expected_revision: int | None = None,
        session_id: str | None = None,
        page_id: str | None = None,
        event_id: str | None = None,
        run_id: str | None = None,
        expected_status: tuple[str, ...] = DEFAULT_EXPECTED_ACK_STATUSES,
    ) -> RenderExpectation:
        return self.hub.register_render_expectation(
            element_id,
            expected_revision=expected_revision,
            session_id=session_id,
            page_id=page_id,
            event_id=event_id,
            run_id=run_id,
            expected_status=expected_status,
        )

    async def wait(self, expectation: RenderExpectation, *, timeout: float | None = None) -> dict[str, Any]:
        ack = await self.hub.wait_for_expectation(
            expectation,
            timeout=self.default_timeout if timeout is None else _clamp_timeout(timeout),
        )
        return _build_render_result(
            ack,
            element_id=expectation.element_id,
            persisted=True,
            expected_revision=expectation.expected_revision,
        )

    async def register_and_wait(
        self,
        element_id: str,
        *,
        broadcast_fn: Callable[[], Awaitable[Any]] | None = None,
        expected_revision: int | None = None,
        session_id: str | None = None,
        page_id: str | None = None,
        event_id: str | None = None,
        run_id: str | None = None,
        expected_status: tuple[str, ...] = DEFAULT_EXPECTED_ACK_STATUSES,
        timeout: float | None = None,
        persisted: bool = True,
    ) -> dict[str, Any]:
        return await register_and_wait_for_render(
            self.hub,
            element_id,
            broadcast_fn=broadcast_fn,
            expected_revision=expected_revision,
            session_id=session_id,
            page_id=page_id,
            event_id=event_id,
            run_id=run_id,
            expected_status=expected_status,
            timeout=self.default_timeout if timeout is None else timeout,
            persisted=persisted,
        )

    async def wait_batch(
        self,
        items: Sequence[RenderWaitItem | Mapping[str, Any]],
        *,
        run_id: str | None = None,
        expected_status: tuple[str, ...] = DEFAULT_EXPECTED_ACK_STATUSES,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await wait_for_render_batch(
            self.hub,
            items,
            run_id=run_id,
            expected_status=expected_status,
            timeout=self.default_timeout if timeout is None else timeout,
        )

    def notify_deleted(
        self,
        element_id: str,
        *,
        session_id: str | None = None,
        page_id: str | None = None,
        reason: str = "element_deleted",
    ) -> int:
        return self.hub.notify_element_deleted(
            element_id,
            session_id=session_id,
            page_id=page_id,
            reason=reason,
        )

    def cancel_elements(self, element_ids: Iterable[str], *, reason: str = "cancelled") -> int:
        return self.hub.cancel_waiters(element_ids, reason=reason)

    def cancel_run(self, run_id: str, *, reason: str = "run_cancelled") -> int:
        return self.hub.cancel_waiters_for_run(run_id, reason=reason)
