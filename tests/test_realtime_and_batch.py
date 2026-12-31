"""Tests for ConnectionHub acks, atomic /api/batch, classroom prompts, and WS safety."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from whiteboard.agent_manager import AgentSessionManager
from whiteboard.context import MAX_STORED_ACKS, AppContext, ConnectionHub
from whiteboard.db import WhiteboardDB
from whiteboard.routers.board import build_board_router
from whiteboard.routers.classroom import build_classroom_router
from whiteboard.routers.ws import build_ws_router


class RecordingWebSocket:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        return None

    async def send_text(self, raw: str) -> None:
        self.messages.append(json.loads(raw))


def _make_test_app(tmp_path) -> tuple[FastAPI, AppContext]:
    db = WhiteboardDB(db_path=tmp_path / "whiteboard.sqlite3")
    db.ensure_default_session()
    hub = ConnectionHub()
    agent_mgr = AgentSessionManager(db, lambda msg: hub.broadcast(msg))
    ctx = AppContext(db=db, hub=hub, agent_mgr=agent_mgr)
    app = FastAPI()
    app.include_router(build_board_router(ctx))
    app.include_router(build_classroom_router(ctx))
    app.include_router(build_ws_router(ctx))
    return app, ctx


def test_hub_wait_for_ack_success_async() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        wait_task = asyncio.create_task(
            hub.wait_for_ack("el_1", expected_revision=2, expected_status=("rendered", "visible"), timeout=1.0)
        )
        await asyncio.sleep(0.01)
        # Non-matching status should not resolve waiter
        hub.record_element_ack("el_1", "received", revision=2, clientId="tab-1")
        assert not wait_task.done()

        hub.record_element_ack(
            "el_1",
            "rendered",
            eventId="evt_10",
            revision=2,
            sessionId="sess_1",
            pageId="page_1",
            clientId="tab-1",
        )
        res = await wait_task
        assert res["ok"] is True
        assert res["status"] == "rendered"
        assert res["elementId"] == "el_1"
        assert res["eventId"] == "evt_10"
        assert res["revision"] == 2
        assert res["clientId"] == "tab-1"
        assert "el_1" not in hub._ack_waiters

    asyncio.run(run())


def test_hub_wait_for_ack_returns_existing_match() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        hub.record_element_ack("el_pre", "visible", revision=3, clientId="tab-a")
        res = await hub.wait_for_ack("el_pre", expected_revision=2, timeout=0.2)
        assert res["ok"] is True
        assert res["status"] == "visible"
        assert res["revision"] == 3

    asyncio.run(run())


def test_hub_wait_for_ack_failed() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        wait_task = asyncio.create_task(
            hub.wait_for_ack("el_fail", expected_revision=1, timeout=1.0)
        )
        await asyncio.sleep(0.01)
        hub.record_element_ack("el_fail", "failed", revision=1, error="KaTeX parse error")
        res = await wait_task
        assert res["ok"] is False
        assert res["status"] == "failed"
        assert res["error"] == "KaTeX parse error"

    asyncio.run(run())


def test_hub_ignores_stale_revision_ack() -> None:
    hub = ConnectionHub()
    first = hub.record_element_ack("el_rev", "rendered", revision=5, clientId="c1")
    assert first is not None
    stale = hub.record_element_ack("el_rev", "failed", revision=4, clientId="c2", error="old")
    assert stale is None
    assert hub.element_acks["el_rev"] == "rendered"
    assert hub.element_ack_details["el_rev"]["revision"] == 5
    assert hub.element_ack_details["el_rev"]["clientId"] == "c1"


def test_hub_wait_for_ack_timeout_cleanup() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        res = await hub.wait_for_ack("el_timeout", expected_revision=1, timeout=0.05)
        assert res == {"ok": False, "status": "timeout", "elementId": "el_timeout"}
        assert "el_timeout" not in hub._ack_waiters

    asyncio.run(run())


def test_hub_wait_for_ack_cancellation_cleanup() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        task = asyncio.create_task(hub.wait_for_ack("el_cancel", timeout=5.0))
        await asyncio.sleep(0.01)
        assert "el_cancel" in hub._ack_waiters
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert "el_cancel" not in hub._ack_waiters

    asyncio.run(run())


def test_hub_acks_bounded_and_broadcast_event_id() -> None:
    async def run() -> None:
        hub = ConnectionHub()
        for i in range(MAX_STORED_ACKS + 25):
            hub.record_element_ack(f"el_{i}", "rendered", revision=1)
        assert len(hub.element_acks) == MAX_STORED_ACKS
        assert len(hub.element_ack_details) == MAX_STORED_ACKS
        assert "el_0" not in hub.element_acks
        assert f"el_{MAX_STORED_ACKS + 24}" in hub.element_acks

        ws = RecordingWebSocket()
        await hub.connect(ws)  # type: ignore[arg-type]
        await hub.broadcast({"type": "element_added", "element": {"id": "a"}})
        await hub.broadcast({"type": "element_updated", "element": {"id": "a"}})
        await hub.broadcast({"type": "element_added", "eventId": "custom_1", "element": {"id": "b"}})
        await hub.broadcast({"type": "laser", "x": 1, "y": 2})
        await asyncio.sleep(0)

        assert ws.messages[0]["eventId"] == "evt_1"
        assert ws.messages[1]["eventId"] == "evt_2"
        assert ws.messages[2]["eventId"] == "custom_1"
        assert "eventId" not in ws.messages[3]

    asyncio.run(run())


def test_slow_socket_does_not_delay_healthy_client() -> None:
    class SlowSocket(RecordingWebSocket):
        async def send_text(self, raw: str) -> None:
            await asyncio.Event().wait()

    async def run() -> None:
        hub = ConnectionHub()
        slow = SlowSocket()
        fast = RecordingWebSocket()
        slow_sender = await hub.connect(slow)  # type: ignore[arg-type]
        fast_sender = await hub.connect(fast)  # type: ignore[arg-type]
        for index in range(600):
            await hub.broadcast({"type": "element_updated", "element": {"id": str(index)}})
            await asyncio.sleep(0)
        assert [event["element"]["id"] for event in fast.messages] == [str(index) for index in range(600)]
        assert slow_sender.cancelled()
        assert hub.client_count == 1
        hub.disconnect(fast)  # type: ignore[arg-type]
        await asyncio.gather(fast_sender, return_exceptions=True)

    asyncio.run(run())


def test_api_batch_atomic_commit_rollback_and_dedup(tmp_path) -> None:
    app, ctx = _make_test_app(tmp_path)
    sess = ctx.db.get_session()
    pid = sess.activePageId
    assert pid is not None

    events: list[dict[str, Any]] = []
    orig_broadcast = ctx.hub.broadcast_batch

    async def capture_broadcast(messages: list[dict[str, Any]]) -> None:
        events.extend(messages)
        await orig_broadcast(messages)

    ctx.hub.broadcast_batch = capture_broadcast  # type: ignore[method-assign]

    with TestClient(app) as client:
        # 1. Atomic commit succeeds and broadcasts events
        resp = client.post(
            "/api/batch",
            json={
                "sessionId": sess.id,
                "pageId": pid,
                "author": "agent",
                "label": "Two notes",
                "transactionId": "tx_commit_1",
                "actions": [
                    {"op": "add", "element": {"type": "text", "content": "One", "x": 10, "y": 10}},
                    {"op": "add", "element": {"type": "text", "content": "Two", "x": 10, "y": 80}},
                ],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["deduplicated"] is False
        assert body["transactionId"] == "tx_commit_1"
        assert len(body["results"]) == 2
        assert len(events) == 2
        assert len(ctx.db.get_elements(pid)) == 2

        # 2. Duplicate transactionId deduplicates cleanly and broadcasts nothing
        events.clear()
        dup = client.post(
            "/api/batch",
            json={
                "sessionId": sess.id,
                "pageId": pid,
                "author": "agent",
                "transactionId": "tx_commit_1",
                "actions": [
                    {"op": "add", "element": {"type": "text", "content": "Duplicate", "x": 50, "y": 50}},
                ],
            },
        )
        assert dup.status_code == 200
        assert dup.json()["deduplicated"] is True
        assert len(events) == 0
        assert len(ctx.db.get_elements(pid)) == 2

        # 3. Failure in second action rolls back first action and broadcasts nothing
        events.clear()
        fail = client.post(
            "/api/batch",
            json={
                "sessionId": sess.id,
                "pageId": pid,
                "author": "agent",
                "transactionId": "tx_rollback_1",
                "actions": [
                    {"op": "add", "element": {"type": "text", "content": "ShouldRollback", "x": 200, "y": 200}},
                    {"op": "update", "id": "missing_element_id", "patch": {"content": "Nope"}},
                ],
            },
        )
        assert fail.status_code in (400, 404)
        assert len(events) == 0
        contents = [e.content for e in ctx.db.get_elements(pid)]
        assert "ShouldRollback" not in contents
        assert len(contents) == 2

        # 4. Undo and redo expose conflicts and skippedIds
        undo_resp = client.post(f"/api/undo?session_id={sess.id}&author=agent&page_id={pid}")
        assert undo_resp.status_code == 200
        undo_body = undo_resp.json()
        assert undo_body["ok"] is True
        assert "conflicts" in undo_body
        assert "skippedIds" in undo_body

        redo_resp = client.post(f"/api/redo?session_id={sess.id}&author=agent&page_id={pid}")
        assert redo_resp.status_code == 200
        redo_body = redo_resp.json()
        assert redo_body["ok"] is True
        assert "conflicts" in redo_body
        assert "skippedIds" in redo_body


def test_api_batch_broadcast_failure_returns_warning(tmp_path) -> None:
    app, ctx = _make_test_app(tmp_path)
    sess = ctx.db.get_session()
    pid = sess.activePageId
    assert pid is not None

    async def failing_broadcast(_: list[dict[str, Any]]) -> None:
        raise RuntimeError("socket exploded")

    ctx.hub.broadcast_batch = failing_broadcast  # type: ignore[method-assign]

    with TestClient(app) as client:
        resp = client.post(
            "/api/batch",
            json={
                "sessionId": sess.id,
                "pageId": pid,
                "author": "agent",
                "actions": [{"op": "add", "element": {"type": "text", "content": "Persisted", "x": 0, "y": 0}}],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert "broadcastWarning" in body
        assert "socket exploded" in body["broadcastWarning"]
        assert len(ctx.db.get_elements(pid)) == 1


def test_batch_rejects_cross_session_add_and_stale_group_edit_atomically(tmp_path):
    app, ctx = _make_test_app(tmp_path)
    first = ctx.db.get_session()
    second = ctx.db.create_session("Another session")
    assert first.activePageId and second.activePageId
    with TestClient(app) as client:
        response = client.post("/api/batch", json={
            "sessionId": first.id, "pageId": first.activePageId,
            "actions": [
                {"op": "add", "element": {"id": "valid", "type": "text"}},
                {"op": "add", "element": {"id": "foreign", "type": "text", "pageId": second.activePageId}},
            ],
        })
        assert response.status_code == 404
        assert ctx.db.get_elements(first.activePageId) == ctx.db.get_elements(second.activePageId) == []

        added = client.post("/api/batch", json={
            "sessionId": first.id, "pageId": first.activePageId, "author": "student",
            "actions": [{"op": "add", "element": {"id": f"text_{i}", "type": "text", "x": i}} for i in (1, 2)],
        })
        assert added.status_code == 200
        edited = client.post("/api/batch", json={
            "sessionId": first.id, "pageId": first.activePageId, "author": "student",
            "actions": [
                {"op": "update", "id": "text_1", "expectedRevision": 1, "patch": {"x": 20}},
                {"op": "update", "id": "text_2", "expectedRevision": 0, "patch": {"x": 30}},
            ],
        })
        assert edited.status_code == 400
        assert {element.id: element.x for element in ctx.db.get_elements(first.activePageId)} == {"text_1": 1, "text_2": 2}


def test_classroom_prompts_list_and_respond(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "agy")
    monkeypatch.setattr("whiteboard.llm_config.LLM_CONFIG_PATH", tmp_path / "llm.json")
    app, ctx = _make_test_app(tmp_path)
    sess = ctx.db.get_session()
    pid = sess.activePageId
    assert pid is not None

    prompt = ctx.db.create_pending_prompt(
        session_id=sess.id,
        page_id=pid,
        request_id="req_1",
        run_id="run_1",
        question="2 + 2 bằng mấy?",
        hint="Đếm thêm 2",
    )

    events: list[dict[str, Any]] = []
    orig_broadcast = ctx.hub.broadcast

    async def capture_broadcast(msg: dict[str, Any]) -> None:
        events.append(msg)
        await orig_broadcast(msg)

    ctx.hub.broadcast = capture_broadcast  # type: ignore[method-assign]

    with TestClient(app) as client:
        listing = client.get(f"/api/classroom/prompts?session_id={sess.id}")
        assert listing.status_code == 200
        ldata = listing.json()
        assert ldata["ok"] is True
        assert ldata["sessionId"] == sess.id
        assert ldata["activePrompt"]["id"] == prompt["id"]
        assert len(ldata["prompts"]) == 1

        bad_action = client.post(
            f"/api/classroom/prompts/{prompt['id']}/respond",
            json={"sessionId": sess.id, "action": "invalid_action", "response": "x"},
        )
        assert bad_action.status_code == 400

        hint = client.post(
            f"/api/classroom/prompts/{prompt['id']}/respond",
            json={"sessionId": sess.id, "action": "hint"},
        )
        assert hint.status_code == 200 and hint.json()["hint"] == "Đếm thêm 2"
        assert hint.json()["prompt"]["status"] == "waiting"
        assert not any(event.get("type") == "student_prompt_resolved" for event in events)

        ok_resp = client.post(
            f"/api/classroom/prompts/{prompt['id']}/respond",
            json={"sessionId": sess.id, "action": "answer", "response": "4"},
        )
        assert ok_resp.status_code == 200
        rdata = ok_resp.json()
        assert rdata["ok"] is True
        assert rdata["prompt"]["status"] == "answered"
        assert rdata["prompt"]["studentResponse"] == "4"
        assert any(e.get("type") == "student_prompt_resolved" for e in events)

        already = client.post(
            f"/api/classroom/prompts/{prompt['id']}/respond",
            json={"sessionId": sess.id, "action": "skip", "response": ""},
        )
        assert already.status_code == 404


def test_openai_checkpoint_protects_lifecycle_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setattr("whiteboard.llm_config.LLM_CONFIG_PATH", tmp_path / "llm.json")
    app, ctx = _make_test_app(tmp_path)
    session = ctx.db.get_session()
    prompt = ctx.db.create_pending_prompt(session.id, session.activePageId, "request", "run", "Bạn thử bước nào?")
    with TestClient(app) as client:
        proposed = client.post("/api/classroom/status", json={"sessionId": session.id, "status": "IDLE"})
        assert proposed.status_code == 409
        clearing = client.delete("/api/classroom/messages", params={"session_id": session.id, "reset_agent": False})
        assert clearing.status_code == 409
        status = client.get("/api/classroom/status", params={"session_id": session.id}).json()["agent"]
        assert status["status"] == "WAITING_FOR_STUDENT" and status["activePrompt"]["id"] == prompt["id"]


def test_ws_structured_ack_and_malformed_viewport(tmp_path) -> None:
    app, ctx = _make_test_app(tmp_path)
    sess = ctx.db.get_session()

    with TestClient(app) as client, client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"

        ws.send_json(
            {
                "type": "element_ack",
                "eventId": "evt_7",
                "elementId": "el_ws_1",
                "revision": 3,
                "sessionId": sess.id,
                "pageId": sess.activePageId,
                "clientId": "tab-xyz",
                "status": "rendered",
                "error": None,
            }
        )
        # Malformed viewport must not crash or close the socket
        ws.send_json({"type": "viewport", "sessionId": sess.id, "viewport": {"x": "bad", "zoom": -999}})
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"

    detail = ctx.hub.element_ack_details["el_ws_1"]
    assert detail["eventId"] == "evt_7"
    assert detail["revision"] == 3
    assert detail["clientId"] == "tab-xyz"
    assert detail["status"] == "rendered"
