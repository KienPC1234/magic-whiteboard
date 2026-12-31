"""Unit and integration tests for Wave 4 render acknowledgement runtime."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from whiteboard.agent.render_wait import (
    RenderWaitItem,
    RenderWaitManager,
    broadcast_board_render_events,
    register_and_wait_for_render,
    should_wait_for_render,
    wait_for_render_batch,
)
from whiteboard.agent_manager import AgentSessionManager
from whiteboard.context import AppContext, ConnectionHub
from whiteboard.db import WhiteboardDB
from whiteboard.routers.ws import build_ws_router


class DummyWebSocket:
    """Minimal WebSocket stub that optionally triggers a callback on send_text."""

    def __init__(self, on_send: Any = None) -> None:
        self.sent: list[dict[str, Any]] = []
        self._on_send = on_send

    async def accept(self) -> None:
        return None

    async def send_text(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)
        if self._on_send is not None:
            self._on_send(msg)


def _make_ws_app(tmp_path) -> tuple[FastAPI, AppContext]:
    db = WhiteboardDB(db_path=tmp_path / "whiteboard.sqlite3")
    db.ensure_default_session()
    hub = ConnectionHub()
    agent_mgr = AgentSessionManager(db, lambda msg: hub.broadcast(msg))
    ctx = AppContext(db=db, hub=hub, agent_mgr=agent_mgr)
    app = FastAPI()
    app.include_router(build_ws_router(ctx))
    return app, ctx


def test_pre_registration_before_broadcast_prevents_race() -> None:
    async def run() -> None:
        hub = ConnectionHub()

        def ack_immediately(msg: dict[str, Any]) -> None:
            # Simulate client ack arriving synchronously during broadcast send.
            hub.record_element_ack(
                msg["element"]["id"],
                "RENDERED",
                revision=3,
                sessionId="sess_race",
                pageId="page_race",
                eventId=msg.get("eventId"),
                clientId="tab-fast",
            )

        ws = DummyWebSocket(on_send=ack_immediately)
        await hub.connect(ws)  # type: ignore[arg-type]

        exp = hub.register_render_expectation(
            "el_race",
            expected_revision=3,
            session_id="sess_race",
            page_id="page_race",
        )
        await hub.broadcast(
            {
                "type": "element_added",
                "sessionId": "sess_race",
                "pageId": "page_race",
                "element": {"id": "el_race", "revision": 3},
            }
        )
        res = await exp.wait(timeout=0.5)
        assert res["ok"] is True
        assert res["status"] == "rendered"
        assert res["revision"] == 3
        assert res["sessionId"] == "sess_race"
        assert res["pageId"] == "page_race"
        assert res["clientId"] == "tab-fast"
        assert hub.pending_waiter_count == 0

    asyncio.run(run())


def test_board_batch_waits_for_the_requesting_tab_and_event() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        observed_ids = []

        def acknowledge(msg: dict[str, Any]) -> None:
            item = msg["element"]
            observed_ids.append(msg["eventId"])
            matching = {"revision": item["revision"], "sessionId": msg["sessionId"], "pageId": msg["pageId"]}
            pending = hub.pending_waiter_count
            assert pending >= 1
            hub.record_element_ack(item["id"], "rendered", eventId=msg["eventId"], clientId="other-tab", **matching)
            hub.record_element_ack(item["id"], "rendered", eventId="older-event", clientId="requesting-tab", **matching)
            assert hub.pending_waiter_count == pending
            hub.record_element_ack(item["id"], "rendered", eventId=msg["eventId"], clientId="requesting-tab", **matching)
            assert hub.pending_waiter_count == pending - 1

        await hub.connect(DummyWebSocket(on_send=acknowledge))  # type: ignore[arg-type]
        result = await broadcast_board_render_events(
            hub,
            hub.broadcast,
            [
                {"type": "element_updated", "element": {"id": "e1", "revision": 4, "sessionId": "s", "pageId": "p"}},
                {"type": "element_added", "element": {"id": "e2", "revision": 1, "sessionId": "s", "pageId": "p"}},
            ],
            client_id="requesting-tab",
        )
        assert len(set(observed_ids)) == 2
        assert result["rendered"] is True
        assert result["persisted"] is True
        assert result["renderWaitMs"] >= 0
        assert hub.pending_waiter_count == 0

    asyncio.run(run())


def test_status_lifecycle_and_case_normalization() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        exp = hub.register_render_expectation(
            "el_life",
            expected_revision=2,
            session_id="s1",
            page_id="p1",
            expected_status=("rendered", "visible"),
        )
        wait_task = asyncio.create_task(exp.wait(timeout=1.0))
        await asyncio.sleep(0.01)

        hub.record_element_ack("el_life", "Received", revision=2, sessionId="s1", pageId="p1")
        assert hub.element_acks["el_life"] == "received"
        assert not wait_task.done()

        hub.record_element_ack("el_life", "RENDERING", revision=2, sessionId="s1", pageId="p1")
        assert hub.element_acks["el_life"] == "rendering"
        assert not wait_task.done()

        hub.record_element_ack("el_life", "Rendered", revision=2, sessionId="s1", pageId="p1")
        res = await wait_task
        assert res["ok"] is True
        assert res["status"] == "rendered"

        # Subsequent visible ack updates stored status cleanly
        vis = hub.record_element_ack("el_life", "VISIBLE", revision=2, sessionId="s1", pageId="p1")
        assert vis is not None
        assert vis["status"] == "visible"
        assert hub.element_acks["el_life"] == "visible"
        assert hub.pending_waiter_count == 0

    asyncio.run(run())


def test_failure_reaches_waiter_immediately_with_error() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        ws = DummyWebSocket()
        await hub.connect(ws)  # type: ignore[arg-type]

        async def send_fail() -> None:
            hub.record_element_ack(
                "el_katex",
                "Failed",
                revision=1,
                sessionId="s1",
                pageId="p1",
                error="KaTeX parse error: Expected '}'",
            )

        res = await register_and_wait_for_render(
            hub,
            "el_katex",
            broadcast_fn=send_fail,
            expected_revision=1,
            session_id="s1",
            page_id="p1",
            timeout=2.0,
            persisted=True,
        )
        assert res["persisted"] is True
        assert res["rendered"] is False
        assert res["renderStatus"] == "failed"
        assert res["status"] == "failed"
        assert res["renderError"] == "KaTeX parse error: Expected '}'"
        assert res["ok"] is False
        assert hub.pending_waiter_count == 0

    asyncio.run(run())


def test_correlation_rejects_stale_revision_wrong_session_and_wrong_page() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        exp = hub.register_render_expectation(
            "el_corr",
            expected_revision=5,
            session_id="sess_a",
            page_id="page_a",
            event_id="evt_99",
        )
        wait_task = asyncio.create_task(exp.wait(timeout=1.0))
        await asyncio.sleep(0.01)

        # Wrong session
        hub.record_element_ack(
            "el_corr", "rendered", revision=5, sessionId="sess_other", pageId="page_a", eventId="evt_99"
        )
        assert not wait_task.done()

        # Wrong page
        hub.record_element_ack(
            "el_corr", "rendered", revision=5, sessionId="sess_a", pageId="page_other", eventId="evt_99"
        )
        assert not wait_task.done()

        # Stale revision
        hub.record_element_ack(
            "el_corr", "rendered", revision=4, sessionId="sess_a", pageId="page_a", eventId="evt_99"
        )
        assert not wait_task.done()

        # Wrong eventId
        hub.record_element_ack(
            "el_corr", "rendered", revision=5, sessionId="sess_a", pageId="page_a", eventId="evt_old"
        )
        assert not wait_task.done()

        # Matching ack resolves waiter
        hub.record_element_ack(
            "el_corr", "visible", revision=5, sessionId="sess_a", pageId="page_a", eventId="evt_99"
        )
        res = await wait_task
        assert res["ok"] is True
        assert res["status"] == "visible"
        assert res["sessionId"] == "sess_a"
        assert res["pageId"] == "page_a"
        assert res["revision"] == 5
        assert res["eventId"] == "evt_99"
        assert hub.pending_waiter_count == 0

    asyncio.run(run())


def test_element_deleted_resolves_waiter_as_cancelled() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        exp_direct = hub.register_render_expectation("el_del_1", session_id="s1", page_id="p1")
        task_direct = asyncio.create_task(exp_direct.wait(timeout=5.0))

        exp_bcast = hub.register_render_expectation("el_del_2", session_id="s1", page_id="p1")
        task_bcast = asyncio.create_task(exp_bcast.wait(timeout=5.0))
        await asyncio.sleep(0.01)

        # Unrelated page deletion must not cancel waiter
        assert hub.notify_element_deleted("el_del_1", session_id="s1", page_id="p_other") == 0
        assert not task_direct.done()

        # Direct notification resolves waiter
        assert hub.notify_element_deleted("el_del_1", session_id="s1", page_id="p1") == 1
        res_direct = await task_direct
        assert res_direct["ok"] is False
        assert res_direct["status"] == "cancelled"
        assert res_direct["reason"] == "element_deleted"

        # Broadcast element_deleted also resolves waiter cleanly
        await hub.broadcast({"type": "element_deleted", "elementId": "el_del_2", "sessionId": "s1", "pageId": "p1"})
        res_bcast = await task_bcast
        assert res_bcast["ok"] is False
        assert res_bcast["status"] == "cancelled"
        assert res_bcast["reason"] == "element_deleted"
        assert hub.pending_waiter_count == 0

    asyncio.run(run())


def test_cancel_waiters_for_run_cleans_up_with_no_leaks() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        mgr = RenderWaitManager(hub)

        e1 = mgr.register("el_r1", run_id="run_cancel_me")
        e2 = mgr.register("el_r2", run_id="run_cancel_me")
        e_other = mgr.register("el_other", run_id="run_keep")

        t1 = asyncio.create_task(mgr.wait(e1, timeout=5.0))
        t2 = asyncio.create_task(mgr.wait(e2, timeout=5.0))
        t_other = asyncio.create_task(mgr.wait(e_other, timeout=5.0))
        await asyncio.sleep(0.01)

        assert hub.pending_waiter_count == 3
        cancelled = mgr.cancel_run("run_cancel_me")
        assert cancelled == 2

        r1, r2 = await asyncio.gather(t1, t2)
        assert r1["renderStatus"] == "cancelled"
        assert r1["reason"] == "run_cancelled"
        assert r2["renderStatus"] == "cancelled"
        assert "run_cancel_me" not in hub._run_waiters
        assert not t_other.done()

        assert mgr.cancel_elements(["el_other"]) == 1
        r_other = await t_other
        assert r_other["renderStatus"] == "cancelled"
        assert hub.pending_waiter_count == 0
        assert len(hub._run_waiters) == 0

    asyncio.run(run())


def test_missing_clients_skips_wait_immediately() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        assert hub.client_count == 0
        res = await register_and_wait_for_render(hub, "el_skip", expected_revision=1, timeout=5.0)
        assert res["status"] == "skipped"
        assert res["reason"] == "no_clients"
        assert res["persisted"] is True
        assert res["rendered"] is False
        assert res["renderStatus"] == "skipped"
        assert hub.pending_waiter_count == 0

        batch = await wait_for_render_batch(hub, [{"elementId": "el_b1"}, {"elementId": "el_b2"}], timeout=5.0)
        assert batch["skipped"] is True
        assert batch["allPersisted"] is True
        assert batch["allRendered"] is False
        assert batch["summary"]["skipped"] == 2
        assert batch["results"][0]["status"] == "skipped"
        assert batch["results"][0]["reason"] == "no_clients"

    asyncio.run(run())


def test_timeout_returns_timeout_and_cleans_up() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        ws = DummyWebSocket()
        await hub.connect(ws)  # type: ignore[arg-type]

        res = await register_and_wait_for_render(
            hub,
            "el_slow",
            expected_revision=1,
            session_id="s1",
            page_id="p1",
            timeout=0.05,
        )
        assert res["status"] == "timeout"
        assert res["renderStatus"] == "timeout"
        assert res["persisted"] is True
        assert res["rendered"] is False
        assert res["ok"] is False
        assert hub.pending_waiter_count == 0

    asyncio.run(run())


def test_batch_wait_mixed_results_and_tool_heuristics() -> None:
    assert should_wait_for_render(tool_name="whiteboard_add_element", element_type="latex") is True
    assert should_wait_for_render(tool_name="update_element") is True
    assert should_wait_for_render(tool_name="whiteboard_get_state") is False
    assert should_wait_for_render(tool_name="delete_element", element_type="text") is False

    async def run() -> None:
        hub = ConnectionHub()
        ws = DummyWebSocket()
        await hub.connect(ws)  # type: ignore[arg-type]

        async def emit_acks() -> None:
            await asyncio.sleep(0.01)
            hub.record_element_ack("b_ok", "rendered", revision=1, sessionId="s1", pageId="p1")
            hub.record_element_ack("b_fail", "failed", revision=1, sessionId="s1", pageId="p1", error="Bad LaTeX")
            # b_timeout intentionally receives no ack

        items = [
            RenderWaitItem(element_id="b_ok", expected_revision=1, session_id="s1", page_id="p1"),
            RenderWaitItem(element_id="b_fail", expected_revision=1, session_id="s1", page_id="p1"),
            RenderWaitItem(element_id="b_timeout", expected_revision=1, session_id="s1", page_id="p1"),
        ]
        ack_task = asyncio.create_task(emit_acks())
        result = await wait_for_render_batch(hub, items, run_id="run_batch", timeout=0.08)
        await ack_task

        assert result["ok"] is False
        assert result["allPersisted"] is True
        assert result["allRendered"] is False
        assert result["skipped"] is False
        assert result["summary"] == {
            "total": 3,
            "rendered": 1,
            "failed": 1,
            "timeout": 1,
            "cancelled": 0,
            "skipped": 0,
        }
        by_id = {r["elementId"]: r for r in result["results"]}
        assert by_id["b_ok"]["rendered"] is True
        assert by_id["b_fail"]["renderStatus"] == "failed"
        assert by_id["b_fail"]["renderError"] == "Bad LaTeX"
        assert by_id["b_timeout"]["renderStatus"] == "timeout"
        assert hub.pending_waiter_count == 0

    asyncio.run(run())


def test_ws_router_forwards_normalized_ack_fields(tmp_path) -> None:
    app, ctx = _make_ws_app(tmp_path)
    sess = ctx.db.get_session()

    with TestClient(app) as client, client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"

        ws.send_json(
            {
                "type": "element_ack",
                "eventId": "evt_ws_9",
                "elementId": "el_ws_norm",
                "revision": 4,
                "sessionId": sess.id,
                "pageId": sess.activePageId,
                "clientId": "tab-norm",
                "status": "FAILED",
                "error": "Syntax error in \\frac",
            }
        )
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"

    detail = ctx.hub.element_ack_details["el_ws_norm"]
    assert detail["status"] == "failed"
    assert detail["error"] == "Syntax error in \\frac"
    assert detail["eventId"] == "evt_ws_9"
    assert detail["revision"] == 4
    assert detail["sessionId"] == sess.id
    assert detail["pageId"] == sess.activePageId
    assert detail["clientId"] == "tab-norm"
