"""Tests for AgentStateMachine and deterministic ask_student pause & resume."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from whiteboard import openai_agent
from whiteboard.agent import AgentState, AgentStateMachine, normalize_state
from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate, ElementStyle
from whiteboard.openai_agent import OpenAICompatAgentSession


def _make_sse_bytes(chunks: list[dict[str, Any]]) -> bytes:
    lines = [f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n" for chunk in chunks]
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode("utf-8")


def _tool_call_sse(tool_calls: list[dict[str, Any]], content: str = "") -> bytes:
    chunks: list[dict[str, Any]] = []
    if content:
        chunks.append({"choices": [{"delta": {"content": content}, "finish_reason": None}]})
    delta_tcs = []
    for idx, tc in enumerate(tool_calls):
        delta_tcs.append({
            "index": idx,
            "id": tc["id"],
            "function": {
                "name": tc["name"],
                "arguments": json.dumps(tc["arguments"], ensure_ascii=False),
            },
        })
    chunks.append({"choices": [{"delta": {"tool_calls": delta_tcs}, "finish_reason": None}]})
    chunks.append({"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
    return _make_sse_bytes(chunks)


def _text_sse(text: str) -> bytes:
    return _make_sse_bytes([
        {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ])


class _FakeAsyncClient:
    """Minimal httpx.AsyncClient drop-in that replays scripted SSE responses."""

    def __init__(self, responses: list[bytes], captured_payloads: list[dict[str, Any]] | None = None) -> None:
        self._responses = responses
        self._captured = captured_payloads

    async def __aenter__(self) -> _FakeAsyncClient:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None

    def stream(self, method: str, url: str, headers: dict[str, str] | None = None, json: dict[str, Any] | None = None):
        del method, url, headers
        if self._captured is not None and json is not None:
            self._captured.append(json)
        body = self._responses.pop(0) if self._responses else _text_sse("OK")
        return _FakeStreamResponse(body)


class _FakeStreamResponse:
    def __init__(self, body: bytes, status_code: int = 200) -> None:
        self._body = body
        self.status_code = status_code

    async def __aenter__(self) -> _FakeStreamResponse:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None

    async def aread(self) -> bytes:
        return self._body

    async def aiter_lines(self):
        for line in self._body.decode("utf-8").splitlines():
            yield line


def _patch_llm(monkeypatch: pytest.MonkeyPatch, responses: list[bytes], captured: list[dict[str, Any]] | None = None) -> None:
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


def _setup_session(tmp_path: Path, name: str = "s1") -> tuple[WhiteboardDB, str, str, list[dict[str, Any]], OpenAICompatAgentSession]:
    db = WhiteboardDB(tmp_path / f"{name}.db")
    sess = db.create_session(title=f"Test {name}")
    page_id = sess.activePageId or db.list_pages(sess.id)[0].id
    events: list[dict[str, Any]] = []

    async def broadcast(ev: dict[str, Any]) -> None:
        events.append(ev)

    agent = OpenAICompatAgentSession(sess.id, db, broadcast)
    return db, sess.id, page_id, events, agent


def test_state_machine_illegal_and_stale_transitions() -> None:
    sm = AgentStateMachine()
    assert sm.current_state == AgentState.IDLE
    assert normalize_state("PROCESSING") == AgentState.THINKING
    assert normalize_state("READY") == AgentState.IDLE

    assert sm.transition(AgentState.THINKING, run_id="run-1", request_id="req-1")
    assert sm.transition(AgentState.EXECUTING_TOOL, run_id="run-1", request_id="req-1")
    assert sm.transition(AgentState.WAITING_FOR_STUDENT, run_id="run-1", request_id="req-1")

    # WAITING_FOR_STUDENT cannot jump directly to IDLE or COMPLETED
    assert not sm.transition(AgentState.IDLE)
    assert not sm.transition(AgentState.COMPLETED)
    assert sm.current_state == AgentState.WAITING_FOR_STUDENT

    # Stale run/request cannot overwrite active WAITING_FOR_STUDENT
    assert not sm.transition(AgentState.EVALUATING_RESPONSE, run_id="run-stale", request_id="req-stale")
    assert not sm.transition(AgentState.CANCELLED, run_id="run-stale", request_id="req-1")
    assert sm.current_state == AgentState.WAITING_FOR_STUDENT

    # Matching run/request can leave via EVALUATING_RESPONSE
    assert sm.transition(AgentState.EVALUATING_RESPONSE, run_id="run-1", request_id="req-1")
    assert sm.transition(AgentState.COMPLETED, run_id="run-1", request_id="req-1")
    assert sm.active_run_id is None
    assert sm.active_request_id is None


def test_ask_student_stops_subsequent_tools_and_persists_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db, session_id, page_id, events, agent = _setup_session(tmp_path)
    responses = [
        _tool_call_sse(
            [
                {
                    "id": "call_ask",
                    "name": "ask_student",
                    "arguments": {"question": "Đạo hàm của x² là gì?", "hint": "Dùng quy tắc lũy thừa."},
                },
                {
                    "id": "call_formula",
                    "name": "add_formula",
                    "arguments": {"latex": "2x"},
                },
                {
                    "id": "call_text",
                    "name": "add_text",
                    "arguments": {"text": "Đáp án là 2x"},
                },
            ],
            content="Thử nghĩ một chút nhé!",
        )
    ]
    _patch_llm(monkeypatch, responses)

    async def run() -> None:
        await agent.enqueue_message("Giải giúp mình", context={"pageId": page_id})
        assert agent._runner is not None
        await agent._runner

    asyncio.run(run())

    assert agent.status == "WAITING_FOR_STUDENT"
    assert agent.state_machine.current_state == AgentState.WAITING_FOR_STUDENT
    assert db.get_elements(page_id) == []

    active = db.get_active_pending_prompt(session_id)
    assert active is not None
    assert active["status"] == "waiting"
    assert active["question"] == "Đạo hàm của x² là gì?"
    assert active["hint"] == "Dùng quy tắc lũy thừa."
    assert len(active["context"]["skipped_tools"]) == 2
    assert agent.snapshot()["activePrompt"]["id"] == active["id"]

    prompt_events = [e for e in events if e.get("type") == "student_prompt"]
    assert len(prompt_events) == 1
    assert prompt_events[0]["promptId"] == active["id"]
    assert prompt_events[0]["status"] == "waiting"

    done_events = [e for e in events if e.get("type") == "chat_done"]
    assert len(done_events) == 1
    assert done_events[0]["status"] == "WAITING_FOR_STUDENT"


def test_student_response_resumes_once_and_ignores_duplicate_and_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db, session_id, page_id, events, agent = _setup_session(tmp_path)
    captured: list[dict[str, Any]] = []
    responses = [
        _tool_call_sse([
            {
                "id": "call_ask_1",
                "name": "ask_student",
                "arguments": {"question": "Bước đầu ta làm gì?"},
            }
        ]),
        _text_sse("Chính xác! Ta lấy đạo hàm từng hạng tử."),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
        await agent.enqueue_message("Bắt đầu bài", context={"pageId": page_id})
        assert agent._runner is not None
        await agent._runner
        prompt = db.get_active_pending_prompt(session_id)
        assert prompt is not None

        first = await agent.respond_to_prompt(prompt["id"], action="answer", response="Đạo hàm từng số hạng")
        assert agent._runner is not None
        await agent._runner

        dup = await agent.respond_to_prompt(prompt["id"], action="answer", response="Trả lời lại lần 2")
        stale = await agent.respond_to_prompt("prm_nonexistent", action="answer", response="Cũ")
        return prompt, first, dup, stale

    prompt, first, dup, stale = asyncio.run(run())

    assert first["ok"] is True
    assert first["prompt"]["status"] == "answered"
    assert dup["ok"] is False and dup["ignored"] is True
    assert stale["ok"] is False and stale["ignored"] is True

    assert agent.status == "IDLE"
    assert db.get_active_pending_prompt(session_id) is None
    assert len(captured) == 2
    last_user_msg = captured[1]["messages"][-1]["content"]
    assert "Bước đầu ta làm gì?" in last_user_msg
    assert "Đạo hàm từng số hạng" in last_user_msg

    resolved_events = [e for e in events if e.get("type") == "student_prompt_resolved"]
    assert len(resolved_events) == 1
    assert resolved_events[0]["promptId"] == prompt["id"]
    assert resolved_events[0]["status"] == "answered"


def test_cancel_while_waiting_resolves_prompt_and_broadcasts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db, session_id, page_id, events, agent = _setup_session(tmp_path)
    _patch_llm(
        monkeypatch,
        [_tool_call_sse([{"id": "c1", "name": "ask_student", "arguments": {"question": "Bạn thử giải?"}}])],
    )

    async def run() -> dict[str, Any]:
        await agent.enqueue_message("Hỏi bài", context={"pageId": page_id})
        assert agent._runner is not None
        await agent._runner
        assert agent.status == "WAITING_FOR_STUDENT"
        return await agent.cancel_active()

    res = asyncio.run(run())
    assert res["ok"] is True
    assert db.get_active_pending_prompt(session_id) is None
    assert agent.status == "CANCELLED"
    resolved = [e for e in events if e.get("type") == "student_prompt_resolved"]
    assert len(resolved) == 1
    assert resolved[0]["status"] == "cancelled"


def test_two_sessions_waiting_simultaneously_are_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = WhiteboardDB(tmp_path / "multi.db")
    s1 = db.create_session(title="Session 1")
    s2 = db.create_session(title="Session 2")
    p1 = s1.activePageId or db.list_pages(s1.id)[0].id
    p2 = s2.activePageId or db.list_pages(s2.id)[0].id
    ev1: list[dict[str, Any]] = []
    ev2: list[dict[str, Any]] = []

    async def b1(ev: dict[str, Any]) -> None:
        ev1.append(ev)

    async def b2(ev: dict[str, Any]) -> None:
        ev2.append(ev)

    a1 = OpenAICompatAgentSession(s1.id, db, b1)
    a2 = OpenAICompatAgentSession(s2.id, db, b2)

    _patch_llm(
        monkeypatch,
        [
            _tool_call_sse([{"id": "q1", "name": "ask_student", "arguments": {"question": "Câu hỏi 1"}}]),
            _tool_call_sse([{"id": "q2", "name": "ask_student", "arguments": {"question": "Câu hỏi 2"}}]),
            _text_sse("Đã nhận câu trả lời phiên 1."),
        ],
    )

    async def run() -> None:
        await a1.enqueue_message("Hi 1", context={"pageId": p1})
        await a1._runner  # type: ignore[misc]
        await a2.enqueue_message("Hi 2", context={"pageId": p2})
        await a2._runner  # type: ignore[misc]

        pr1 = db.get_active_pending_prompt(s1.id)
        pr2 = db.get_active_pending_prompt(s2.id)
        assert pr1 is not None and pr2 is not None
        assert pr1["id"] != pr2["id"]

        # Cross-session response must be ignored
        cross = await a1.respond_to_prompt(pr2["id"], action="answer", response="Nhầm phiên")
        assert cross["ok"] is False and cross["ignored"] is True

        ok1 = await a1.respond_to_prompt(pr1["id"], action="answer", response="Đáp án 1")
        assert ok1["ok"] is True
        await a1._runner  # type: ignore[misc]

        assert a1.status == "IDLE"
        assert a2.status == "WAITING_FOR_STUDENT"
        assert db.get_active_pending_prompt(s1.id) is None
        assert db.get_active_pending_prompt(s2.id) is not None

    asyncio.run(run())


def test_update_element_aba_sequence_not_falsely_deduplicated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db, session_id, page_id, _events, agent = _setup_session(tmp_path)
    el = db.add_element(
        session_id,
        page_id,
        ElementCreate(
            type="text",
            author="agent",
            x=0.0,
            y=0.0,
            width=120.0,
            height=40.0,
            content="A",
            style=ElementStyle(),
        ),
    )

    captured: list[dict[str, Any]] = []
    responses = [
        _tool_call_sse([
            {"id": "u1", "name": "update_element", "arguments": {"elementId": el.id, "x": 100}},
            {"id": "u2", "name": "update_element", "arguments": {"elementId": el.id, "x": 500}},
            {"id": "u3", "name": "update_element", "arguments": {"elementId": el.id, "x": 100}},
        ]),
        _text_sse("Đã di chuyển A qua lại."),
    ]
    _patch_llm(monkeypatch, responses, captured)

    async def run() -> None:
        await agent.enqueue_message("Di chuyển A", context={"pageId": page_id})
        assert agent._runner is not None
        await agent._runner

    asyncio.run(run())

    updated = db.get_element(el.id)
    assert updated is not None
    assert updated.x == 100.0
    # Verify third tool result was NOT deduplicated ("Lệnh đã thành công, dùng kết quả trước đó.")
    tool_msgs = [m for m in captured[1]["messages"] if m.get("role") == "tool"]
    assert len(tool_msgs) == 3
    for m in tool_msgs:
        payload = json.loads(m["content"])
        assert payload.get("ok") is True
        assert "previousToolCallId" not in payload
