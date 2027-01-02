"""End-to-end mocked-provider scenario tests covering Stage A & Stage B requirements."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import httpx

from whiteboard import db_schema, openai_agent
from whiteboard.agent.planning import TaskPlan
from whiteboard.agent.verification import check_spatial_health
from whiteboard.db import WhiteboardDB
from whiteboard.models import BoardElement, ElementCreate
from whiteboard.pedagogy.intent import TeachingIntent, infer_teaching_intent


def _sse_response(choice: dict, *, status_code: int = 200) -> httpx.Response:
    return httpx.Response(status_code, text=f"data: {json.dumps({'choices': [choice]})}\n\ndata: [DONE]\n\n")


def _tool_turn(calls: list[tuple[str, str, dict]]) -> dict:
    return {
        "delta": {
            "tool_calls": [
                {
                    "index": idx,
                    "id": cid,
                    "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
                }
                for idx, (cid, name, args) in enumerate(calls)
            ]
        },
        "finish_reason": "tool_calls",
    }


def _text_turn(text: str) -> dict:
    return {"delta": {"content": text}, "finish_reason": "stop"}


# ---------------------------------------------------------------------------
# Scenario 2 & 15: 5 exercises -> partial progress -> resume to completion
# ---------------------------------------------------------------------------


def test_five_exercises_partial_and_resume_end_to_end(tmp_path: Path, monkeypatch):
    db = WhiteboardDB(tmp_path / "ex5.db")
    session = db.ensure_default_session()
    page = session.activePageId
    events: list[dict] = []

    turns = iter([
        _tool_turn([
            ("c1", "create_exercise", {"promptMd": "Bài 1: Tính đạo hàm của x^2"}),
            ("c2", "create_exercise", {"promptMd": "Bài 2: Tính đạo hàm của x^3"}),
        ]),
        _text_turn("Mình đã tạo 2 bài đầu."),
        # Recovery round creates 0 more -> stops (no progress) -> saves PARTIAL
        _text_turn("Đã lưu 2 bài đầu, gửi Tiếp tục để tạo thêm."),
        # Next turn: "Tiếp tục" creates remaining 3 exercises
        _tool_turn([
            ("c3", "create_exercise", {"promptMd": "Bài 3: Tính đạo hàm của sin(x)"}),
            ("c4", "create_exercise", {"promptMd": "Bài 4: Tính đạo hàm của cos(x)"}),
            ("c5", "create_exercise", {"promptMd": "Bài 5: Tính đạo hàm của e^x"}),
        ]),
        _text_turn("Đã hoàn thành đủ 5 bài tập."),
    ])

    def stream(_):
        return _sse_response(next(turns))

    async def broadcast(ev):
        events.append(ev)

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        openai_agent.httpx, "AsyncClient", lambda **_: real_async_client(transport=httpx.MockTransport(stream))
    )
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "maxSteps": 6})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Cho mình 5 bài tập về đạo hàm.", context={"pageId": page})
        await agent._runner
        first_msg = db.list_chat_messages(session.id)[-1]
        assert first_msg["status"] == "partial"
        assert "2/5" in first_msg["content"]
        assert len(db.list_exercises(session.id)) == 2

        await agent.enqueue_message("Tiếp tục", context={"pageId": page})
        await agent._runner
        second_msg = db.list_chat_messages(session.id)[-1]
        assert second_msg["status"] == "completed"
        assert len(db.list_exercises(session.id)) == 5

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Scenario 10: Student checkpoint pause -> restart -> resume
# ---------------------------------------------------------------------------


def test_student_checkpoint_survives_restart_and_resumes(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "checkpoint.db"
    db = WhiteboardDB(db_path)
    session = db.ensure_default_session()
    page = session.activePageId

    turns = iter([
        _tool_turn([("p1", "ask_student", {"question": "Đạo hàm của x^2 là gì?", "hint": "Dùng quy tắc lũy thừa."})]),
        _text_turn("Chính xác! Đạo hàm của x^2 là 2x."),
    ])

    def stream(_):
        return _sse_response(next(turns))

    async def broadcast(_):
        pass

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        openai_agent.httpx, "AsyncClient", lambda **_: real_async_client(transport=httpx.MockTransport(stream))
    )
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "adaptiveTools": False})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent1 = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent1.enqueue_message("Dạy mình đạo hàm từng bước.", context={"pageId": page})
        await agent1._runner
        assert agent1.status == "WAITING_FOR_STUDENT"
        prompt = db.get_active_pending_prompt(session.id)
        assert prompt is not None

        # Simulate restart with a fresh DB + agent instance
        db2 = WhiteboardDB(db_path)
        agent2 = openai_agent.OpenAICompatAgentSession(session.id, db2, broadcast)
        assert agent2.status == "WAITING_FOR_STUDENT"
        res = await agent2.respond_to_prompt(prompt["id"], action="answer", response="2x")
        assert res["ok"]
        if agent2._runner:
            await agent2._runner
        assert db2.list_chat_messages(session.id)[-1]["status"] == "completed"
        assert "2x" in db2.list_chat_messages(session.id)[-1]["content"]

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Scenario 12: Provider error handling (429 retry, invalid SSE, empty)
# ---------------------------------------------------------------------------


def test_provider_429_retries_then_succeeds_and_invalid_sse_fails_cleanly(tmp_path: Path, monkeypatch):
    db = WhiteboardDB(tmp_path / "provider.db")
    session = db.ensure_default_session()
    page = session.activePageId
    calls = {"n": 0}

    def stream(_):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, text="rate limited")
        if calls["n"] == 2:
            return _sse_response(_text_turn("Đã phản hồi sau khi thử lại."))
        return httpx.Response(200, text="data: {broken json\n\n")

    async def broadcast(_):
        pass

    async def no_sleep(_):
        pass

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        openai_agent.httpx, "AsyncClient", lambda **_: real_async_client(transport=httpx.MockTransport(stream))
    )
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock"})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")
    monkeypatch.setattr("whiteboard.agent.provider.asyncio.sleep", no_sleep)

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Đạo hàm là gì?", context={"pageId": page})
        await agent._runner
        msg1 = db.list_chat_messages(session.id)[-1]
        assert msg1["status"] == "completed"
        assert agent.last_run_metrics["providerRetries"] == 1

        await agent.enqueue_message("Tích phân là gì?", context={"pageId": page})
        await agent._runner
        msg2 = db.list_chat_messages(session.id)[-1]
        assert msg2["status"] == "error"

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Scenario 8 (extended): Scanned PDF middle page & 2 PDFs with overlapping pages
# ---------------------------------------------------------------------------


def test_pdf_scanned_middle_page_and_multi_document_isolation():
    plan = TaskPlan.for_turn(
        "Đọc trang 1 đến 3",
        {"documentId": "doc_a", "documentScope": {"pageStart": 1, "pageEnd": 3}},
        TeachingIntent.NEW_TOPIC,
    )
    # Results from a different document must be ignored
    plan.observe("search_documents", "{}", {
        "ok": True,
        "documentId": "doc_b",
        "pages": [
            {"pageNumber": 1, "textAvailable": True, "queryFound": None, "offset": 0, "endOffset": 100, "totalLength": 100, "complete": True},
        ],
    })
    assert plan.remaining

    # Real doc_a: page 1 full, page 2 scanned (textAvailable=False), page 3 full
    plan.observe("search_documents", "{}", {
        "ok": True,
        "documentId": "doc_a",
        "pages": [
            {"pageNumber": 1, "textAvailable": True, "queryFound": None, "offset": 0, "endOffset": 100, "totalLength": 100, "complete": True},
            {"pageNumber": 2, "textAvailable": False, "queryFound": None, "offset": 0, "endOffset": 0, "totalLength": 0, "complete": False},
            {"pageNumber": 3, "textAvailable": True, "queryFound": None, "offset": 0, "endOffset": 100, "totalLength": 100, "complete": True},
        ],
    })
    assert not plan.remaining
    assert 2 in plan.steps[0].page_unreadable


# ---------------------------------------------------------------------------
# Scenario 16: Multiple sessions isolation
# ---------------------------------------------------------------------------


def test_multiple_sessions_do_not_leak_context_or_elements(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "multi.db")
    s1 = db.create_session("Đại số")
    s2 = db.create_session("Vật lý")
    el1 = db.add_element(s1.id, s1.activePageId, ElementCreate(type="formula", mathSource="y=x^2"))
    db.add_element(s2.id, s2.activePageId, ElementCreate(type="formula", mathSource="F=ma"))

    async def broadcast(_):
        pass

    a1 = openai_agent.OpenAICompatAgentSession(s1.id, db, broadcast)
    a2 = openai_agent.OpenAICompatAgentSession(s2.id, db, broadcast)
    ctx1 = a1._build_context_block("Xem công thức", {"pageId": s1.activePageId, "selectedIds": [el1.id]})
    ctx2 = a2._build_context_block("Xem công thức", {"pageId": s2.activePageId, "selectedIds": [el1.id]})
    assert "y=x^2" in ctx1 and "F=ma" not in ctx1
    assert "y=x^2" not in ctx2


# ---------------------------------------------------------------------------
# Scenario 19: Live simulation state vs prediction & capabilities
# ---------------------------------------------------------------------------


def test_get_simulation_state_distinguishes_persisted_and_live_measurements(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "simstate.db")
    session = db.ensure_default_session()
    page = session.activePageId

    async def broadcast(_):
        pass

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        created = await agent._execute_tool("add_simulation", {"simKey": "matter-scene"}, {"pageId": page})
        assert created["ok"]
        state = await agent._execute_tool("get_simulation_state", {"elementId": created["elementId"]}, {"pageId": page})
        assert state["ok"]
        assert state["liveMeasurementsSupported"] is False
        assert "add_object" in state["capabilities"]
        assert state["persistedParams"] == state["params"]

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Phase 14: DB v1->v2 migration, misconception tracking & mastery integrity
# ---------------------------------------------------------------------------


def test_db_v1_to_v2_migration_creates_backup_and_preserves_data(tmp_path: Path):
    path = tmp_path / "v1.db"
    db = WhiteboardDB(path)
    session = db.create_session("Bài cũ")
    with db._connect() as conn:
        conn.execute("DROP TABLE learner_misconceptions")
        conn.execute("PRAGMA user_version = 1")
        conn.commit()

    upgraded = WhiteboardDB(path)
    assert upgraded.get_session(session.id).title == "Bài cũ"
    with upgraded._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db_schema.SCHEMA_VERSION
    backups = list(tmp_path.glob("v1.db.before-v2-*.backup"))
    assert len(backups) == 1
    with closing(sqlite3.connect(backups[0])) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_misconception_lifecycle_and_mastery_evidence_integrity(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "learner.db")
    session = db.ensure_default_session()

    # Single mistake -> 'observed', not yet 'needs_review'
    m1 = db.record_misconception(
        subject="Toán học",
        topic="Đạo hàm",
        concept="Quy tắc đạo hàm của tích",
        observed_mistake="Nhầm (uv)' = u'v'",
        evidence="Bài tập 1",
        session_id=session.id,
    )
    assert m1["status"] == "observed" and m1["evidenceCount"] == 1

    # Repeated mistake -> promoted to 'needs_review'
    m2 = db.record_misconception(
        subject="Toán học",
        topic="Đạo hàm",
        concept="Quy tắc đạo hàm của tích",
        observed_mistake="Nhầm (uv)' = u'v'",
        evidence="Bài tập 2",
        session_id=session.id,
    )
    assert m2["status"] == "needs_review" and m2["evidenceCount"] == 2

    # Later correct performance resolves the misconception
    m3 = db.resolve_misconception(m2["id"], evidence="Tự áp dụng đúng (uv)' = u'v + uv' ở bài 3")
    assert m3["status"] == "resolved"

    # Mastery evidence integrity rejects weak AI-only claims for level >= 3
    async def broadcast(_):
        pass

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        rejected = await agent._execute_tool(
            "record_mastery",
            {"topic": "Đạo hàm", "level": 4, "evidence": "AI đã giải thích xong khái niệm."},
            {"pageId": session.activePageId},
        )
        assert rejected["ok"] is False

        accepted = await agent._execute_tool(
            "record_mastery",
            {"topic": "Đạo hàm", "level": 4, "evidence": "Người học tự làm đúng 3/3 bài tập đạo hàm."},
            {"pageId": session.activePageId},
        )
        assert accepted["ok"] is True

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Phase 11: Spatial self-check & Scenario 20 negative instruction
# ---------------------------------------------------------------------------


def test_spatial_health_detects_severe_overlap():
    e1 = BoardElement(id="e1", pageId="p1", sessionId="s1", type="formula", x=100, y=100, width=200, height=100)
    e2 = BoardElement(id="e2", pageId="p1", sessionId="s1", type="text", x=120, y=110, width=200, height=100)
    e3 = BoardElement(id="e3", pageId="p1", sessionId="s1", type="text", x=600, y=100, width=200, height=100)
    issues = check_spatial_health([e1, e2, e3])
    assert len(issues) == 1
    assert issues[0].kind == "severe_overlap"
    assert set(issues[0].element_ids) == {"e1", "e2"}


def test_negative_instruction_preserves_existing_visual():
    prompt = "Giữ nguyên hình, chỉ thay đổi số liệu."
    intent = infer_teaching_intent(prompt, {"activeSimStates": {"sim1": {"simKey": "matter-scene"}}})
    assert intent == TeachingIntent.EDIT_BOARD
    plan = TaskPlan.for_turn(prompt, {"activeSimStates": {"sim1": {"simKey": "matter-scene"}}}, intent)
    assert plan.constraints.get("preserveExisting") is True


# ---------------------------------------------------------------------------
# Audit regression tests for newly discovered production defects
# ---------------------------------------------------------------------------


def test_add_plot_curve_labels_with_y_prefix_satisfy_expected_expressions():
    plan = TaskPlan.for_turn("Vẽ đồ thị y=x² và y=x³ trên cùng hệ trục.", {}, TeachingIntent.VISUALIZE)
    plan.observe("add_plot", "{}", {
        "ok": True,
        "elementId": "pl1",
        "persisted": True,
        "rendered": True,
        "renderStatus": "rendered",
        "revision": 1,
        "curves": ["y = x²", "y = x³"],
    })
    assert not plan.steps[0].missing_expressions
    assert not plan.remaining


def test_mid_task_quantity_reduction_loads_partial_checkpoint_end_to_end(tmp_path: Path, monkeypatch):
    db = WhiteboardDB(tmp_path / "adapt.db")
    session = db.ensure_default_session()
    page = session.activePageId

    turns = iter([
        _tool_turn([
            ("c1", "create_exercise", {"promptMd": "Bài 1: Đạo hàm của x^2"}),
            ("c2", "create_exercise", {"promptMd": "Bài 2: Đạo hàm của x^3"}),
        ]),
        _text_turn("Đã tạo 2 bài đầu."),
        _text_turn("Gửi Tiếp tục nếu muốn thêm."),
        # User says "Thôi chỉ cần 2 bài." -> no new exercises needed
        _text_turn("Đã giữ 2 bài tập như bạn yêu cầu."),
    ])

    def stream(_):
        return _sse_response(next(turns))

    async def broadcast(_):
        pass

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        openai_agent.httpx, "AsyncClient", lambda **_: real_async_client(transport=httpx.MockTransport(stream))
    )
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "maxSteps": 6})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Cho mình 5 bài tập về đạo hàm.", context={"pageId": page})
        await agent._runner
        assert db.list_chat_messages(session.id)[-1]["status"] == "partial"
        assert len(db.list_exercises(session.id)) == 2

        await agent.enqueue_message("Thôi chỉ cần 2 bài.", context={"pageId": page})
        await agent._runner
        assert db.list_chat_messages(session.id)[-1]["status"] == "completed"
        assert len(db.list_exercises(session.id)) == 2

    asyncio.run(run())


def test_numbered_worked_example_intent_routes_properly():
    i1 = infer_teaching_intent("Cho mình 1 ví dụ về đạo hàm.", {})
    assert i1 == TeachingIntent.WORKED_EXAMPLE
    p1 = TaskPlan.for_turn("Cho mình 1 ví dụ về đạo hàm.", {}, i1)
    assert any(s.kind == "worked_example" and s.expected_count == 1 for s in p1.steps)

    i3 = infer_teaching_intent("Cho mình 3 ví dụ về tích phân.", {})
    assert i3 == TeachingIntent.WORKED_EXAMPLE
    p3 = TaskPlan.for_turn("Cho mình 3 ví dụ về tích phân.", {}, i3)
    assert any(s.kind == "worked_example" and s.expected_count == 3 for s in p3.steps)


def test_submit_exercise_endpoint_records_and_resolves_misconceptions(tmp_path: Path):
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from whiteboard.realtime import ConnectionHub
    from whiteboard.routers.learning import build_learning_router

    db = WhiteboardDB(tmp_path / "router-mis.db")
    session = db.ensure_default_session()
    ex = db.create_exercise(
        session_id=session.id,
        prompt_md="Tính đạo hàm của x^2",
        subject="Toán học",
        topic="Đạo hàm",
        expected_solution="2*x",
    )
    app = FastAPI()
    ctx = SimpleNamespace(db=db, hub=ConnectionHub())
    app.include_router(build_learning_router(ctx))  # type: ignore[arg-type]
    client = TestClient(app)

    r1 = client.post(f"/api/learning/exercises/{ex['id']}/submit", json={"answer": "x"})
    assert r1.status_code == 200 and r1.json()["exercise"]["verdict"] == "incorrect"
    mis = db.list_misconceptions(subject="Toán học")
    assert len(mis) == 1 and mis[0]["status"] == "observed"

    r2 = client.post(f"/api/learning/exercises/{ex['id']}/submit", json={"answer": "x^2"})
    assert r2.status_code == 200 and r2.json()["exercise"]["verdict"] == "incorrect"
    mis = db.list_misconceptions(subject="Toán học")
    assert mis[0]["status"] == "needs_review" and mis[0]["evidenceCount"] == 2

    r3 = client.post(f"/api/learning/exercises/{ex['id']}/submit", json={"answer": "2*x"})
    assert r3.status_code == 200 and r3.json()["exercise"]["verdict"] == "correct"
    mis = db.list_misconceptions(subject="Toán học")
    assert mis[0]["status"] == "improving"

    # Independent correct remediation on a new problem of the same skill resolves the misconception
    ex_new = db.create_exercise(
        session_id=session.id,
        prompt_md="Tính đạo hàm của x^3",
        subject="Toán học",
        topic="Đạo hàm",
        expected_solution="3*x^2",
    )
    r4 = client.post(f"/api/learning/exercises/{ex_new['id']}/submit", json={"answer": "3*x^2"})
    assert r4.status_code == 200 and r4.json()["exercise"]["verdict"] == "correct"
    mis = db.list_misconceptions(subject="Toán học")
    assert mis[0]["status"] == "resolved"

