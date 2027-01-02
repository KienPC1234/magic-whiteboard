"""Unit tests for streaming boundaries, board-aware context builder, and student resume helpers."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from whiteboard import openai_agent
from whiteboard.agent.budget import ExecutionBudget
from whiteboard.agent.context_builder import (
    build_context_block,
    compute_board_revision,
    detect_board_revision_change,
    summarize_board_state,
)
from whiteboard.agent.provider import stream_turn
from whiteboard.agent.streaming import (
    DeltaFlusher,
    SSEStreamAccumulator,
    needs_turn_separator,
    parse_sse_data_line,
    turn_separator,
)
from whiteboard.agent.student_interaction import (
    build_student_resume_payload,
    format_resume_context_lines,
)
from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate
from whiteboard.pedagogy.intent import TeachingIntent


def test_turn_separator_handles_boundaries_without_doubling_newlines() -> None:
    assert needs_turn_separator("Bước 1.", "Bây giờ sang bước 2.") is True
    assert turn_separator("Bước 1.", "Bây giờ sang bước 2.") == "\n\n"
    assert turn_separator("Hãy thử:", "x² - 5x + 6 = 0") == "\n\n"
    assert turn_separator("Dòng 1\n", "Dòng 2") == "\n"
    assert turn_separator("Dòng 1", "\nDòng 2") == "\n"
    assert turn_separator("Dòng 1\n\n", "Dòng 2") == ""
    assert turn_separator("Dòng 1", "\n\nDòng 2") == ""
    assert turn_separator("Dòng 1\n", "\nDòng 2") == ""
    assert turn_separator("", "Bắt đầu") == ""
    assert turn_separator("   ", "Bắt đầu") == ""
    assert turn_separator("Đã có", "\n") == ""


def test_sse_accumulator_preserves_tokens_inside_turn() -> None:
    acc = SSEStreamAccumulator()
    tokens = ["Xin ", "chào ", "bạn, ", "ta có ", "$x^2", " - 5x", " + 6 = 0$", "```py\nx=1\n```"]
    for tok in tokens:
        c_tok, r_tok, first_r = acc.ingest_choice({"delta": {"content": tok}})
        assert c_tok == tok
        assert r_tok is None
        assert first_r is False
    assert acc.content_text == "Xin chào bạn, ta có $x^2 - 5x + 6 = 0$```py\nx=1\n```"

    done, payload = parse_sse_data_line("data: [DONE]")
    assert done is True and payload is None
    done_bad, bad = parse_sse_data_line("data: {not-json")
    assert done_bad is False and bad is None


def test_sse_accumulator_reassembles_fragmented_tool_calls() -> None:
    acc = SSEStreamAccumulator()
    acc.ingest_choice({"delta": {"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "add_", "arguments": '{"te'}}]}})
    acc.ingest_choice({"delta": {"tool_calls": [{"index": 0, "function": {"name": "text", "arguments": 'xt":"hi"}'}}]}, "finish_reason": "tool_calls"})
    tcs = acc.ordered_tool_calls()
    assert tcs == [{"id": "call_1", "name": "add_text", "arguments": '{"text":"hi"}'}]
    assert acc.finish_reason == "tool_calls"


def test_delta_flusher_coalesces_tokens() -> None:
    flusher = DeltaFlusher(interval_seconds=0.1)
    flusher.push("A")
    flusher.push("B")
    assert flusher.should_flush(0.05) is False
    assert flusher.should_flush(0.11) is True
    assert flusher.take(0.11) == "AB"
    flusher.push("C")
    assert flusher.drain() == "C"
    assert flusher.drain() == ""


def test_compact_chat_events_keep_periodic_reconnect_snapshots() -> None:
    flusher = DeltaFlusher()
    content = ""
    events = []
    for index in range(10):
        delta = f"Đoạn {index}. "
        content += delta
        events.append(flusher.event_fields(delta, content, compact=True))
    assert [event["sequence"] for event in events if "content" in event] == [1, 9]
    assert events[8]["content"] + events[9]["delta"] == content
    assert flusher.event_fields("", content, compact=False)["content"] == content


def _make_sse_response(chunks: list[dict[str, Any]]) -> httpx.Response:
    lines = [f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n" for chunk in chunks]
    lines.append("data: [DONE]\n\n")
    return httpx.Response(200, text="".join(lines))


@pytest.mark.parametrize("events_text", [
    'data: {"error":{"message":"mock_failure"}}\n\ndata: [DONE]\n\n',
    'data: {"choices":[],"usage":{"prompt_tokens":3}}\n\ndata: [DONE]\n\n',
    "data: [DONE]\n\n",
    "data: {not-json\n\ndata: [DONE]\n\n",
    'data: {"choices":[{"delta":{"content":"Dở dang"},"finish_reason":"content_filter"}]}\n\n',
    'data: {"choices":[{"delta":{},"finish_reason":"unsupported"}]}\n\n',
    'data: {"choices":[{"delta":{"content":"Dở dang"}}]}\n\n',
])
def test_invalid_provider_stream_is_saved_as_error(tmp_path, monkeypatch, events_text):
    db = WhiteboardDB(tmp_path / "provider.db")
    session = db.ensure_default_session()
    events = []
    calls = 0

    async def broadcast(event):
        events.append(event)

    def mock(_):
        nonlocal calls
        calls += 1
        return httpx.Response(200, text=events_text)

    client = httpx.AsyncClient(transport=httpx.MockTransport(mock))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock"})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Xin chào", context={"pageId": session.activePageId})
        await agent._runner

    asyncio.run(run())
    assert calls == 1
    assert db.list_chat_messages(session.id)[-1]["status"] == "error"
    assert any(event["type"] == "chat_error" for event in events)
    assert not any(event["type"] == "chat_done" for event in events)


@pytest.mark.parametrize("failure", [429, 500, "timeout"])
def test_provider_retries_without_replaying_text(failure):
    requests = 0
    tokens = []
    metrics = {"llmRequests": 0}
    budget = ExecutionBudget(1, retry_limit=1)

    def mock(request):
        nonlocal requests
        requests += 1
        if requests == 1:
            if failure == "timeout":
                raise httpx.ReadTimeout("fixture", request=request)
            return httpx.Response(failure)
        return _make_sse_response([
            {"choices": [{"delta": {"content": "Chào bạn."}}]},
            {"choices": [], "usage": {"prompt_tokens": 4, "completion_tokens": 3}},
        ])

    async def token(value):
        tokens.append(value)

    async def status(_):
        pass

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
            return await stream_turn(client, "http://localhost/v1/chat/completions", {}, {},
                                     tools_allowed=False, budget=budget, metrics=metrics,
                                     on_token=token, on_status=status)

    result = asyncio.run(run())
    assert result.content_text == "Chào bạn."
    assert tokens == ["Chào bạn."]
    assert metrics == {"llmRequests": 2, "inputTokens": 4, "outputTokens": 3}
    assert budget.retries == 1


def test_reconnect_snapshot_and_cancellation_during_terminal_delivery(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "snapshot.db")
    session = db.ensure_default_session()
    event_types = []
    snapshots = []

    async def broadcast(event):
        event_types.append(event["type"])
        if event["type"] == "chat_delta":
            snapshots.append(agent.chat_snapshot(db.list_chat_messages(session.id))[-1])
        elif event["type"] == "chat_done":
            raise asyncio.CancelledError

    response = _make_sse_response([{"choices": [{"delta": {"content": "Xin chào."}, "finish_reason": "stop"}]}])
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock"})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")
    agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)

    async def run():
        await agent.enqueue_message("Xin chào", context={"pageId": session.activePageId, "chatDeltaVersion": 1})
        with pytest.raises(asyncio.CancelledError):
            await agent._runner

    asyncio.run(run())
    assert snapshots[0]["content"] == "Xin chào."
    assert snapshots[0]["streamSequence"] == 1
    assert db.list_chat_messages(session.id)[-1]["status"] == "completed"
    assert "chat_cancelled" not in event_types


def test_invalid_provider_url_fails_the_turn_without_breaking_the_session(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "invalid-url.db")
    session = db.ensure_default_session()
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"baseUrl": "http://[::1", "apiKey": "mock"})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def broadcast(_):
        pass

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Xin chào")
        await agent._runner
        assert agent.snapshot()["status"] == "ERROR"

    asyncio.run(run())
    messages = db.list_chat_messages(session.id)
    assert [row["status"] for row in messages] == ["completed", "error"]
    assert "Địa chỉ API" in messages[-1]["error"]

def test_streaming_inserts_separator_between_tool_rounds_not_within_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = WhiteboardDB(tmp_path / "stream_sep.db")
    sess = db.ensure_default_session()
    page_id = sess.activePageId
    events: list[dict[str, Any]] = []
    round_num = 0

    async def broadcast(ev: dict[str, Any]) -> None:
        events.append(ev)

    def stream(_request: httpx.Request) -> httpx.Response:
        nonlocal round_num
        round_num += 1
        if round_num == 1:
            return _make_sse_response([
                {"choices": [{"delta": {"content": "Bước 1."}}]},
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "add_text", "arguments": '{"text":"x² - 5x + 6 = 0"}'}}]}}]},
                {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
            ])
        return _make_sse_response([
            {"choices": [{"delta": {"content": "Bây "}}]},
            {"choices": [{"delta": {"content": "giờ bạn "}}]},
            {"choices": [{"delta": {"content": "giải thử:"}}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        ])

    client = httpx.AsyncClient(transport=httpx.MockTransport(stream))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(
        openai_agent,
        "load_llm_config",
        lambda: {"apiKey": "mock", "maxSteps": 4, "adaptiveTools": False},
    )
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run() -> None:
        agent = openai_agent.OpenAICompatAgentSession(sess.id, db, broadcast)
        await agent.enqueue_message("Giải giúp mình", context={"pageId": page_id})
        assert agent._runner is not None
        await agent._runner

    asyncio.run(run())
    final_msg = db.list_chat_messages(sess.id)[-1]["content"]
    assert final_msg == "Bước 1.\n\nBây giờ bạn giải thử:"
    deltas = "".join(ev["delta"] for ev in events if ev.get("type") == "chat_delta")
    assert deltas == "Bước 1.\n\nBây giờ bạn giải thử:"


def test_board_aware_context_builder_and_revision_drift(tmp_path: Path) -> None:
    db = WhiteboardDB(tmp_path / "ctx.db")
    sess = db.ensure_default_session()
    page_id = sess.activePageId

    formula = db.add_element(
        sess.id,
        page_id,
        ElementCreate(type="formula", author="agent", x=40, y=50, width=220, height=60, content="x^2 - 5x + 6 = 0", mathSource="x^2 - 5x + 6 = 0"),
    )
    student_note = db.add_element(
        sess.id,
        page_id,
        ElementCreate(type="text", author="student", x=40, y=140, width=180, height=40, content="Δ = 25 - 24 = 1"),
    )
    for i in range(12):
        db.add_element(
            sess.id,
            page_id,
            ElementCreate(type="text", author="agent", x=300 + i * 10, y=40 + i * 30, content=f"Ghi chú {i}"),
        )

    els_before = db.get_elements(page_id)
    rev_before = compute_board_revision(els_before, page_id=page_id)
    assert detect_board_revision_change(rev_before, rev_before)["changed"] is False

    summary = summarize_board_state(
        db,
        sess.id,
        {"pageId": page_id, "selectedIds": [student_note.id], "viewport": {"x": 10, "y": 20, "zoom": 1.25}},
        max_visible=5,
    )
    assert summary["boardRevision"] == rev_before
    assert summary["elementCount"] == 14
    assert summary["truncated"] is True
    assert len(summary["visibleElements"]) == 5
    assert summary["viewport"] == {"x": 10.0, "y": 20.0, "zoom": 1.25}
    assert any(f["id"] == formula.id for f in summary["formulas"])
    assert any(o["id"] == student_note.id for o in summary["studentObjects"])
    assert summary["suggestedFreeSpot"] is not None

    block = build_context_block(
        db,
        sess.id,
        "Mình tính delta đúng chưa?",
        {"pageId": page_id, "selectedIds": [student_note.id]},
    )
    assert f"boardRevision: {rev_before}" in block
    assert "x^2 - 5x + 6 = 0" in block
    assert "Δ = 25 - 24 = 1" in block
    assert "Suggested free space" in block
    assert "[QUESTION]\nMình tính delta đúng chưa?" in block

    # Mutate board and verify revision drift detection
    db.add_element(sess.id, page_id, ElementCreate(type="stroke", author="student", x=80, y=200, points=[[80, 200], [100, 210]]))
    rev_after = compute_board_revision(db.get_elements(page_id), page_id=page_id)
    drift = detect_board_revision_change(rev_before, rev_after)
    assert drift["changed"] is True
    assert drift["initialRevision"] == rev_before
    assert drift["currentRevision"] == rev_after


def test_student_resume_payload_keeps_visible_prompt_clean() -> None:
    resolved = {
        "id": "prm_123",
        "pageId": "page_abc",
        "question": "Nghiệm thứ nhất là bao nhiêu?",
    }
    visible, cont_ctx = build_student_resume_payload(resolved, "answer", "x = 2")
    assert visible == "x = 2"
    assert cont_ctx["resumedFromPromptId"] == "prm_123"
    assert cont_ctx["originalQuestion"] == "Nghiệm thứ nhất là bao nhiêu?"
    assert cont_ctx["promptAction"] == "answer"

    lines = format_resume_context_lines(cont_ctx)
    joined = "\n".join(lines)
    assert "[RESUME AFTER PAUSE]" in joined
    assert "Nghiệm thứ nhất là bao nhiêu?" in joined

    skip_visible, skip_ctx = build_student_resume_payload(resolved, "skip", "")
    assert skip_visible == "Mình xin bỏ qua câu hỏi này."
    assert skip_ctx["promptAction"] == "skip"
    assert "The learner skipped the question" in "\n".join(format_resume_context_lines(skip_ctx))

    _, board = build_student_resume_payload(
        {**resolved, "focusElementIds": ["original"]}, "board_submit", "",
        {"pageId": "another_page", "selectedIds": ["unrelated"], "clientId": "responding-browser"},
    )
    assert board["pageId"] == "page_abc"
    assert board["selectedIds"] == ["original"]
    assert board["clientId"] == "responding-browser"


def test_context_uses_relevant_learning_evidence_for_practice_only(tmp_path):
    db = WhiteboardDB(tmp_path / "learner.sqlite")
    session = db.create_session("Đại số", subject="Toán học")
    db.save_learner_profile(preferred_style="Ưu tiên sơ đồ ngắn")
    db.upsert_topic_mastery(subject="Toán học", topic="Phân số", level=2, evidence="Cộng tử khi mẫu khác nhau")
    db.upsert_topic_mastery(subject="Vật lý", topic="Gia tốc", level=3, evidence="Giải bài chuyển động")
    context = {"pageId": session.activePageId, "subject": "Toán học"}
    practice = build_context_block(db, session.id, "Cho mình bài tập phân số.", context, intent=TeachingIntent.PRACTICE)
    assert "Ưu tiên sơ đồ ngắn" in practice and "Cộng tử khi mẫu khác nhau" in practice
    assert "Giải bài chuyển động" not in practice
    quick = build_context_block(db, session.id, "Phân số là gì?", context, intent=TeachingIntent.QUICK_EXPLANATION)
    assert "Cộng tử khi mẫu khác nhau" not in quick
