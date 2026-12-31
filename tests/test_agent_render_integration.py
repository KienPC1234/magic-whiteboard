"""Integration tests verifying OpenAICompatAgentSession consumes render acknowledgements."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from whiteboard.context import ConnectionHub
from whiteboard.db import WhiteboardDB
from whiteboard.openai_agent import OpenAICompatAgentSession


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def accept(self) -> None:
        return None

    async def send_text(self, raw: str) -> None:
        self.sent.append(raw)


def _setup_session(tmp_path: Path) -> tuple[WhiteboardDB, ConnectionHub, OpenAICompatAgentSession, str, str, list[dict[str, Any]]]:
    db = WhiteboardDB(tmp_path / "render_int.db")
    sess = db.ensure_default_session()
    page = db.list_pages(sess.id)[0]
    hub = ConnectionHub()
    events: list[dict[str, Any]] = []

    async def _broadcast(msg: dict[str, Any]) -> None:
        events.append(msg)
        await hub.broadcast(msg)

    agent = OpenAICompatAgentSession(sess.id, db, _broadcast, hub=hub)
    return db, hub, agent, sess.id, page.id, events


def test_agent_skips_render_wait_when_no_clients(tmp_path: Path) -> None:
    async def _run() -> None:
        _db, hub, agent, _sess_id, page_id, events = _setup_session(tmp_path)
        assert hub.client_count == 0

        result = await agent._execute_tool(
            "add_formula",
            {"latex": "x^2 + 1", "x": 100, "y": 100},
            {"pageId": page_id, "_run_id": "run_no_client"},
        )
        assert result["ok"] is True
        assert result["persisted"] is True
        assert result["rendered"] is False
        assert result["renderStatus"] == "skipped"
        assert result["renderReason"] == "no_clients"
        assert hub.pending_waiter_count == 0
        assert any(ev.get("type") == "element_added" for ev in events)

    asyncio.run(_run())


def test_agent_waits_for_rendered_ack_and_returns_success(tmp_path: Path) -> None:
    async def _run() -> None:
        _db, hub, agent, sess_id, page_id, _events = _setup_session(tmp_path)
        ws = _FakeWS()
        await hub.connect(ws)

        async def _simulate_client_ack() -> None:
            for _ in range(50):
                if ws.sent:
                    import json

                    payload = json.loads(ws.sent[-1])
                    if payload.get("type") == "element_added":
                        el = payload["element"]
                        hub.record_element_ack(
                            el["id"],
                            "rendered",
                            revision=el["revision"],
                            sessionId=sess_id,
                            pageId=page_id,
                            eventId=payload.get("eventId"),
                            clientId="tab-1",
                        )
                        return
                await asyncio.sleep(0.01)

        ack_task = asyncio.create_task(_simulate_client_ack())
        result = await agent._execute_tool(
            "add_formula",
            {"latex": "a^2 + b^2 = c^2", "x": 120, "y": 140},
            {"pageId": page_id, "_run_id": "run_ok"},
        )
        await ack_task

        assert result["ok"] is True
        assert result["persisted"] is True
        assert result["rendered"] is True
        assert result["renderStatus"] == "rendered"
        assert hub.pending_waiter_count == 0

    asyncio.run(_run())


def test_agent_receives_render_failure_from_frontend(tmp_path: Path) -> None:
    async def _run() -> None:
        _db, hub, agent, sess_id, page_id, _events = _setup_session(tmp_path)
        ws = _FakeWS()
        await hub.connect(ws)

        async def _simulate_client_failure() -> None:
            for _ in range(50):
                if ws.sent:
                    import json

                    payload = json.loads(ws.sent[-1])
                    if payload.get("type") == "element_added":
                        el = payload["element"]
                        hub.record_element_ack(
                            el["id"],
                            "failed",
                            revision=el["revision"],
                            sessionId=sess_id,
                            pageId=page_id,
                            eventId=payload.get("eventId"),
                            clientId="tab-1",
                            error="KaTeX parse error: undefined control sequence",
                        )
                        return
                await asyncio.sleep(0.01)

        ack_task = asyncio.create_task(_simulate_client_failure())
        result = await agent._execute_tool(
            "add_formula",
            {"latex": "\\badcommand{x}", "x": 120, "y": 180},
            {"pageId": page_id, "_run_id": "run_fail"},
        )
        await ack_task

        assert result["ok"] is True
        assert result["persisted"] is True
        assert result["rendered"] is False
        assert result["renderStatus"] == "failed"
        assert "KaTeX parse error" in result.get("renderError", "")
        assert hub.pending_waiter_count == 0

    asyncio.run(_run())


def test_cancel_active_cleans_up_pending_render_waiters(tmp_path: Path) -> None:
    async def _run() -> None:
        _db, hub, agent, sess_id, page_id, _events = _setup_session(tmp_path)
        ws = _FakeWS()
        await hub.connect(ws)
        agent.state_machine.bind_run(run_id="run_cancel_ack", request_id="req_1")
        agent.state_machine.transition("EXECUTING_TOOL", run_id="run_cancel_ack", request_id="req_1")

        exp = hub.register_render_expectation(
            "el_pending_1",
            expected_revision=1,
            session_id=sess_id,
            page_id=page_id,
            run_id="run_cancel_ack",
        )
        assert hub.pending_waiter_count == 1

        wait_task = asyncio.create_task(exp.wait(timeout=5.0))
        await asyncio.sleep(0.01)
        await agent.cancel_active()
        res = await wait_task

        assert res["status"] == "cancelled"
        assert hub.pending_waiter_count == 0

    asyncio.run(_run())
