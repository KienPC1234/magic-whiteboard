"""Comprehensive pedagogical reliability regression tests (V4 Stage B & E)."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from whiteboard import db_schema
from whiteboard.agent.planning import TaskPlan, count_substantive_worked_examples
from whiteboard.db import WhiteboardDB
from whiteboard.learning import AssistanceStatus, MasteryService
from whiteboard.pedagogy import (
    HintLevel,
    TeachingContext,
    TeachingController,
    TeachingMode,
    detect_teaching_mode,
)
from whiteboard.pedagogy.intent import TeachingIntent
from whiteboard.server import create_app


def _make_client(tmp_path: Path, monkeypatch) -> tuple[TestClient, WhiteboardDB]:
    db_path = tmp_path / "v4_pedagogy.db"
    monkeypatch.setenv("WHITEBOARD_DB_PATH", str(db_path))
    monkeypatch.setenv("WHITEBOARD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("WHITEBOARD_MEMORY_DIR", str(tmp_path / "memory"))
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    db = WhiteboardDB(db_path)
    return client, db


def test_ten_repeated_wrapups_without_new_evidence_do_not_inflate_mastery(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "wrapup.db")
    sess = db.create_session("Đạo hàm cơ bản", subject="Toán học")
    service = MasteryService(db)

    for idx, (prompt, ans) in enumerate((("Tính đạo hàm của x^2", "2x"), ("Tính đạo hàm của x^3", "3x^2")), start=1):
        ex = db.create_exercise(
            session_id=sess.id,
            prompt_md=prompt,
            subject="Toán học",
            topic="Đạo hàm",
            expected_solution=ans,
        )
        service.record_exercise_attempt(
            exercise=ex,
            student_answer=ans,
            student_method="",
            verdict="correct",
            feedback="Đáp án đúng.",
            verified_by_python=True,
            client_submission_id=f"sub_{idx}",
        )

    levels: list[int] = []
    for _ in range(10):
        summary = service.wrapup_session(session_id=sess.id, topic="Đạo hàm", subject="Toán học")
        levels.append(summary["mastery"]["level"])

    assert levels == [3] * 10
    assert summary["idempotentReplay"] is True


def test_cross_topic_mastery_contamination_prevented(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "cross.db")
    sess = db.create_session("Buổi học Giải tích", subject="Toán học")
    service = MasteryService(db)

    # Two correct derivative exercises
    for ans in ("2x", "3x^2"):
        ex = db.create_exercise(
            session_id=sess.id,
            prompt_md=f"Tính đạo hàm để ra {ans}",
            subject="Toán học",
            topic="Đạo hàm",
            expected_solution=ans,
        )
        service.record_exercise_attempt(
            exercise=ex,
            student_answer=ans,
            student_method="",
            verdict="correct",
            feedback="Đúng",
            verified_by_python=True,
        )

    # Wrapup for an UNRELATED topic (Tích phân) 3 times
    integration_levels = [
        service.wrapup_session(session_id=sess.id, topic="Tích phân", subject="Toán học")["mastery"]["level"]
        for _ in range(3)
    ]
    assert integration_levels == [1, 1, 1]


def test_correct_after_solution_or_hints_does_not_grant_independent_mastery(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "assist.db")
    sess = db.create_session("Đạo hàm", subject="Toán học")
    service = MasteryService(db)

    # Exercise 1: student views full solution first
    ex1 = db.create_exercise(
        session_id=sess.id,
        prompt_md="Tính đạo hàm của x^4",
        subject="Toán học",
        topic="Đạo hàm lũy thừa",
        expected_solution="4x^3",
    )
    service.record_assistance_event(
        exercise_id=ex1["id"],
        session_id=sess.id,
        event_type="full_solution",
        hint_level=4,
    )
    res1 = service.record_exercise_attempt(
        exercise=ex1,
        student_answer="4x^3",
        student_method="",
        verdict="correct",
        feedback="Đúng",
        verified_by_python=True,
    )
    assert res1["attempt"]["assistanceStatus"] == AssistanceStatus.SOLUTION_ASSISTED.value

    # Exercise 2: student opens multiple hints
    ex2 = db.create_exercise(
        session_id=sess.id,
        prompt_md="Tính đạo hàm của x^5",
        subject="Toán học",
        topic="Đạo hàm lũy thừa",
        expected_solution="5x^4",
    )
    service.record_assistance_event(exercise_id=ex2["id"], session_id=sess.id, event_type="predefined_hint", hint_level=1)
    service.record_assistance_event(exercise_id=ex2["id"], session_id=sess.id, event_type="predefined_hint", hint_level=2)
    res2 = service.record_exercise_attempt(
        exercise=ex2,
        student_answer="5x^4",
        student_method="",
        verdict="correct",
        feedback="Đúng",
        verified_by_python=True,
    )
    assert res2["attempt"]["assistanceStatus"] == AssistanceStatus.HINTED.value
    assert res2["attempt"]["hintCount"] == 2

    skills = service.list_skill_mastery(subject="Toán học")
    assert skills
    assert all(sk["level"] <= 2 for sk in skills)
    assert all(sk["independentCorrectCount"] == 0 for sk in skills)


def test_multiple_genuine_attempts_preserved_and_duplicate_network_deduplicated(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "attempts.db")
    sess = db.create_session("Đại số", subject="Toán học")
    service = MasteryService(db)
    ex = db.create_exercise(
        session_id=sess.id,
        prompt_md="Giải phương trình 2x = 10",
        subject="Toán học",
        topic="Phương trình bậc nhất",
        expected_solution="5",
    )

    r1 = service.record_exercise_attempt(
        exercise=ex, student_answer="4", student_method="", verdict="incorrect", feedback="Sai", verified_by_python=True,
        client_submission_id="net_1",
    )
    # Duplicate network retry of r1
    r1_dup = service.record_exercise_attempt(
        exercise=ex, student_answer="4", student_method="", verdict="incorrect", feedback="Sai", verified_by_python=True,
        client_submission_id="net_1",
    )
    assert r1["deduplicated"] is False
    assert r1_dup["deduplicated"] is True

    r2 = service.record_exercise_attempt(
        exercise=ex, student_answer="5", student_method="x = 10/2 = 5", verdict="correct", feedback="Đúng", verified_by_python=True,
        client_submission_id="net_2",
    )
    assert r2["deduplicated"] is False

    history = service.list_attempts(ex["id"])
    assert len(history) == 2
    assert [a["attemptNumber"] for a in history] == [1, 2]
    assert [a["studentAnswer"] for a in history] == ["4", "5"]


def test_reasoning_aware_assessment_method_vs_answer(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "method.db")
    sess = db.create_session("Đại số", subject="Toán học")
    service = MasteryService(db)

    ex = db.create_exercise(
        session_id=sess.id,
        prompt_md="Khai triển và tính (2 + 3)^2",
        subject="Toán học",
        topic="Hằng đẳng thức",
        expected_solution="25",
    )
    # Incorrect final answer with structured method -> arithmetic_slip / plausible
    r_arith = service.record_exercise_attempt(
        exercise=ex,
        student_answer="24",
        student_method="Ta có (2+3)^2 = 4 + 12 + 9 = 24",
        verdict="incorrect",
        feedback="Chưa khớp.",
        verified_by_python=True,
    )
    assert r_arith["attempt"]["errorCategory"] == "arithmetic_slip"
    assert r_arith["attempt"]["methodAssessment"] == "plausible"

    # Correct final answer with invalid method -> flagged and downgraded to partially_correct
    r_invalid = service.record_exercise_attempt(
        exercise=ex,
        student_answer="25",
        student_method="Mình đoán đại là 25",
        verdict="correct",
        feedback="Đáp án khớp.",
        verified_by_python=True,
    )
    assert r_invalid["attempt"]["methodAssessment"] == "invalid_method"
    assert r_invalid["attempt"]["verdict"] == "partially_correct"


def test_unrelated_misconception_not_resolved_and_independent_remediation_works(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "misconception.db")
    sess = db.create_session("Đạo hàm", subject="Toán học")
    service = MasteryService(db)

    # Record a chain-rule misconception
    mis = service.record_misconception(
        subject="Toán học",
        topic="Đạo hàm",
        concept="Quy tắc đạo hàm hàm hợp (Chain Rule)",
        skill_id="derivative_chain_rule",
        observed_mistake="Quên nhân u' khi đạo hàm sin(2x)",
        session_id=sess.id,
    )
    assert mis["status"] == "observed"

    # Solving a POWER-RULE exercise must NOT resolve the CHAIN-RULE misconception
    ex_power = db.create_exercise(
        session_id=sess.id,
        prompt_md="Tính đạo hàm của x^3 (quy tắc lũy thừa)",
        subject="Toán học",
        topic="Đạo hàm",
        expected_solution="3x^2",
    )
    service.record_exercise_attempt(
        exercise=ex_power,
        student_answer="3x^2",
        student_method="",
        verdict="correct",
        feedback="Đúng",
        verified_by_python=True,
    )
    still_open = next(m for m in db.list_misconceptions(subject="Toán học") if m["id"] == mis["id"])
    assert still_open["status"] != "resolved"

    # Solving a CHAIN-RULE exercise AFTER viewing solution must NOT resolve it either
    ex_chain_assisted = db.create_exercise(
        session_id=sess.id,
        prompt_md="Tính đạo hàm hàm hợp của sin(2x)",
        subject="Toán học",
        topic="Đạo hàm",
        expected_solution="2cos(2x)",
    )
    service.record_assistance_event(
        exercise_id=ex_chain_assisted["id"], session_id=sess.id, event_type="full_solution", hint_level=4
    )
    service.record_exercise_attempt(
        exercise=ex_chain_assisted,
        student_answer="2cos(2x)",
        student_method="",
        verdict="correct",
        feedback="Đúng",
        verified_by_python=True,
    )
    still_open2 = next(m for m in db.list_misconceptions(subject="Toán học") if m["id"] == mis["id"])
    assert still_open2["status"] != "resolved"

    # Solving a NEW CHAIN-RULE exercise INDEPENDENTLY resolves it
    ex_chain_indep = db.create_exercise(
        session_id=sess.id,
        prompt_md="Tính đạo hàm hàm hợp của cos(2x)",
        subject="Toán học",
        topic="Đạo hàm",
        expected_solution="-2sin(2x)",
    )
    service.record_exercise_attempt(
        exercise=ex_chain_indep,
        student_answer="-2sin(2x)",
        student_method="Đặt u = 2x, u' = 2, kết quả -2sin(2x)",
        verdict="correct",
        feedback="Đúng",
        verified_by_python=True,
        exercise_variant="new_variant",
    )
    resolved = next(m for m in db.list_misconceptions(subject="Toán học") if m["id"] == mis["id"])
    assert resolved["status"] == "resolved"


def test_worked_example_verification_rejects_empty_and_duplicated_headings():
    assert count_substantive_worked_examples("Ví dụ 1. Ví dụ 2. Ví dụ 3. Mình sẽ giải thích sau.") == 0
    assert count_substantive_worked_examples("Ví dụ 1: dễ\nVí dụ 2: vừa\nVí dụ 3: khó") == 0

    dup_text = (
        "Ví dụ 1: Tính đạo hàm của f(x) = x^2. Áp dụng quy tắc lũy thừa ta có f'(x) = 2x.\n\n"
        "Ví dụ 2: Tính đạo hàm của f(x) = x^2. Áp dụng quy tắc lũy thừa ta có f'(x) = 2x."
    )
    assert count_substantive_worked_examples(dup_text) == 1

    valid_three = (
        "Ví dụ 1: Tính đạo hàm của f(x) = x^2. Áp dụng (x^n)' = n*x^(n-1), suy ra f'(x) = 2x.\n\n"
        "Ví dụ 2: Tính đạo hàm của g(x) = 4x^3 - x. Ta có g'(x) = 12x^2 - 1.\n\n"
        "Ví dụ 3: Tính đạo hàm của h(x) = sin(2x). Dùng quy tắc hàm hợp u = 2x, u' = 2, kết quả h'(x) = 2cos(2x)."
    )
    assert count_substantive_worked_examples(valid_three) == 3

    plan = TaskPlan.for_turn("Cho mình 3 ví dụ về đạo hàm.", {}, TeachingIntent.WORKED_EXAMPLE)
    plan.observe_assistant_text("Ví dụ 1. Ví dụ 2. Ví dụ 3. Mình sẽ giải thích sau.")
    assert not plan.steps[0].verified
    plan.observe_assistant_text(valid_three)
    assert plan.steps[0].verified


def test_transfer_delayed_retrieval_self_report_and_review_interval_preservation(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "transfer.db")
    sess = db.create_session("Đạo hàm", subject="Toán học")
    service = MasteryService(db)

    # Self-reported review does not promote mastery
    rev = db.upsert_review_item(
        subject="Toán học", topic="Đạo hàm", due_date="2027-01-01", interval_days=7, last_result="good"
    )
    completed_rev = service.complete_review(rev["id"], "good", verified_recall=False)
    assert completed_rev["intervalDays"] == 14
    assert completed_rev["verifiedRecall"] is False
    assert db.list_topic_mastery("Toán học") == []

    # Ordinary wrapup preserves established interval (> 1 day) instead of resetting to 1
    wrap = service.wrapup_session(session_id=sess.id, topic="Đạo hàm", subject="Toán học")
    assert wrap["nextReview"]["intervalDays"] == 14

    # Transfer + delayed independent retrieval reaches level 4 then level 5
    for idx, (variant, ctx) in enumerate(
        (("standard", "practice"), ("transfer", "practice"), ("transfer", "delayed_retrieval")), start=1
    ):
        ex = db.create_exercise(
            session_id=sess.id,
            prompt_md=f"Bài đạo hàm hàm hợp {idx}: sin({idx}x)",
            subject="Toán học",
            topic="Đạo hàm",
            expected_solution=f"{idx}cos({idx}x)",
        )
        service.record_exercise_attempt(
            exercise=ex,
            student_answer=f"{idx}cos({idx}x)",
            student_method="",
            verdict="correct",
            feedback="Đúng",
            verified_by_python=True,
            exercise_variant=variant,
            assessment_context=ctx,
            skill_ids=["derivative_chain_rule"],
        )

    sk = next(s for s in service.list_skill_mastery("Toán học") if s["skillId"] == "derivative_chain_rule")
    assert sk["level"] == 5
    assert sk["transferCount"] >= 1
    assert sk["retentionCount"] >= 1


def test_withheld_answers_survive_max_hint_level_and_concurrent_updates(tmp_path: Path):
    controller = TeachingController()
    ctx = TeachingContext(
        mode=TeachingMode.HINT,
        hint_level=int(HintLevel.DETAILED),
        withhold_final_answer=True,
    )
    assert controller.should_withhold_answer(ctx, "Gợi ý thêm một chút") is True
    assert controller.should_withhold_answer(ctx, "Giải chi tiết luôn đi") is False
    assert detect_teaching_mode("Dạy mình đạo hàm từ đầu nhé, mình chưa biết gì.") is TeachingMode.LIVE_LECTURE
    assert detect_teaching_mode("Mô phỏng con lắc đơn cho mình xem.") is TeachingMode.INTERACTIVE_DEMO
    assert detect_teaching_mode("Để mình tự làm.") is TeachingMode.INDEPENDENT_PRACTICE

    # Concurrent mastery & exposure updates stay transactionally consistent
    db = WhiteboardDB(tmp_path / "concurrent.db")
    sess = db.create_session("Vật lý", subject="Vật lý")
    service = MasteryService(db)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [
            pool.submit(service.record_exposure, subject="Vật lý", topic="Định luật Newton", session_id=sess.id)
            for _ in range(6)
        ]
        for f in futs:
            f.result(timeout=5)
    sk = service.list_skill_mastery("Vật lý")[0]
    assert sk["level"] == 1
    assert sk["exposureCount"] == 6


def test_schema_v2_to_v3_migration_preserves_data_and_creates_backup(tmp_path: Path):
    db_path = tmp_path / "v2.db"
    db = WhiteboardDB(db_path)
    sess = db.create_session("Phiên học v2", subject="Toán học")
    with db._connect() as conn:
        for tbl in ("exercise_attempts", "exercise_assistance_events", "learning_evidence_log", "skill_mastery", "teaching_timelines"):
            conn.execute(f"DROP TABLE IF EXISTS {tbl}")
        conn.execute("PRAGMA user_version = 2")
        conn.commit()

    upgraded = WhiteboardDB(db_path)
    assert upgraded.get_session(sess.id).title == "Phiên học v2"
    with upgraded._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db_schema.SCHEMA_VERSION
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"exercise_attempts", "exercise_assistance_events", "learning_evidence_log", "skill_mastery", "teaching_timelines"} <= tables

    backups = list(tmp_path.glob("v2.db.before-v3-*.backup"))
    assert len(backups) == 1
    with closing(sqlite3.connect(backups[0])) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2


def test_learning_rest_endpoints_assistance_and_attempts(tmp_path: Path, monkeypatch):
    client, _ = _make_client(tmp_path, monkeypatch)
    sess_res = client.post("/api/sessions", json={"title": "Đạo hàm", "subject": "Toán học"})
    sid = sess_res.json()["session"]["id"]

    ex_res = client.post(
        "/api/learning/exercises",
        json={
            "sessionId": sid,
            "promptMd": "Tính đạo hàm của x^2",
            "subject": "Toán học",
            "topic": "Đạo hàm",
            "expectedSolution": "2x",
            "hints": ["Dùng quy tắc (x^n)' = n*x^(n-1)"],
        },
    )
    ex_id = ex_res.json()["exercise"]["id"]

    ast_res = client.post(
        f"/api/learning/exercises/{ex_id}/assistance",
        json={"eventType": "predefined_hint", "hintLevel": 1, "detail": "Opened hint 1"},
    )
    assert ast_res.status_code == 200

    sub_res = client.post(
        f"/api/learning/exercises/{ex_id}/submit",
        json={"answer": "2x", "clientSubmissionId": "req_abc"},
    )
    assert sub_res.status_code == 200
    assert sub_res.json()["attempt"]["assistanceStatus"] == "hinted"

    att_res = client.get(f"/api/learning/exercises/{ex_id}/attempts")
    assert att_res.status_code == 200
    assert len(att_res.json()["attempts"]) == 1
    assert len(att_res.json()["assistanceEvents"]) == 1


def test_auditor_regression_bypasses_negation_and_single_exercise_resubmit(tmp_path: Path, monkeypatch):
    client, _ = _make_client(tmp_path, monkeypatch)

    # 1. Manual mastery endpoint rejects weak/passive/generic evidence for level >= 3
    for bad_ev in ("ok", "Học sinh nói đã hiểu", "AI đã giảng bài tập này xong"):
        res = client.post(
            "/api/learning/mastery",
            json={"subject": "Toán học", "topic": "Đạo hàm", "level": 5, "evidence": bad_ev},
        )
        assert res.status_code == 400

    # 2. Negated full-solution prompts must NOT be classified as WORKED_EXAMPLE
    ctrl = TeachingController()
    for prompt in (
        "Đừng cho mình lời giải chi tiết",
        "Không cần cho mình đáp án chi tiết",
        "Đừng đưa đáp án nhé",
    ):
        assert ctrl.is_explicit_full_solution_request(prompt) is False
        assert detect_teaching_mode(prompt) is not TeachingMode.WORKED_EXAMPLE

    # 3. Single exercise repeated resubmissions cannot inflate skill mastery to level 3 or 5
    db = WhiteboardDB(tmp_path / "single_ex.db")
    sess = db.create_session("Đạo hàm", subject="Toán học")
    service = MasteryService(db)
    ex = db.create_exercise(
        session_id=sess.id, prompt_md="Tính đạo hàm x^2", subject="Toán học", topic="Đạo hàm", expected_solution="2x"
    )
    service.record_exercise_attempt(
        exercise=ex, student_answer="x", student_method="", verdict="incorrect", feedback="Sai", verified_by_python=True
    )
    for variant, ctx_name in (("standard", "practice"), ("transfer", "practice"), ("transfer", "delayed_retrieval")):
        service.record_exercise_attempt(
            exercise=ex,
            student_answer="2x",
            student_method="",
            verdict="correct",
            feedback="Đúng",
            verified_by_python=True,
            exercise_variant=variant,
            assessment_context=ctx_name,
        )
    sk = service.list_skill_mastery("Toán học")[0]
    assert sk["independentCorrectCount"] == 1
    assert sk["level"] < 3

    # 4. Worked example parser rejects inline mentions, future announcements with '=', and filler prose
    assert count_substantive_worked_examples("Trong thực tế, ví dụ: xe chạy nhanh; ví dụ: nước chảy mạnh.") == 0
    assert count_substantive_worked_examples("Ví dụ 1: Chúng ta sẽ giải thích sau về hàm f(x) = x^2 ở phần kế tiếp.") == 0
    assert count_substantive_worked_examples(
        "Ví dụ 1: Đây là một đoạn văn bản mô tả rất dài về lịch sử toán học cổ đại mà hoàn toàn không có phép tính hay lời giải cụ thể nào cả."
    ) == 0

    # 5. Cross-topic misconception does not cap SRS interval of an unrelated topic
    service.record_misconception(
        subject="Toán học", topic="Đạo hàm", concept="Quy tắc hàm hợp", observed_mistake="Quên nhân u'"
    )
    rev_int = db.upsert_review_item(
        subject="Toán học", topic="Tích phân", due_date="2027-01-01", interval_days=7, last_result="good"
    )
    completed = service.complete_review(rev_int["id"], "good", verified_recall=False)
    assert completed["intervalDays"] == 14

