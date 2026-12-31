"""WebSocket delivery and render acknowledgement correlation."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from .models import utc_now_iso

MAX_STORED_ACKS = 500
CANONICAL_ACK_STATUSES = frozenset(
    {"received", "rendering", "rendered", "visible", "failed", "timeout", "cancelled"}
)
TERMINAL_ACK_STATUSES = frozenset({"failed", "timeout", "cancelled"})
DEFAULT_EXPECTED_ACK_STATUSES: tuple[str, ...] = ("rendered", "visible")
BOARD_MUTATION_EVENTS = frozenset(
    {"element_added", "element_updated", "element_deleted", "page_elements_replaced"}
)


def _normalize_ack_status(status: Any) -> str:
    norm = str(status if status is not None else "rendered").strip().lower()
    return norm or "rendered"


@dataclass
class RenderExpectation:
    """Handle for a pre-registered element render acknowledgement waiter."""

    element_id: str
    expected_revision: int | None
    session_id: str | None
    page_id: str | None
    event_id: str | None
    client_id: str | None
    expected_status: tuple[str, ...]
    run_id: str | None
    future: asyncio.Future[dict[str, Any]]
    _hub: ConnectionHub = field(repr=False)
    _closed: bool = False

    def cancel(self, reason: str = "cancelled") -> bool:
        """Resolve this expectation as cancelled and remove it from the hub."""
        return self._hub._resolve_expectation_cancelled(self, reason=reason)

    async def wait(self, timeout: float = 2.0) -> dict[str, Any]:
        """Await this pre-registered expectation with a bounded timeout."""
        return await self._hub.wait_for_expectation(self, timeout=timeout)

class ConnectionHub:
    def __init__(self) -> None:
        self._connections: dict[WebSocket, tuple[asyncio.Queue[tuple[str, ...]], asyncio.Task[None]]] = {}
        self.agent_bridge_seen_at: str | None = None
        self.agent_status: str = "idle"  # idle | processing | waiting
        self.element_acks: dict[str, str] = {}
        self.element_ack_details: dict[str, dict[str, Any]] = {}
        self._ack_waiters: dict[str, list[RenderExpectation]] = {}
        self._run_waiters: dict[str, list[RenderExpectation]] = {}
        self._event_seq: int = 0

    def _next_event_id(self) -> str:
        self._event_seq += 1
        return f"evt_{self._event_seq}"

    @property
    def pending_waiter_count(self) -> int:
        return sum(len(waiters) for waiters in self._ack_waiters.values())

    @staticmethod
    def _normalize_revision(raw_rev: Any) -> int | None:
        if isinstance(raw_rev, int) and not isinstance(raw_rev, bool):
            return raw_rev
        return None

    @staticmethod
    def _ack_matches(
        ack: dict[str, Any],
        expected_revision: int | None,
        expected_status: tuple[str, ...],
        *,
        session_id: str | None = None,
        page_id: str | None = None,
        event_id: str | None = None,
        client_id: str | None = None,
    ) -> bool:
        if session_id is not None and ack.get("sessionId") != session_id:
            return False
        if page_id is not None and ack.get("pageId") != page_id:
            return False
        if event_id is not None and ack.get("eventId") != event_id:
            return False
        if client_id is not None and ack.get("clientId") != client_id:
            return False

        status = _normalize_ack_status(ack.get("status"))
        norm_expected = tuple(_normalize_ack_status(s) for s in expected_status)
        rev = ConnectionHub._normalize_revision(ack.get("revision"))

        if status in ("failed", "cancelled"):
            if expected_revision is None:
                return True
            return rev is None or rev >= expected_revision

        if status not in norm_expected:
            return False
        if expected_revision is None:
            return True
        return rev is not None and rev >= expected_revision

    def _remove_expectation(self, exp: RenderExpectation) -> None:
        exp._closed = True
        waiters = self._ack_waiters.get(exp.element_id)
        if waiters is not None:
            remaining = [w for w in waiters if w is not exp]
            if remaining:
                self._ack_waiters[exp.element_id] = remaining
            else:
                self._ack_waiters.pop(exp.element_id, None)
        if exp.run_id is not None:
            run_list = self._run_waiters.get(exp.run_id)
            if run_list is not None:
                remaining_run = [w for w in run_list if w is not exp]
                if remaining_run:
                    self._run_waiters[exp.run_id] = remaining_run
                else:
                    self._run_waiters.pop(exp.run_id, None)

    def _resolve_expectation_cancelled(
        self,
        exp: RenderExpectation,
        *,
        reason: str = "cancelled",
        session_id: str | None = None,
        page_id: str | None = None,
    ) -> bool:
        resolved = False
        if not exp.future.done():
            exp.future.set_result(
                {
                    "ok": False,
                    "status": "cancelled",
                    "reason": reason,
                    "elementId": exp.element_id,
                    "sessionId": exp.session_id if session_id is None else session_id,
                    "pageId": exp.page_id if page_id is None else page_id,
                    "timestamp": utc_now_iso(),
                }
            )
            resolved = True
        self._remove_expectation(exp)
        return resolved

    def register_render_expectation(
        self,
        element_id: str,
        *,
        expected_revision: int | None = None,
        session_id: str | None = None,
        page_id: str | None = None,
        event_id: str | None = None,
        client_id: str | None = None,
        run_id: str | None = None,
        expected_status: tuple[str, ...] = DEFAULT_EXPECTED_ACK_STATUSES,
    ) -> RenderExpectation:
        """Pre-register a render ack expectation before broadcasting a mutation.

        Calling this prior to ``hub.broadcast(...)`` guarantees that an ack arriving
        immediately after broadcast cannot race ahead of waiter registration.
        """
        norm_expected = tuple(_normalize_ack_status(s) for s in expected_status) or DEFAULT_EXPECTED_ACK_STATUSES
        norm_rev = self._normalize_revision(expected_revision)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        exp = RenderExpectation(
            element_id=element_id,
            expected_revision=norm_rev,
            session_id=session_id,
            page_id=page_id,
            event_id=event_id,
            client_id=client_id,
            expected_status=norm_expected,
            run_id=run_id,
            future=fut,
            _hub=self,
        )

        existing = self.element_ack_details.get(element_id)
        if existing is not None and self._ack_matches(
            existing,
            norm_rev,
            norm_expected,
            session_id=session_id,
            page_id=page_id,
            event_id=event_id,
            client_id=client_id,
        ):
            status = _normalize_ack_status(existing.get("status"))
            fut.set_result({"ok": status not in TERMINAL_ACK_STATUSES, **existing})
            exp._closed = True
            return exp

        self._ack_waiters.setdefault(element_id, []).append(exp)
        if run_id is not None:
            self._run_waiters.setdefault(run_id, []).append(exp)
        return exp

    def record_element_ack(self, element_id: str, status: str = "rendered", **meta: Any) -> dict[str, Any] | None:
        if not element_id:
            return None

        revision = self._normalize_revision(meta.get("revision"))
        existing = self.element_ack_details.get(element_id)
        if existing is not None:
            existing_rev = self._normalize_revision(existing.get("revision"))
            if isinstance(revision, int) and isinstance(existing_rev, int) and revision < existing_rev:
                return None

        norm_status = _normalize_ack_status(status)
        record: dict[str, Any] = {
            "eventId": meta.get("eventId") or meta.get("event_id"),
            "elementId": element_id,
            "revision": revision,
            "sessionId": meta.get("sessionId") or meta.get("session_id"),
            "pageId": meta.get("pageId") or meta.get("page_id"),
            "clientId": meta.get("clientId") or meta.get("client_id"),
            "status": norm_status,
            "error": meta.get("error"),
            "reason": meta.get("reason"),
            "timestamp": meta.get("timestamp") or utc_now_iso(),
        }

        # Refresh insertion order so eviction always drops the oldest entry.
        self.element_acks.pop(element_id, None)
        self.element_acks[element_id] = norm_status
        while len(self.element_acks) > MAX_STORED_ACKS:
            oldest = next(iter(self.element_acks))
            self.element_acks.pop(oldest, None)

        self.element_ack_details.pop(element_id, None)
        self.element_ack_details[element_id] = record
        while len(self.element_ack_details) > MAX_STORED_ACKS:
            oldest = next(iter(self.element_ack_details))
            self.element_ack_details.pop(oldest, None)

        waiters = list(self._ack_waiters.get(element_id, ()))
        if waiters:
            payload = {"ok": norm_status not in TERMINAL_ACK_STATUSES, **record}
            for exp in waiters:
                if exp.future.done():
                    self._remove_expectation(exp)
                    continue
                if self._ack_matches(
                    record,
                    exp.expected_revision,
                    exp.expected_status,
                    session_id=exp.session_id,
                    page_id=exp.page_id,
                    event_id=exp.event_id,
                    client_id=exp.client_id,
                ):
                    exp.future.set_result(payload)
                    self._remove_expectation(exp)

        return record

    def notify_element_deleted(
        self,
        element_id: str,
        *,
        session_id: str | None = None,
        page_id: str | None = None,
        reason: str = "element_deleted",
    ) -> int:
        """Resolve active waiters for a deleted element as cancelled."""
        waiters = list(self._ack_waiters.get(element_id, ()))
        count = 0
        for exp in waiters:
            if session_id is not None and exp.session_id is not None and exp.session_id != session_id:
                continue
            if page_id is not None and exp.page_id is not None and exp.page_id != page_id:
                continue
            if self._resolve_expectation_cancelled(
                exp,
                reason=reason,
                session_id=session_id,
                page_id=page_id,
            ):
                count += 1
        return count

    def cancel_waiters(self, element_ids: Iterable[str], *, reason: str = "cancelled") -> int:
        """Resolve and clean up all active waiters for the provided element IDs."""
        count = 0
        for el_id in element_ids:
            for exp in list(self._ack_waiters.get(el_id, ())):
                if self._resolve_expectation_cancelled(exp, reason=reason):
                    count += 1
        return count

    def cancel_waiters_for_run(self, run_id: str, *, reason: str = "run_cancelled") -> int:
        """Resolve and clean up all active waiters registered under a given run ID."""
        waiters = list(self._run_waiters.get(run_id, ()))
        count = 0
        for exp in waiters:
            if self._resolve_expectation_cancelled(exp, reason=reason):
                count += 1
        return count

    async def wait_for_expectation(
        self,
        expectation: RenderExpectation,
        *,
        timeout: float = 2.0,
    ) -> dict[str, Any]:
        """Wait for a pre-registered RenderExpectation with cleanup on timeout or cancel."""
        try:
            return await asyncio.wait_for(expectation.future, timeout=timeout)
        except TimeoutError:
            return {"ok": False, "status": "timeout", "elementId": expectation.element_id}
        finally:
            self._remove_expectation(expectation)

    async def wait_for_ack(
        self,
        element_id: str,
        *,
        expected_revision: int | None = None,
        expected_status: tuple[str, ...] = DEFAULT_EXPECTED_ACK_STATUSES,
        session_id: str | None = None,
        page_id: str | None = None,
        event_id: str | None = None,
        run_id: str | None = None,
        timeout: float = 2.0,
    ) -> dict[str, Any]:
        expectation = self.register_render_expectation(
            element_id,
            expected_revision=expected_revision,
            session_id=session_id,
            page_id=page_id,
            event_id=event_id,
            run_id=run_id,
            expected_status=expected_status,
        )
        return await self.wait_for_expectation(expectation, timeout=timeout)

    async def connect(self, ws: WebSocket) -> asyncio.Task[None]:
        await ws.accept()
        queue: asyncio.Queue[tuple[str, ...]] = asyncio.Queue(maxsize=512)
        task = asyncio.create_task(self._send_loop(ws, queue), name="whiteboard-websocket-sender")
        self._connections[ws] = (queue, task)
        return task

    async def _send_loop(self, ws: WebSocket, queue: asyncio.Queue[tuple[str, ...]]) -> None:
        try:
            while True:
                for frame in await queue.get():
                    async with asyncio.timeout(5):
                        await ws.send_text(frame)
        except (TimeoutError, WebSocketDisconnect, RuntimeError, OSError):
            return
        finally:
            self._connections.pop(ws, None)

    def disconnect(self, ws: WebSocket) -> None:
        connection = self._connections.pop(ws, None)
        if connection is not None:
            connection[1].cancel()

    def _enqueue(self, ws: WebSocket, frames: tuple[str, ...], *, transient: bool = False) -> None:
        connection = self._connections.get(ws)
        if connection is None:
            return
        try:
            connection[0].put_nowait(frames)
        except asyncio.QueueFull:
            if not transient:
                self.disconnect(ws)

    def send(self, ws: WebSocket, message: dict[str, Any]) -> None:
        self._enqueue(ws, (json.dumps(message, ensure_ascii=False),))

    @property
    def client_count(self) -> int:
        return len(self._connections)

    def mark_agent_seen(self, status: str | None = None) -> None:
        self.agent_bridge_seen_at = utc_now_iso()
        if status:
            self.agent_status = status

    def _serialize_event(self, message: dict[str, Any]) -> str:
        if message.get("type") == "element_deleted":
            el_id = str(message.get("elementId") or message.get("id") or "").strip()
            if el_id:
                self.notify_element_deleted(
                    el_id,
                    session_id=message.get("sessionId"),
                    page_id=message.get("pageId"),
                )
        payload = message
        if message.get("type") in BOARD_MUTATION_EVENTS and not message.get("eventId"):
            payload = {**message, "eventId": self._next_event_id()}
        return json.dumps(payload, ensure_ascii=False)

    async def broadcast(self, message: dict[str, Any]) -> None:
        frames = (self._serialize_event(message),)
        transient = message.get("type") in {"laser", "teacher_pointer"}
        for ws in tuple(self._connections):
            self._enqueue(ws, frames, transient=transient)

    async def broadcast_batch(self, messages: Iterable[dict[str, Any]]) -> None:
        frames = tuple(self._serialize_event(message) for message in messages)
        if frames:
            for ws in tuple(self._connections):
                self._enqueue(ws, frames)
