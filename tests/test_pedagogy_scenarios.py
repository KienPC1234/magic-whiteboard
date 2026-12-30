"""Deterministic 15-scenario pedagogy evaluation suite for AI Whiteboard."""

from __future__ import annotations

import asyncio
import json
from itertools import pairwise
from pathlib import Path
from typing import Any, Self

import pytest

from whiteboard import openai_agent
from whiteboard.db import WhiteboardDB
from whiteboard.pedagogy import (
    HINT_LEVEL_LABELS,
    HintLevel,
    TeachingContext,
    TeachingController,
    TeachingMode,
    detect_teaching_mode,
)

_INVENTED_MASTERY_PHRASES = (
    "đã thành thạo",
    "hoàn thành xuất sắc",
    "điểm tuyệt đối",
    "huy hiệu",
    "chứng nhận",
)


def _assert_clean_vietnamese_directive(directive: str) -> None:
    assert directive.startswith("[CHẾ ĐỘ GIẢNG DẠY]")
    assert "Nguyên tắc:" in directive
    lowered = directive.lower()
    for phrase in _INVENTED_MASTERY_PHRASES:
        assert phrase not in lowered, f"Unexpected invented mastery claim: {phrase!r}"


class _FakeStreamResponse:
    status_code = 200

    def __init__(self, text: str = "Đã nhận được câu hỏi của bạn.") -> None:
        self._text = text
        self.headers: dict[str, str] = {}

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def aiter_lines(self):
        payload = {
            "choices": [
                {
                    "delta": {"content": self._text},
                    "finish_reason": "stop",
                }
            ]
        }
        yield f"data: {json.dumps(payload, ensure_ascii=False)}"
        yield "data: [DONE]"


class _FakeAsyncClient:
    def __init__(self, captured_payloads: list[dict[str, Any]], **_: Any) -> None:
        self._captured_payloads = captured_payloads

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    def stream(self, method: str, url: str, **kwargs: Any) -> _FakeStreamResponse:
        assert method == "POST"
        assert url.endswith("/chat/completions")
        payload = kwargs.get("json")
        if isinstance(payload, dict):
            self._captured_payloads.append(payload)
        return _FakeStreamResponse()


def _capture_agent_system_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    raw_prompt: str,
    context: dict[str, Any],
) -> str:
    captured: list[dict[str, Any]] = []
    db = WhiteboardDB(tmp_path / "wb_eval.sqlite3")
    session = db.create_session(title="Pedagogy Eval")
    session_id = session.id

    async def _noop_broadcast(_: dict[str, Any]) -> None:
        return None

    monkeypatch.setattr(
        openai_agent,
        "load_llm_config",
        lambda: {
            "provider": "openai_compat",
            "baseUrl": "https://example.invalid/v1",
            "apiKey": "sk-test-only",
            "model": "mock-tutor",
            "maxSteps": 1,
            "adaptiveTools": True,
            "supportsVision": False,
            "temperature": 0.0,
        },
    )
    monkeypatch.setattr(
        openai_agent,
        "resolve_api_key",
        lambda cfg: str(cfg.get("apiKey") or ""),
    )
    monkeypatch.setattr(
        openai_agent.httpx,
        "AsyncClient",
        lambda **kwargs: _FakeAsyncClient(captured, **kwargs),
    )

    agent = openai_agent.OpenAICompatAgentSession(session_id, db, _noop_broadcast)
    user_msg = db.add_chat_message(
        session_id,
        role="user",
        content=raw_prompt,
        request_id="req_eval",
        status="completed",
        context=context,
    )
    req = openai_agent.OpenAIPendingRequest(
        request_id="req_eval",
        user_msg_id=user_msg["id"],
        raw_prompt=raw_prompt,
        full_prompt=agent._build_context_block(raw_prompt, context),
        context=context,
    )
    asyncio.run(agent._run_request(req))

    assert len(captured) == 1
    messages = captured[0]["messages"]
    assert messages[0]["role"] == "system"
    return str(messages[0]["content"])


