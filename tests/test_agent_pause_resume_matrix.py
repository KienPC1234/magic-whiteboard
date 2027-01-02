"""Pause/resume matrix QA tests for OpenAICompatAgentSession."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Self

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from whiteboard import openai_agent
from whiteboard.agent import AgentState
from whiteboard.agent_manager import AgentSessionManager
from whiteboard.context import AppContext, ConnectionHub
from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate, ElementStyle
from whiteboard.openai_agent import OpenAICompatAgentSession
from whiteboard.routers.classroom import build_classroom_router


def _make_sse_bytes(chunks: list[dict[str, Any]]) -> bytes:
    lines = [f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n" for chunk in chunks]
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode("utf-8")


def _tool_call_sse(tool_calls: list[dict[str, Any]], content: str = "") -> bytes:
    chunks: list[dict[str, Any]] = []
    if content:
        chunks.append({"choices": [{"delta": {"content": content}, "finish_reason": None}]})
    delta_tcs = [
        {
            "index": idx,
            "id": tc["id"],
            "function": {
                "name": tc["name"],
                "arguments": json.dumps(tc["arguments"], ensure_ascii=False),
            },
        }
        for idx, tc in enumerate(tool_calls)
    ]
    chunks.append({"choices": [{"delta": {"tool_calls": delta_tcs}, "finish_reason": None}]})
    chunks.append({"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
    return _make_sse_bytes(chunks)


def _text_sse(text: str) -> bytes:
    return _make_sse_bytes([
        {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ])


class _FakeStreamResponse:
    def __init__(self, body: bytes, status_code: int = 200) -> None:
        self._body = body
        self.status_code = status_code

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def aread(self) -> bytes:
        return self._body

    async def aiter_lines(self):
        for line in self._body.decode("utf-8").splitlines():
            yield line


class _FakeAsyncClient:
    """Minimal httpx.AsyncClient drop-in replaying scripted SSE bytes or HTTP errors."""

    def __init__(
        self,
        responses: list[bytes | tuple[int, bytes]],
        captured_payloads: list[dict[str, Any]] | None = None,
    ) -> None:
        self._responses = responses
        self._captured = captured_payloads

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    def stream(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> _FakeStreamResponse:
        del method, url, headers
        if self._captured is not None and json is not None:
            self._captured.append(json)
        item = self._responses.pop(0) if self._responses else _text_sse("OK")
        if isinstance(item, tuple):
            status_code, body = item
            return _FakeStreamResponse(body, status_code=status_code)
        return _FakeStreamResponse(item)


def _patch_llm(
    monkeypatch: pytest.MonkeyPatch,
    responses: list[bytes | tuple[int, bytes]],
    captured: list[dict[str, Any]] | None = None,
) -> None:
    monkeypatch.setattr(
        openai_agent,
        "load_llm_config",
        lambda: {
            "provider": "openai_compat",
            "baseUrl": "https://mock.local/v1",
            "model": "mock-tutor",
            "apiKey": "sk-test-only",
            "maxSteps": 6,
            "temperature": 0.0,
            "adaptiveTools": False,
        },
    )
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda cfg=None: "sk-test-only")

    def _client_factory(*args: Any, **kwargs: Any) -> _FakeAsyncClient:
        del args, kwargs
        return _FakeAsyncClient(responses, captured)

    monkeypatch.setattr(httpx, "AsyncClient", _client_factory)


def _setup_session(
    tmp_path: Path, name: str = "matrix"
) -> tuple[Path, WhiteboardDB, str, str, list[dict[str, Any]], OpenAICompatAgentSession]:
    db_path = tmp_path / f"{name}.db"
    db = WhiteboardDB(db_path)
    sess = db.create_session(title=f"Session {name}")
    page_id = sess.activePageId or db.list_pages(sess.id)[0].id
    events: list[dict[str, Any]] = []

    async def broadcast(ev: dict[str, Any]) -> None:
        events.append(ev)

    agent = OpenAICompatAgentSession(sess.id, db, broadcast)
    return db_path, db, sess.id, page_id, events, agent


def test_ask_student_blocks_all_following_mutable_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, events, agent = _setup_session(tmp_path, "block_mut")
    existing = db.add_element(
        session_id,
        page_id,
        ElementCreate(
            type="text",
            author="student",
            x=40.0,
            y=40.0,
            width=120.0,
            height=40.0,
            content="Original",
            style=ElementStyle(),
        ),
    )

    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse(
            [
                {
                    "id": "call_ask",
                    "name": "ask_student",
                    "arguments": {"question": "Bạn thử bước đầu trước nhé?", "hint": "Chuyển vế."},
                },
                {
                    "id": "call_formula",
                    "name": "add_formula",
                    "arguments": {"latex": "x = 5"},
                },
                {
                    "id": "call_text",
                    "name": "add_text",
                    "arguments": {"text": "Đáp án lộ sớm"},
                },
                {
                    "id": "call_sticky",
                    "name": "add_sticky",
                    "arguments": {"text": "Ghi chú lộ sớm"},
                },
                {
                    "id": "call_update",
                    "name": "update_element",
                    "arguments": {"elementId": existing.id, "content": "Overwritten"},
                },
            ],
            content="Dừng lại suy nghĩ nhé.",
        )
    ]
    _patch_llm(monkeypatch, responses)

    async def run() -> None:
        await agent.enqueue_message("Giải phương trình", context={"pageId": page_id})
        assert agent._runner is not None
        await agent._runner

    asyncio.run(run())

    assert agent.status == "WAITING_FOR_STUDENT"
    assert agent.state_machine.current_state == AgentState.WAITING_FOR_STUDENT

    elements = db.get_elements(page_id)
    assert len(elements) == 1
    assert elements[0].id == existing.id
    assert elements[0].content == "Original"

    prompt = db.get_active_pending_prompt(session_id)
    assert prompt is not None
    skipped = prompt["context"]["skipped_tools"]
    assert [item["name"] for item in skipped] == [
        "add_formula",
        "add_text",
        "add_sticky",
        "update_element",
    ]
    assert any(ev.get("type") == "student_prompt" for ev in events)


def test_answer_resumes_once_and_evaluates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, events, agent = _setup_session(tmp_path, "answer")
    captured: list[dict[str, Any]] = []
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {
                "id": "c_ask",
                "name": "ask_student",
                "arguments": {"question": "2x + 4 = 10 thì x bằng bao nhiêu?"},
            }
        ]),
        _text_sse("Đúng rồi! x = 3."),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> dict[str, Any]:
        await agent.enqueue_message("Giải 2x + 4 = 10", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt is not None
        res = await agent.respond_to_prompt(prompt["id"], action="answer", response="x = 3")
        await agent._runner  # type: ignore[misc]
        return res

    res = asyncio.run(run())
    assert res["ok"] is True
    assert res["action"] == "answer"
    assert res["prompt"]["status"] == "answered"
    assert len(captured) == 2
    last_msg = captured[1]["messages"][-1]["content"]
    assert "2x + 4 = 10 thì x bằng bao nhiêu?" in last_msg
    assert "x = 3" in last_msg
    assert agent.status == "IDLE"
    assert db.get_active_pending_prompt(session_id) is None
    resolved = [ev for ev in events if ev.get("type") == "student_prompt_resolved"]
    assert len(resolved) == 1
    assert resolved[0]["status"] == "answered"


@pytest.mark.parametrize("action", ["answer", "cancel"])
def test_prompt_resolution_releases_queue_in_teaching_order(tmp_path, monkeypatch, action):
    _, db, session_id, page_id, events, agent = _setup_session(tmp_path, action)
    responses = [_tool_call_sse([{
        "id": "ask", "name": "ask_student", "arguments": {"question": "Bước tiếp theo là gì?"},
    }])]
    if action == "answer":
        responses.append(_text_sse("Phản hồi câu trả lời của học sinh."))
    responses.append(_text_sse("Phản hồi yêu cầu đã xếp hàng."))
    _patch_llm(monkeypatch, responses)

    async def run():
        await agent.enqueue_message("Dạy mình bài này", context={"pageId": page_id})
        await agent._runner
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt
        await agent.enqueue_message("Câu hỏi xếp hàng", request_id="queued", context={"pageId": page_id})
        assert agent.status == "WAITING_FOR_STUDENT" and len(agent.queue) == 1
        result = await agent.respond_to_prompt(prompt["id"], action=action, response="Trừ 2 ở hai vế")
        assert result["ok"]
        await agent._runner
        done = [event for event in events if event.get("type") == "chat_done"][-(2 if action == "answer" else 1):]
        expected = [result["continuationRequestId"], "queued"] if action == "answer" else ["queued"]
        assert [event["requestId"] for event in done] == expected
        assert agent.status == "IDLE" and not agent.queue
        latest = [event["agent"] for event in events if event.get("type") == "classroom_status"][-1]
        assert latest["activeRequestId"] is None
        assert latest["lastRunMetrics"]["requestId"] == "queued"

    asyncio.run(run())


def test_shutdown_and_restore_keep_the_student_checkpoint(tmp_path, monkeypatch):
    _, db, session_id, page_id, events, agent = _setup_session(tmp_path, "shutdown")
    _patch_llm(monkeypatch, [_tool_call_sse([{
        "id": "ask", "name": "ask_student", "arguments": {"question": "Bạn thử bước đầu?"},
    }])])

    async def run():
        await agent.enqueue_message("Dạy mình bài này", context={"pageId": page_id})
        await agent._runner
        original = db.get_active_pending_prompt(session_id)
        assert original
        await agent.enqueue_message("Một lượt trong hàng đợi", request_id="discarded", context={"pageId": page_id})
        await agent.shutdown()
        restored = OpenAICompatAgentSession(session_id, db, agent.broadcast)
        assert await restored.ensure_started()
        assert restored.snapshot()["activePrompt"]["id"] == original["id"]
        await restored.enqueue_message("Một lượt mới", context={"pageId": page_id})
        assert restored.status == "WAITING_FOR_STUDENT" and restored._runner is None
        assert any(event.get("requestId") == "discarded" and event["type"] == "chat_cancelled" for event in events)
        await restored.stop()
        assert db.get_active_pending_prompt(session_id) is None

    asyncio.run(run())


def test_board_submit_resumes_with_board_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, events, agent = _setup_session(tmp_path, "board_submit")
    captured: list[dict[str, Any]] = []
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {
                "id": "c_ask",
                "name": "ask_student",
                "arguments": {"question": "Hãy vẽ đồ thị y = 2x lên bảng."},
            }
        ]),
        _text_sse("Mình đã xem bài làm trên bảng của bạn."),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> dict[str, Any]:
        await agent.enqueue_message("Luyện vẽ đồ thị", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt is not None
        res = await agent.respond_to_prompt(
            prompt["id"],
            action="board_submit",
            response="Đã vẽ đường thẳng qua (0,0) và (1,2)",
            context={"selectedIds": ["el_work_1"], "pageId": page_id},
        )
        await agent._runner  # type: ignore[misc]
        return res

    res = asyncio.run(run())
    assert res["ok"] is True
    assert res["action"] == "board_submit"
    assert res["prompt"]["status"] == "answered"
    assert len(captured) == 2
    last_msg = captured[1]["messages"][-1]["content"]
    assert "submitted their work on the board" in last_msg
    assert "Đã vẽ đường thẳng qua (0,0) và (1,2)" in last_msg
    assert "el_work_1" in last_msg
    assert agent.status == "IDLE"
    resolved = [ev for ev in events if ev.get("type") == "student_prompt_resolved"]
    assert len(resolved) == 1
    assert resolved[0]["action"] == "board_submit"


def test_hint_keeps_prompt_waiting_without_llm_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, _events, agent = _setup_session(tmp_path, "hint")
    captured: list[dict[str, Any]] = []
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {
                "id": "c_ask",
                "name": "ask_student",
                "arguments": {"question": "Tính đạo hàm của sin(x)?", "hint": "Nhớ cặp sin/cos."},
            }
        ]),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> tuple[dict[str, Any], dict[str, Any] | None]:
        await agent.enqueue_message("Đạo hàm sin(x)", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt is not None
        hint_res = await agent.respond_to_prompt(prompt["id"], action="hint")
        after = db.get_active_pending_prompt(session_id)
        return hint_res, after

    hint_res, after = asyncio.run(run())
    assert hint_res["ok"] is True
    assert hint_res["action"] == "hint"
    assert hint_res["hint"] == "Nhớ cặp sin/cos."
    assert after is not None
    assert after["status"] == "waiting"
    assert agent.status == "WAITING_FOR_STUDENT"
    assert len(captured) == 1


def test_skip_resolves_as_skipped_and_resumes_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, events, agent = _setup_session(tmp_path, "skip")
    captured: list[dict[str, Any]] = []
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {
                "id": "c_ask",
                "name": "ask_student",
                "arguments": {"question": "Câu khó này bạn thử nhé?"},
            }
        ]),
        _text_sse("Không sao, mình giải thích bước tiếp theo."),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> dict[str, Any]:
        await agent.enqueue_message("Giảng bài khó", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt is not None
        res = await agent.respond_to_prompt(prompt["id"], action="skip")
        await agent._runner  # type: ignore[misc]
        return res

    res = asyncio.run(run())
    assert res["ok"] is True
    assert res["action"] == "skip"
    assert res["prompt"]["status"] == "skipped"
    assert db.get_active_pending_prompt(session_id) is None
    assert len(captured) == 2
    assert "bỏ qua" in captured[1]["messages"][-1]["content"]
    assert agent.status == "IDLE"
    resolved = [ev for ev in events if ev.get("type") == "student_prompt_resolved"]
    assert len(resolved) == 1
    assert resolved[0]["status"] == "skipped"


def test_cancel_action_resolves_cancelled_and_leaves_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, events, agent = _setup_session(tmp_path, "cancel_action")
    captured: list[dict[str, Any]] = []
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {
                "id": "c_ask",
                "name": "ask_student",
                "arguments": {"question": "Bạn làm thử?"},
            }
        ]),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> dict[str, Any]:
        await agent.enqueue_message("Hỏi bài", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt is not None
        return await agent.respond_to_prompt(prompt["id"], action="cancel")

    res = asyncio.run(run())
    assert res["ok"] is True
    assert res["action"] == "cancel"
    assert res["prompt"]["status"] == "cancelled"
    assert db.get_active_pending_prompt(session_id) is None
    assert agent.status == "IDLE"
    assert agent.state_machine.current_state == AgentState.IDLE
    assert len(captured) == 1
    resolved = [ev for ev in events if ev.get("type") == "student_prompt_resolved"]
    assert len(resolved) == 1
    assert resolved[0]["status"] == "cancelled"


def test_restart_restores_pending_prompt_and_resolves_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path, db1, session_id, page_id, _events1, agent1 = _setup_session(tmp_path, "restart")
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {
                "id": "c_ask",
                "name": "ask_student",
                "arguments": {"question": "Tích phân của 2x là gì?", "hint": "Nguyên hàm lũy thừa."},
            }
        ]),
        _text_sse("Chuẩn! x² + C."),
    ]
    _patch_llm(monkeypatch, responses)

    async def run() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
        await agent1.enqueue_message("Hỏi tích phân", context={"pageId": page_id})
        await agent1._runner  # type: ignore[misc]
        original_prompt = agent1.snapshot()["activePrompt"]
        assert original_prompt is not None

        # Simulate backend restart / browser refresh with fresh DB + agent instances
        db2 = WhiteboardDB(db_path)
        events2: list[dict[str, Any]] = []

        async def b2(ev: dict[str, Any]) -> None:
            events2.append(ev)

        agent2 = OpenAICompatAgentSession(session_id, db2, b2)
        restored = agent2.snapshot()["activePrompt"]
        assert restored is not None
        assert restored["id"] == original_prompt["id"]
        assert restored["question"] == "Tích phân của 2x là gì?"
        assert restored["hint"] == "Nguyên hàm lũy thừa."

        first = await agent2.respond_to_prompt(restored["id"], action="answer", response="x^2 + C")
        await agent2._runner  # type: ignore[misc]
        second = await agent2.respond_to_prompt(restored["id"], action="answer", response="Lần 2")
        return original_prompt, restored, first, second

    original, restored, first, second = asyncio.run(run())
    assert original["id"] == restored["id"]
    assert first["ok"] is True
    assert first["prompt"]["status"] == "answered"
    assert second["ok"] is False
    assert second["ignored"] is True
    assert db1.get_active_pending_prompt(session_id) is None


def test_concurrent_duplicate_submission_allows_only_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, events, agent = _setup_session(tmp_path, "concurrent")
    captured: list[dict[str, Any]] = []
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {
                "id": "c_ask",
                "name": "ask_student",
                "arguments": {"question": "3 + 5 bằng mấy?"},
            }
        ]),
        _text_sse("Đúng là 8."),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> tuple[dict[str, Any], dict[str, Any]]:
        await agent.enqueue_message("Cộng số", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt is not None

        res_a, res_b = await asyncio.gather(
            agent.respond_to_prompt(prompt["id"], action="answer", response="8 (tab A)"),
            agent.respond_to_prompt(prompt["id"], action="answer", response="8 (tab B)"),
        )
        if agent._runner is not None:
            await agent._runner
        return res_a, res_b

    res_a, res_b = asyncio.run(run())
    outcomes = [res_a, res_b]
    winners = [r for r in outcomes if r.get("ok") is True]
    losers = [r for r in outcomes if r.get("ok") is False and r.get("ignored") is True]

    assert len(winners) == 1
    assert len(losers) == 1
    assert len(captured) == 2
    resolved = [ev for ev in events if ev.get("type") == "student_prompt_resolved"]
    assert len(resolved) == 1


def test_session_switch_keeps_a_waiting_while_b_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "switch.db"
    db = WhiteboardDB(db_path)
    sa = db.create_session(title="Session A")
    sb = db.create_session(title="Session B")
    pa = sa.activePageId or db.list_pages(sa.id)[0].id
    pb = sb.activePageId or db.list_pages(sb.id)[0].id

    async def noop(ev: dict[str, Any]) -> None:
        del ev

    agent_a = OpenAICompatAgentSession(sa.id, db, noop)
    agent_b = OpenAICompatAgentSession(sb.id, db, noop)

    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {
                "id": "c_ask_a",
                "name": "ask_student",
                "arguments": {"question": "Câu hỏi riêng ở phiên A"},
            }
        ]),
        _text_sse("Trả lời bình thường ở phiên B."),
    ]
    _patch_llm(monkeypatch, responses)

    async def run() -> None:
        await agent_a.enqueue_message("Học phiên A", context={"pageId": pa})
        await agent_a._runner  # type: ignore[misc]
        assert agent_a.status == "WAITING_FOR_STUDENT"

        await agent_b.enqueue_message("Hỏi nhanh phiên B", context={"pageId": pb})
        await agent_b._runner  # type: ignore[misc]
        assert agent_b.status == "IDLE"

        assert agent_a.status == "WAITING_FOR_STUDENT"
        assert db.get_active_pending_prompt(sa.id) is not None
        assert db.get_active_pending_prompt(sb.id) is None

    asyncio.run(run())


def test_stale_response_from_older_prompt_ignored_when_newer_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, _events, agent = _setup_session(tmp_path, "stale_newer")
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {"id": "c1", "name": "ask_student", "arguments": {"question": "Câu hỏi 1"}}
        ]),
        _tool_call_sse([
            {"id": "c2", "name": "ask_student", "arguments": {"question": "Câu hỏi 2"}}
        ]),
    ]
    _patch_llm(monkeypatch, responses)

    async def run() -> tuple[str, str, dict[str, Any]]:
        await agent.enqueue_message("Bắt đầu", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]
        p1 = db.get_active_pending_prompt(session_id)
        assert p1 is not None

        res1 = await agent.respond_to_prompt(p1["id"], action="answer", response="Trả lời 1")
        assert res1["ok"] is True
        await agent._runner  # type: ignore[misc]

        p2 = db.get_active_pending_prompt(session_id)
        assert p2 is not None
        assert p2["id"] != p1["id"]

        stale = await agent.respond_to_prompt(p1["id"], action="answer", response="Trả lời trễ")
        return p1["id"], p2["id"], stale

    _p1_id, p2_id, stale = asyncio.run(run())
    assert stale["ok"] is False
    assert stale["ignored"] is True
    active = db.get_active_pending_prompt(session_id)
    assert active is not None
    assert active["id"] == p2_id
    assert active["status"] == "waiting"
    assert agent.status == "WAITING_FOR_STUDENT"


def test_provider_failure_after_resume_lands_in_error_without_resurrecting_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, events, agent = _setup_session(tmp_path, "err_resume")
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {"id": "c1", "name": "ask_student", "arguments": {"question": "Câu hỏi trước lỗi"}}
        ]),
        (500, b'{"error":"internal server failure"}'),
        (500, b'{"error":"internal server failure"}'),
        (500, b'{"error":"internal server failure"}'),
    ]
    _patch_llm(monkeypatch, responses)

    async def run() -> str:
        await agent.enqueue_message("Hỏi bài", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt is not None
        res = await agent.respond_to_prompt(prompt["id"], action="answer", response="Câu trả lời")
        assert res["ok"] is True
        await agent._runner  # type: ignore[misc]
        return prompt["id"]

    prompt_id = asyncio.run(run())
    assert agent.status == "ERROR"
    assert agent.state_machine.current_state == AgentState.ERROR
    assert agent.last_error is not None
    assert db.get_active_pending_prompt(session_id) is None
    saved_prompt = db.get_pending_prompt(prompt_id)
    assert saved_prompt is not None
    assert saved_prompt["status"] == "answered"
    assert any(ev.get("type") == "chat_error" for ev in events)


def test_restart_recovers_only_unstarted_durable_continuation(tmp_path, monkeypatch):
    path, db, session_id, page_id, events, _ = _setup_session(tmp_path, "durable_reply")
    prompt = db.create_pending_prompt(
        session_id=session_id, page_id=page_id, request_id="original", run_id="run_original",
        question="Tính đạo hàm của x²?", hint="", focus_element_ids=[],
        context={"checkpoint": {"version": 1, "originalGoal": "Ôn đạo hàm", "hintLevel": 2}},
    )
    row = {"id": "msg_reply", "requestId": "reply", "content": "2x", "context": {
        "pageId": page_id, "resumedFromPromptId": prompt["id"], "originalGoal": "Ôn đạo hàm", "hintLevel": 2,
    }}
    assert db.resolve_pending_prompt(prompt["id"], "answered", "2x", session_id=session_id, continuation=row)
    assert db.resolve_pending_prompt(prompt["id"], "answered", "2x", session_id=session_id, continuation=row) is None
    captured = []
    _patch_llm(monkeypatch, [_text_sse("Đúng, đạo hàm là 2x.")], captured)

    async def broadcast(event):
        events.append(event)

    async def run():
        restored_db = WhiteboardDB(path)
        restored = openai_agent.OpenAICompatAgentSession(session_id, restored_db, broadcast)
        assert await restored.ensure_started()
        await restored._runner
        assert len(captured) == 1
        assert len([row for row in restored_db.list_chat_messages(session_id) if row["requestId"] == "reply"]) == 2
        restarted = openai_agent.OpenAICompatAgentSession(session_id, WhiteboardDB(path), broadcast)
        assert not restarted.queue

    asyncio.run(run())


def test_browser_board_submit_resumes_with_current_work_and_client(tmp_path, monkeypatch):
    _, db, session, page, _, agent = _setup_session(tmp_path, "http_board_submit")
    old = db.add_element(session, page, ElementCreate(type="text", content="Bài mẫu cũ"))
    work = db.add_element(session, page, ElementCreate(type="text", content="Kết quả mới 2x"))
    prompt = db.create_pending_prompt(
        session_id=session, page_id=page, request_id="original", run_id="run",
        question="Nộp bài đạo hàm", focus_element_ids=[old.id],
        context={"checkpoint": {"version": 1, "originalGoal": "Ôn đạo hàm"}},
    )
    captured = []
    _patch_llm(monkeypatch, [_text_sse("Đã xem vùng nộp bài.")], captured)
    hub = ConnectionHub()
    manager = AgentSessionManager(db, hub.broadcast)
    monkeypatch.setattr(manager, "get", lambda _: agent)
    app = FastAPI()
    app.include_router(build_classroom_router(AppContext(db=db, hub=hub, agent_mgr=manager)))

    async def finish():
        await agent._runner

    with TestClient(app) as client:
        endpoint = f"/api/classroom/prompts/{prompt['id']}/respond"
        assert client.post(endpoint, json={"sessionId": session, "action": "answer", "response": " "}).status_code == 422
        resumed = client.post(endpoint, json={
            "sessionId": session, "action": "board_submit", "pageId": page,
            "clientId": "browser-student", "selectedIds": [work.id],
            "selectionBox": {"x": 2, "y": 3, "width": 100, "height": 50},
        })
        assert resumed.status_code == 200, resumed.text
        client.portal.call(finish)

    continuation = next(row for row in db.list_chat_messages(session)
                        if row["requestId"] == resumed.json()["continuationRequestId"] and row["role"] == "user")
    assert continuation["context"]["selectedIds"] == [work.id]
    assert continuation["context"]["clientId"] == "browser-student"
    assert "Selected region" in captured[0]["messages"][-1]["content"]


def test_repeated_read_dedup_vs_legitimate_repeated_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _db_path, db, session_id, page_id, _events, agent = _setup_session(tmp_path, "dedup")
    el = db.add_element(
        session_id,
        page_id,
        ElementCreate(
            type="text",
            author="agent",
            x=10.0,
            y=10.0,
            width=120.0,
            height=40.0,
            content="Anchor",
            style=ElementStyle(),
        ),
    )

    captured: list[dict[str, Any]] = []
    responses: list[bytes | tuple[int, bytes]] = [
        _tool_call_sse([
            {"id": "r1", "name": "get_board_state", "arguments": {"limit": 10}},
            {"id": "r2", "name": "get_board_state", "arguments": {"limit": 10}},
            {"id": "w1", "name": "add_text", "arguments": {"text": "Bước lặp"}},
            {"id": "w2", "name": "add_text", "arguments": {"text": "Bước lặp"}},
            {"id": "u1", "name": "update_element", "arguments": {"elementId": el.id, "x": 120}},
            {"id": "u2", "name": "update_element", "arguments": {"elementId": el.id, "x": 240}},
            {"id": "u3", "name": "update_element", "arguments": {"elementId": el.id, "x": 120}},
        ]),
        _text_sse("Đã xong."),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> None:
        await agent.enqueue_message("Kiểm tra lặp", context={"pageId": page_id})
        await agent._runner  # type: ignore[misc]

    asyncio.run(run())

    tool_msgs = {
        m["tool_call_id"]: json.loads(m["content"])
        for m in captured[1]["messages"]
        if m.get("role") == "tool"
    }
    assert "previousToolCallId" not in tool_msgs["r1"]
    assert tool_msgs["r2"].get("previousToolCallId") == "r1"

    for tid in ("w1", "w2", "u1", "u2", "u3"):
        assert tool_msgs[tid].get("ok") is True
        assert "previousToolCallId" not in tool_msgs[tid]

    elements = db.get_elements(page_id)
    assert len(elements) == 3
    moved = db.get_element(el.id)
    assert moved is not None
    assert moved.x == 120.0
