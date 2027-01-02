"""Regression tests for Stage A (V2.1 reliability) and Stage B (V3 intelligence)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from whiteboard.agent.budget import ExecutionBudget
from whiteboard.agent.finalization import (
    build_final_assistant_text,
    determine_terminal_status,
    format_progress_label,
)
from whiteboard.agent.planning import (
    TaskPlan,
    TaskStep,
    intervals_cover_length,
    merge_intervals,
)
from whiteboard.agent.reference_resolver import resolve_references
from whiteboard.agent.verification import verify_plan_completion
from whiteboard.db import WhiteboardDB
from whiteboard.models import BoardElement, ElementStyle
from whiteboard.openai_agent import OpenAICompatAgentSession
from whiteboard.pedagogy.intent import TeachingIntent
from whiteboard.simulation_params import merge_simulation_params

# ---------------------------------------------------------------------------
# Phase 1: False task completion regression tests
# ---------------------------------------------------------------------------


def test_two_graphs_one_rendered_one_failed_is_partial():
    plan = TaskPlan.for_turn("Vẽ đồ thị y=x² và vẽ đồ thị y=x³.", {}, TeachingIntent.VISUALIZE)
    assert plan.steps[0].expected_count == 2
    plan.observe("add_simulation", "{}", {
        "ok": True, "elementId": "a", "persisted": True, "rendered": True, "renderStatus": "rendered", "revision": 1,
    })
    plan.observe("add_simulation", "{}", {
        "ok": True, "elementId": "b", "persisted": True, "rendered": False, "renderStatus": "failed", "revision": 1,
    })
    assert plan.remaining
    assert "b" in plan.visual_failures
    assert plan.overall_status() == "PARTIAL"
    assert not plan.steps[0].verified


def test_three_graphs_two_rendered_one_timeout_is_partial():
    plan = TaskPlan.for_turn("Vẽ 3 đồ thị hàm số.", {}, TeachingIntent.VISUALIZE)
    assert plan.steps[0].expected_count == 3
    for eid in ("g1", "g2"):
        plan.observe("add_simulation", "{}", {
            "ok": True, "elementId": eid, "persisted": True, "rendered": True, "renderStatus": "rendered", "revision": 1,
        })
    plan.observe("add_simulation", "{}", {
        "ok": True, "elementId": "g3", "persisted": True, "rendered": False, "renderStatus": "timeout", "revision": 1,
    })
    assert plan.remaining
    assert plan.overall_status() == "PARTIAL"


def test_failed_graph_repaired_becomes_completed():
    plan = TaskPlan.for_turn("Vẽ đồ thị y=x² và vẽ đồ thị y=x³.", {}, TeachingIntent.VISUALIZE)
    plan.observe("add_simulation", "{}", {
        "ok": True, "elementId": "a", "persisted": True, "rendered": True, "renderStatus": "rendered", "revision": 1,
    })
    plan.observe("add_simulation", "{}", {
        "ok": True, "elementId": "b", "persisted": True, "rendered": False, "renderStatus": "failed", "revision": 1,
    })
    assert plan.remaining
    # Repair element b
    plan.observe("set_simulation_params", "{}", {
        "ok": True, "elementId": "b", "persisted": True, "rendered": True, "renderStatus": "rendered", "revision": 2,
    })
    assert not plan.remaining
    assert not plan.visual_failures
    assert plan.overall_status() == "COMPLETED"


def test_same_axes_multiple_curves_uses_single_graph_deliverable():
    plan = TaskPlan.for_turn("Vẽ y=x^2 và y=x^3 trên cùng hệ trục.", {}, TeachingIntent.VISUALIZE)
    assert plan.steps[0].expected_count == 1
    assert len(plan.steps[0].expected_expressions) == 2

    # Missing one curve keeps requirement incomplete when curve metadata is present
    plan.observe("add_simulation", "{}", {
        "ok": True, "elementId": "g1", "persisted": True, "rendered": True, "renderStatus": "rendered",
        "revision": 1, "params": {"data": [{"fn": "x^2"}]},
    })
    assert plan.remaining
    report = verify_plan_completion(plan)
    assert any("x^3" in issue for issue in report.issues)

    # Updating with both curves satisfies the requirement
    plan.observe("set_simulation_params", "{}", {
        "ok": True, "elementId": "g1", "persisted": True, "rendered": True, "renderStatus": "rendered",
        "revision": 2, "params": {"data": [{"fn": "x^2"}, {"fn": "x^3"}]},
    })
    assert not plan.remaining
    assert plan.overall_status() == "COMPLETED"


def test_optional_step_failure_does_not_block_completion():
    optional = TaskStep("trang trí phụ", frozenset({"add_sticky"}), required=False, kind="generic")
    plan = TaskPlan([optional])
    assert not plan.remaining
    assert plan.overall_status() == "COMPLETED"


def test_successful_graph_deleted_becomes_incomplete():
    plan = TaskPlan.for_turn("Vẽ đồ thị y=x².", {}, TeachingIntent.VISUALIZE)
    plan.observe("add_simulation", "{}", {
        "ok": True, "elementId": "g1", "persisted": True, "rendered": True, "renderStatus": "rendered", "revision": 1,
    })
    assert not plan.remaining
    plan.observe("delete_element", "{}", {"ok": True, "elementId": "g1", "persisted": True})
    assert plan.remaining


# ---------------------------------------------------------------------------
# Phase 2: Quantity-aware task planning & adaptation
# ---------------------------------------------------------------------------


def test_five_exercises_quantity_tracking_and_mid_task_change():
    plan = TaskPlan.for_turn("Cho mình 5 bài tập về đạo hàm.", {}, TeachingIntent.PRACTICE)
    ex_step = next(s for s in plan.steps if s.kind == "exercise")
    assert ex_step.expected_count == 5
    plan.observe("create_exercise", "{}", {"ok": True, "exerciseId": "ex1"})
    plan.observe("create_exercise", "{}", {"ok": True, "exerciseId": "ex2"})
    # Duplicate exercise ID must not inflate count
    plan.observe("create_exercise", "{}", {"ok": True, "exerciseId": "ex2"})
    assert ex_step.completed_count == 2
    assert ex_step.remaining_count == 3
    assert plan.remaining == ["tạo bài tập (2/5)"]
    assert format_progress_label(plan) == "Đã hoàn thành 2/5 bài tập."

    # Learner changes quantity mid-task
    changes = plan.adapt_to_followup("Thôi chỉ cần 2 bài.")
    assert "exercise.expectedCount=2" in changes
    assert not plan.remaining
    assert plan.overall_status() == "COMPLETED"


def test_domain_numbers_are_not_mistaken_for_quantities():
    p1 = TaskPlan.for_turn("Giải phương trình x² + 5x + 6 = 0.", {}, TeachingIntent.SOLVE_PROBLEM)
    assert not any(s.kind == "exercise" for s in p1.steps)

    p2 = TaskPlan.for_turn("Vẽ đồ thị y=3x+2.", {}, TeachingIntent.VISUALIZE)
    assert p2.steps[0].expected_count == 1

    p3 = TaskPlan.for_turn(
        "Dạy chương 3 từ trang 10 đến 20.",
        {"documentScope": {"pageStart": 10, "pageEnd": 20}},
        TeachingIntent.NEW_TOPIC,
    )
    assert not any(s.kind == "exercise" for s in p3.steps)
    assert any(s.kind == "pdf_reading" for s in p3.steps)


def test_advanced_multi_part_lesson_requirements_and_constraints():
    prompt = "Dạy mình đạo hàm từ đầu, có 2 đồ thị, 3 ví dụ từ dễ đến khó và 5 bài tự luyện. Đừng đưa đáp án."
    plan = TaskPlan.for_turn(prompt, {}, TeachingIntent.NEW_TOPIC)
    by_kind = {s.kind: s for s in plan.steps}
    assert by_kind["graph"].expected_count == 2
    assert by_kind["worked_example"].expected_count == 3
    assert by_kind["worked_example"].difficulty_progression is True
    assert by_kind["exercise"].expected_count == 5
    assert by_kind["exercise"].reveal_answers is False
    assert plan.constraints.get("withholdAnswers") is True

    # Bare headings or future announcements must NOT satisfy worked example deliverables
    plan.observe_assistant_text("Ví dụ 1: easy\n\nVí dụ 2: medium\n\nVí dụ 3: hard")
    assert not by_kind["worked_example"].verified

    # Substantive worked examples with concrete problems, steps, and results satisfy the deliverable
    plan.observe_assistant_text(
        "Ví dụ 1: Tính đạo hàm của f(x) = x^2. Áp dụng quy tắc lũy thừa (x^n)' = n*x^(n-1), ta có f'(x) = 2x.\n\n"
        "Ví dụ 2: Tính đạo hàm của g(x) = 3x^3 - 2x + 5. Lấy đạo hàm từng hạng tử, ta có g'(x) = 9x^2 - 2.\n\n"
        "Ví dụ 3: Tính đạo hàm của h(x) = sin(2x). Áp dụng quy tắc hàm hợp u = 2x, u' = 2, suy ra h'(x) = 2cos(2x)."
    )
    assert by_kind["worked_example"].verified


# ---------------------------------------------------------------------------
# Phase 3: PDF coverage intervals & chunk continuation
# ---------------------------------------------------------------------------


def test_interval_merge_and_coverage():
    assert merge_intervals([[0, 900], [500, 1200], [1200, 2000]]) == [[0, 2000]]
    assert intervals_cover_length([[0, 900], [900, 2000]], 2000) is True
    assert intervals_cover_length([[0, 900], [950, 2000]], 2000) is False


def test_pdf_search_documents_offset_continuation(tmp_path: Path):
    db = WhiteboardDB(tmp_path / "pdf.db")
    session = db.ensure_default_session()
    long_page = "A" * 1000 + "B" * 1000 + "C" * 400
    doc = db.save_document_meta(
        doc_id="doc_ch3",
        session_id=session.id,
        filename="chapter.pdf",
        stored_path=str(tmp_path / "chapter.pdf"),
        mime_type="application/pdf",
        page_count=2,
        extracted_text=[long_page, "short page"],
    )

    async def broadcast(_):
        pass

    async def run():
        agent = OpenAICompatAgentSession(session.id, db, broadcast)
        ctx = {"pageId": session.activePageId, "documentId": doc["id"]}
        p1 = await agent._execute_tool("search_documents", {"documentId": doc["id"], "pageStart": 1, "pageEnd": 1, "offset": 0}, ctx)
        page1 = p1["pages"][0]
        assert page1["offset"] == 0 and page1["endOffset"] == 900 and page1["totalLength"] == 2400
        assert page1["nextOffset"] == 900 and page1["complete"] is False and page1["truncated"] is True

        p2 = await agent._execute_tool("search_documents", {"documentId": doc["id"], "pageStart": 1, "pageEnd": 1, "offset": 900}, ctx)
        page2 = p2["pages"][0]
        assert page2["offset"] == 900 and page2["endOffset"] == 1800 and page2["nextOffset"] == 1800

        p3 = await agent._execute_tool("search_documents", {"documentId": doc["id"], "pageStart": 1, "pageEnd": 1, "offset": 1800}, ctx)
        page3 = p3["pages"][0]
        assert page3["offset"] == 1800 and page3["endOffset"] == 2400 and page3["nextOffset"] is None

        plan = TaskPlan.for_turn(
            "Đọc trang 1 đến 2",
            {"documentScope": {"pageStart": 1, "pageEnd": 2}},
            TeachingIntent.NEW_TOPIC,
        )
        plan.observe("search_documents", "{}", p1)
        assert plan.remaining
        assert plan.steps[0].next_offset_for_page(1) == 900
        plan.observe("search_documents", "{}", p2)
        assert plan.remaining
        plan.observe("search_documents", "{}", p3)
        assert not plan.steps[0].is_page_complete(2)

        short = await agent._execute_tool("search_documents", {"documentId": doc["id"], "pageStart": 2, "pageEnd": 2}, ctx)
        assert short["pages"][0]["complete"] is True
        plan.observe("search_documents", "{}", short)
        assert not plan.remaining

    asyncio.run(run())


# ---------------------------------------------------------------------------
# Phase 4: Matter.js & Mafs referential consistency
# ---------------------------------------------------------------------------


def test_matter_rejects_dangling_constraint_on_body_removal_and_allows_coordinated_update():
    entry = {"widgetKey": "matter-scene", "parameters": ["bodies", "constraints"]}
    initial = {
        "bodies": [
            {"id": "b1", "shape": "circle", "x": 0, "y": 0},
            {"id": "b2", "shape": "circle", "x": 10, "y": 0},
        ],
        "constraints": [{"bodyA": "b1", "bodyB": "b2", "kind": "rod"}],
    }
    with pytest.raises(ValueError, match="b2"):
        merge_simulation_params(entry, initial, {"bodies": [{"id": "b1", "shape": "circle", "x": 0, "y": 0}]})

    # Coordinated removal succeeds
    merged = merge_simulation_params(
        entry,
        initial,
        {"bodies": [{"id": "b1", "shape": "circle", "x": 0, "y": 0}], "constraints": []},
    )
    assert len(merged["bodies"]) == 1 and merged["constraints"] == []


def test_mafs_rejects_duplicate_point_ids():
    entry = {"widgetKey": "mafs-scene", "parameters": ["points"]}
    with pytest.raises(ValueError, match="ID riêng"):
        merge_simulation_params(entry, {}, {"points": [{"id": "p1", "x": 0, "y": 0}, {"id": "p1", "x": 1, "y": 1}]})


# ---------------------------------------------------------------------------
# Phase 5 & 15: Bounded recovery and adaptive budgets
# ---------------------------------------------------------------------------


def test_bounded_recovery_stops_on_no_progress_and_uncertain_mutation():
    plan = TaskPlan.for_turn("Cho mình 3 bài tập.", {}, TeachingIntent.PRACTICE)
    assert plan.recovery_instruction() is not None
    # Same state (no progress) stops further recovery
    assert plan.recovery_instruction() is None

    # Making progress allows another recovery attempt
    plan2 = TaskPlan.for_turn("Cho mình 3 bài tập.", {}, TeachingIntent.PRACTICE)
    assert plan2.recovery_instruction() is not None
    plan2.observe("create_exercise", "{}", {"ok": True, "exerciseId": "e1"})
    assert plan2.recovery_instruction() is not None
    plan2.observe("create_exercise", "{}", {"ok": True, "exerciseId": "e2"})
    assert plan2.recovery_instruction() is not None
    # Reached max_recovery_rounds (3)
    assert plan2.recovery_instruction() is None

    # Uncertain mutation blocks automatic recovery
    plan3 = TaskPlan.for_turn("Vẽ đồ thị y=x².", {}, TeachingIntent.VISUALIZE)
    plan3.uncertain_mutation = True
    assert plan3.recovery_instruction() is None


def test_adaptive_execution_budget_scales_with_complexity():
    quick = ExecutionBudget.for_task(10, intent_name="QUICK_EXPLANATION")
    assert quick.tool_limit <= 8
    heavy = ExecutionBudget.for_task(10, intent_name="NEW_TOPIC", expected_outputs=8, has_document_scope=True)
    assert heavy.tool_limit >= 14 and heavy.tool_limit <= 32


# ---------------------------------------------------------------------------
# Phase 10: Vietnamese reference resolution & finalization
# ---------------------------------------------------------------------------


def test_vietnamese_reference_resolver():
    elements = [
        BoardElement(
            id="el_red", pageId="p1", sessionId="s1", type="graph", author="agent",
            x=100, y=100, width=300, height=200, style=ElementStyle(strokeColor="#dc2626"),
        ),
        BoardElement(
            id="el_blue", pageId="p1", sessionId="s1", type="graph", author="agent",
            x=500, y=100, width=300, height=200, style=ElementStyle(strokeColor="#2563eb"),
        ),
        BoardElement(
            id="el_formula", pageId="p1", sessionId="s1", type="formula", author="agent",
            x=100, y=400, width=200, height=60, mathSource="f'(x)=2x",
        ),
    ]
    res_color = resolve_references("Đổi độ dày đường màu đỏ.", elements)
    assert res_color.resolved_ids == ["el_red"] and not res_color.ambiguous

    res_left = resolve_references("Xóa hình bên trái.", elements)
    assert res_left.resolved_ids == ["el_red"]

    res_formula = resolve_references("Giải thích công thức ở trên.", elements)
    assert res_formula.resolved_ids == ["el_formula"]

    res_sel = resolve_references("Đổi màu nó sang xanh.", elements, selected_ids=["el_blue"])
    assert res_sel.resolved_ids == ["el_blue"]


def test_finalization_helpers():
    plan = TaskPlan.for_turn("Cho mình 3 bài tập.", {}, TeachingIntent.PRACTICE)
    plan.observe("create_exercise", "{}", {"ok": True, "exerciseId": "e1"})
    partial, db_status, evt_status = determine_terminal_status(
        plan, hit_step_limit=False, lesson_workspace=False, intent=TeachingIntent.PRACTICE,
    )
    assert partial is True and db_status == "partial" and evt_status == "PARTIAL"
    text = build_final_assistant_text("Đã tạo bài 1.", plan, hit_step_limit=False)
    assert "Chưa xác nhận được:" in text and "1/3" in text