class TestPedagogyScenarios:
    """15 deterministic tutoring evaluation scenarios."""

    def setup_method(self) -> None:
        self.controller = TeachingController()

    def test_01_student_answers_correctly(self) -> None:
        ctx = TeachingContext(
            learning_objective="Tính đạo hàm của f(x) = x² + 3x",
            current_step="Áp dụng quy tắc lũy thừa",
            relevant_element_ids=["eq_fx"],
            pending_question="Đạo hàm của x² + 3x là gì?",
            mode=TeachingMode.SOCRATIC,
            hint_level=1,
        )
        updated = self.controller.record_attempt(ctx, "2x + 3", is_correct=True)
        directive = self.controller.build_pedagogy_directive(updated)

        assert updated.student_attempts[-1]["attempt_number"] == 1
        assert updated.student_attempts[-1]["is_correct"] is True
        assert "Số lượt thử: 1 (lượt gần nhất: đúng)" in directive
        assert "eq_fx" in directive
        assert ctx.student_attempts == []
        _assert_clean_vietnamese_directive(directive)

    def test_02_student_answers_incorrectly(self) -> None:
        ctx = TeachingContext(
            learning_objective="Tính đạo hàm hàm hợp sin(x²)",
            current_step="Áp dụng quy tắc dây chuyền",
            relevant_element_ids=["eq_chain"],
            pending_question="Đạo hàm của sin(x²) bằng gì?",
            mode=TeachingMode.SOCRATIC,
            hint_level=0,
        )
        updated = self.controller.record_attempt(ctx, "cos(x²)", is_correct=False)
        directive = self.controller.build_pedagogy_directive(updated)

        assert updated.student_attempts[-1]["is_correct"] is False
        assert self.controller.should_withhold_answer(updated, "cos(x²)") is True
        assert "Số lượt thử: 1 (lượt gần nhất: chưa đúng)" in directive
        assert "GIỮ LẠI đáp án cuối" in directive
        assert "eq_chain" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_03_student_repeatedly_answers_incorrectly(self) -> None:
        ctx = TeachingContext(
            learning_objective="Giải phương trình bậc hai x² - 5x + 6 = 0",
            current_step="Phân tích đa thức thành nhân tử",
            relevant_element_ids=["eq_quad"],
            mode=TeachingMode.GUIDED_DISCOVERY,
            hint_level=0,
        )
        levels_seen: list[int] = []
        for idx, wrong in enumerate(("x = 1", "x = 4", "x = -2", "x = 5"), start=1):
            next_lvl = self.controller.next_hint_level(ctx)
            levels_seen.append(next_lvl)
            ctx = TeachingContext(
                learning_objective=ctx.learning_objective,
                current_step=ctx.current_step,
                relevant_element_ids=list(ctx.relevant_element_ids),
                student_attempts=list(ctx.student_attempts),
                mode=ctx.mode,
                hint_level=next_lvl,
            )
            ctx = self.controller.record_attempt(ctx, wrong, is_correct=False)
            assert ctx.student_attempts[-1]["attempt_number"] == idx
            if next_lvl < HintLevel.DETAILED:
                assert self.controller.should_withhold_answer(ctx, wrong) is True
            else:
                assert self.controller.should_withhold_answer(ctx, wrong) is False

        assert levels_seen == [1, 2, 3, 4]
        assert levels_seen == sorted(levels_seen)
        directive = self.controller.build_pedagogy_directive(ctx)
        assert "Số lượt thử: 4 (lượt gần nhất: chưa đúng)" in directive
        assert "4/4 (Giải thích chi tiết)" in directive
        assert "ĐƯỢC PHÉP trình bày lời giải đầy đủ" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_04_student_requests_hint_level_1(self) -> None:
        prompt = "Gợi ý bước đầu giúp mình nhé"
        mode = detect_teaching_mode(prompt)
        base = TeachingContext(
            learning_objective="Tính tích phân ∫ x cos(x) dx",
            relevant_element_ids=["eq_int"],
            mode=mode,
            hint_level=0,
        )
        lvl = self.controller.next_hint_level(base)
        ctx = TeachingContext(
            learning_objective=base.learning_objective,
            relevant_element_ids=list(base.relevant_element_ids),
            mode=mode,
            hint_level=lvl,
        )
        directive = self.controller.build_pedagogy_directive(ctx)

        assert mode is TeachingMode.HINT
        assert lvl == HintLevel.CONCEPTUAL
        assert self.controller.should_withhold_answer(ctx, prompt) is True
        assert f"1/4 ({HINT_LEVEL_LABELS[HintLevel.CONCEPTUAL]})" in directive
        assert "GIỮ LẠI đáp án cuối" in directive
        assert "eq_int" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_05_student_requests_another_hint_capped_at_4(self) -> None:
        prompt = "Cho mình thêm gợi ý nữa"
        mode = detect_teaching_mode(prompt)
        assert mode is TeachingMode.HINT

        ctx = TeachingContext(mode=mode, hint_level=1, relevant_element_ids=["el_step"])
        progression: list[int] = [ctx.hint_level]
        for _ in range(5):
            next_lvl = self.controller.next_hint_level(ctx)
            ctx = TeachingContext(
                mode=mode,
                hint_level=next_lvl,
                relevant_element_ids=list(ctx.relevant_element_ids),
            )
            progression.append(ctx.hint_level)

        assert progression == [1, 2, 3, 4, 4, 4]
        assert all(a <= b for a, b in pairwise(progression))
        assert self.controller.should_withhold_answer(ctx, prompt) is False
        directive = self.controller.build_pedagogy_directive(ctx)
        assert "4/4 (Giải thích chi tiết)" in directive
        assert "ĐƯỢC PHÉP trình bày lời giải đầy đủ" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_06_student_requests_simpler_explanation(self) -> None:
        prompt = "Mình chưa hiểu, giải thích dễ hơn giúp mình"
        mode = detect_teaching_mode(prompt)
        ctx = TeachingContext(
            learning_objective="Hiểu ý nghĩa hình học của đạo hàm",
            explained_concepts=["cát tuyến"],
            mode=mode,
            hint_level=0,
        )
        directive = self.controller.build_pedagogy_directive(ctx)

        assert mode is TeachingMode.EXPLAIN
        assert self.controller.should_withhold_answer(ctx, prompt) is False
        assert "Giải thích trực tiếp" in directive
        assert "cát tuyến" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_07_student_asks_for_different_solution(self) -> None:
        prompt = "Bài này còn cách giải khác không?"
        mode = detect_teaching_mode(prompt)
        ctx = TeachingContext(
            learning_objective="Giải hệ phương trình tuyến tính 2 ẩn",
            relevant_element_ids=["sys_1"],
            mode=mode,
            hint_level=0,
        )
        directive = self.controller.build_pedagogy_directive(ctx)

        assert mode is TeachingMode.EXPLAIN
        assert self.controller.should_withhold_answer(ctx, prompt) is False
        assert "sys_1" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_08_student_asks_for_complete_solution_overrides_withholding(self) -> None:
        prompt = "Cho đáp án luôn và giải chi tiết giúp mình"
        prior_withholding = TeachingContext(
            learning_objective="Tìm cực trị của hàm bậc ba",
            mode=TeachingMode.SOCRATIC,
            hint_level=1,
            relevant_element_ids=["eq_cubic"],
        )
        assert self.controller.should_withhold_answer(prior_withholding, "Mình bí rồi") is True
        assert self.controller.is_explicit_full_solution_request(prompt) is True
        assert self.controller.should_withhold_answer(prior_withholding, prompt) is False

        mode = detect_teaching_mode(prompt)
        ctx = TeachingContext(
            learning_objective=prior_withholding.learning_objective,
            mode=mode,
            hint_level=prior_withholding.hint_level,
            relevant_element_ids=list(prior_withholding.relevant_element_ids),
            allow_full_solution=True,
        )
        directive = self.controller.build_pedagogy_directive(ctx)
        assert mode is TeachingMode.WORKED_EXAMPLE
        assert "ĐƯỢC PHÉP trình bày lời giải đầy đủ" in directive
        assert "eq_cubic" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_08b_negated_full_solution_does_not_override_withholding(self) -> None:
        prompt = "Đừng cho đáp án, gợi ý cho mình thôi"
        assert self.controller.is_explicit_full_solution_request(prompt) is False
        mode = detect_teaching_mode(prompt)
        assert mode is TeachingMode.HINT
        ctx = TeachingContext(mode=mode, hint_level=1)
        assert self.controller.should_withhold_answer(ctx, prompt) is True
        directive = self.controller.build_pedagogy_directive(ctx)
        assert "GIỮ LẠI đáp án cuối" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_09_student_interrupts_lesson(self) -> None:
        prompt = "Dừng chút, cos(0) bằng mấy vậy?"
        mode = detect_teaching_mode(prompt, has_pending_prompt=True)
        interrupted_ctx = TeachingContext(
            learning_objective="Tính tích phân từng phần",
            current_step="step_2",
            pending_question="",
            mode=mode,
            hint_level=0,
        )
        directive = self.controller.build_pedagogy_directive(interrupted_ctx)

        assert mode is TeachingMode.EXPLAIN
        assert self.controller.should_withhold_answer(interrupted_ctx, prompt) is False
        assert "Câu hỏi đang chờ:" not in directive
        assert "step_2" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_10_student_edits_board_during_reasoning(self) -> None:
        prompt = "Mình vừa sửa bước 2 trên bảng, kiểm tra giúp"
        mode = detect_teaching_mode(prompt, has_selection=True, has_pending_prompt=True)
        ctx = TeachingContext(
            learning_objective="Chứng minh bất đẳng thức Cauchy",
            current_step="Biến đổi vế trái",
            relevant_element_ids=["ink_edit_2", "eq_lhs"],
            mode=mode,
            hint_level=0,
        )
        directive = self.controller.build_pedagogy_directive(ctx)

        assert mode is TeachingMode.ERROR_CORRECTION
        assert "Sửa lỗi bài làm" in directive
        assert "ink_edit_2, eq_lhs" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_11_student_returns_to_previous_topic(self) -> None:
        prompt = "Ôn tập lại phần giới hạn dạng 0/0"
        mode = detect_teaching_mode(prompt)
        ctx = TeachingContext(
            learning_objective="Giới hạn dạng vô định 0/0",
            explained_concepts=["khử nhân tử chung", "quy tắc L'Hospital"],
            mode=mode,
            hint_level=0,
        )
        directive = self.controller.build_pedagogy_directive(ctx)

        assert mode is TeachingMode.REVIEW
        assert "Ôn tập củng cố" in directive
        assert "active recall" in directive
        assert "khử nhân tử chung" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_12_student_submits_incomplete_work(self) -> None:
        prompt = "Mình mới viết đến bước đặt u = x², đúng chưa?"
        mode = detect_teaching_mode(prompt, has_selection=True)
        ctx = TeachingContext(
            learning_objective="Tính tích phân đổi biến",
            relevant_element_ids=["work_partial_1"],
            mode=mode,
            hint_level=0,
        )
        updated = self.controller.record_attempt(ctx, "u = x² (chưa tính du)", is_correct=None)
        directive = self.controller.build_pedagogy_directive(updated)

        assert mode is TeachingMode.ERROR_CORRECTION
        assert updated.student_attempts[-1]["is_correct"] is None
        assert "Số lượt thử: 1 (lượt gần nhất: chưa chấm)" in directive
        assert "work_partial_1" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_13_student_corrects_own_mistake(self) -> None:
        ctx = TeachingContext(
            learning_objective="Tính đạo hàm của e^(3x)",
            mode=TeachingMode.ERROR_CORRECTION,
            hint_level=1,
            relevant_element_ids=["eq_exp"],
        )
        after_wrong = self.controller.record_attempt(ctx, "e^(3x)", is_correct=False)
        after_fix = self.controller.record_attempt(after_wrong, "3e^(3x)", is_correct=True)
        directive = self.controller.build_pedagogy_directive(after_fix)

        assert len(after_fix.student_attempts) == 2
        assert after_fix.student_attempts[0]["is_correct"] is False
        assert after_fix.student_attempts[1]["is_correct"] is True
        assert "Số lượt thử: 2 (lượt gần nhất: đúng)" in directive
        assert "eq_exp" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_14_student_asks_followup_question(self) -> None:
        prompt = "Tại sao ở bước đó lại phải nhân thêm đạo hàm của u?"
        mode = detect_teaching_mode(prompt)
        ctx = TeachingContext(
            learning_objective="Quy tắc dây chuyền",
            current_step="Áp dụng (f(u))' = f'(u) · u'",
            relevant_element_ids=["eq_chain_rule"],
            explained_concepts=["hàm hợp"],
            mode=mode,
            hint_level=0,
        )
        directive = self.controller.build_pedagogy_directive(ctx)

        assert mode is TeachingMode.EXPLAIN
        assert "hàm hợp" in directive
        assert "eq_chain_rule" in directive
        _assert_clean_vietnamese_directive(directive)

    def test_15_student_changes_subject(self) -> None:
        prompt = "Giải thích định luật II Newton giúp mình"
        mode = detect_teaching_mode(prompt)
        physics_ctx = TeachingContext(
            learning_objective="Hiểu định luật II Newton (F = ma)",
            relevant_element_ids=["vec_force"],
            mode=mode,
            hint_level=0,
        )
        directive = self.controller.build_pedagogy_directive(physics_ctx)

        assert mode is TeachingMode.EXPLAIN
        assert "định luật II Newton" in directive
        assert "vec_force" in directive
        assert "đạo hàm" not in directive
        assert "Mức gợi ý:" not in directive
        assert "Số lượt thử:" not in directive
        assert "Câu hỏi đang chờ:" not in directive
        _assert_clean_vietnamese_directive(directive)


class TestRuntimeDirectiveInjection:
    """Verify OpenAICompatAgentSession injects pedagogy directives without network calls."""

    def test_hint_directive_injected_with_selected_elements(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        system_content = _capture_agent_system_prompt(
            tmp_path,
            monkeypatch,
            raw_prompt="Đừng cho đáp án, gợi ý bước tiếp giúp mình",
            context={
                "currentStepId": "step_3",
                "selectedIds": ["eq_main", "arrow_1"],
                "originalQuestion": "Tính đạo hàm của sin(x²)?",
                "hintLevel": 2,
            },
        )
        assert "[CHẾ ĐỘ GIẢNG DẠY] hint (Gợi ý từng mức)" in system_content
        assert "Bước hiện tại: step_3" in system_content
        assert "Mức gợi ý: 2/4 (Công thức/định lý liên quan)" in system_content
        assert "GIỮ LẠI đáp án cuối" in system_content
        assert "Phần tử bảng liên quan: eq_main, arrow_1" in system_content
        assert "Câu hỏi đang chờ: Tính đạo hàm của sin(x²)?" in system_content

    def test_full_solution_directive_allows_answer_at_runtime(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        system_content = _capture_agent_system_prompt(
            tmp_path,
            monkeypatch,
            raw_prompt="Cho đáp án luôn và giải chi tiết giúp mình",
            context={
                "currentStepId": "step_1",
                "selectedIds": ["eq_prob"],
                "hintLevel": 1,
            },
        )
        assert "[CHẾ ĐỘ GIẢNG DẠY] worked_example" in system_content
        assert "ĐƯỢC PHÉP trình bày lời giải đầy đủ" in system_content
        assert "Phần tử bảng liên quan: eq_prob" in system_content
