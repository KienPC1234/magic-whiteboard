"""Unit tests for whiteboard.pedagogy.controller."""

from __future__ import annotations

import pytest

from whiteboard.pedagogy import (
    HINT_LEVEL_LABELS,
    HintLevel,
    TeachingContext,
    TeachingController,
    TeachingMode,
    detect_teaching_mode,
)


class TestDetectTeachingMode:
    @pytest.mark.parametrize(
        ("prompt", "expected"),
        [
            ("Giải chi tiết bài này giúp mình", TeachingMode.WORKED_EXAMPLE),
            ("Cho mình lời giải đầy đủ nhé", TeachingMode.WORKED_EXAMPLE),
            ("Cho đáp án luôn đi", TeachingMode.WORKED_EXAMPLE),
            ("Gợi ý bước tiếp theo", TeachingMode.HINT),
            ("Give me a hint please", TeachingMode.HINT),
            ("Chỉ dẫn một chút thôi", TeachingMode.HINT),
            ("Dạy mình theo kiểu socratic", TeachingMode.SOCRATIC),
            ("Hỏi từng bước để mình tự nghĩ", TeachingMode.SOCRATIC),
            ("Dạy mình phần đạo hàm", TeachingMode.GUIDED_DISCOVERY),
            ("Gợi mở hướng làm giúp mình", TeachingMode.GUIDED_DISCOVERY),
            ("Cho mình thêm bài tập tương tự", TeachingMode.PRACTICE),
            ("Luyện tập chương tích phân", TeachingMode.PRACTICE),
            ("Cho bài để mình tự làm", TeachingMode.PRACTICE),
            ("Mình sai ở đâu vậy?", TeachingMode.ERROR_CORRECTION),
            ("Bước này đúng chưa?", TeachingMode.ERROR_CORRECTION),
            ("Kiểm tra giúp lời giải này", TeachingMode.ERROR_CORRECTION),
            ("Ôn tập lại phần giới hạn", TeachingMode.REVIEW),
            ("Nhắc lại định lý Rolle", TeachingMode.REVIEW),
            ("Cho mình review kiến thức cũ", TeachingMode.REVIEW),
            ("Đạo hàm của sin(x) là gì?", TeachingMode.EXPLAIN),
            ("I think this function is continuous", TeachingMode.EXPLAIN),
        ],
    )
    def test_prompt_classification(self, prompt: str, expected: TeachingMode) -> None:
        assert detect_teaching_mode(prompt) is expected

    def test_full_solution_takes_priority_over_other_keywords(self) -> None:
        prompt = "Mình không cần gợi ý nữa, giải chi tiết bài tập này luôn"
        assert detect_teaching_mode(prompt) is TeachingMode.WORKED_EXAMPLE

    def test_empty_prompt_defaults_and_selection_context(self) -> None:
        assert detect_teaching_mode("   ") is TeachingMode.EXPLAIN
        assert (
            detect_teaching_mode("", has_pending_prompt=True, has_selection=True)
            is TeachingMode.ERROR_CORRECTION
        )


class TestHintLevelAndContext:
    def test_hint_level_labels_cover_all_levels(self) -> None:
        assert list(HintLevel) == [1, 2, 3, 4]
        assert set(HINT_LEVEL_LABELS.keys()) == set(HintLevel)
        assert HINT_LEVEL_LABELS[HintLevel.CONCEPTUAL] == "Nhắc lại khái niệm/trực giác"
        assert HINT_LEVEL_LABELS[HintLevel.FORMULA] == "Công thức/định lý liên quan"
        assert HINT_LEVEL_LABELS[HintLevel.PARTIAL_STEP] == "Gợi ý bước đầu tiên"
        assert HINT_LEVEL_LABELS[HintLevel.DETAILED] == "Giải thích chi tiết"

    def test_invalid_hint_level_raises(self) -> None:
        with pytest.raises(ValueError, match="hint_level"):
            TeachingContext(hint_level=-1)
        with pytest.raises(ValueError, match="hint_level"):
            TeachingContext(hint_level=5)


class TestTeachingController:
    def setup_method(self) -> None:
        self.controller = TeachingController()

    def test_next_hint_level_increments_and_caps_at_four(self) -> None:
        assert self.controller.next_hint_level(TeachingContext(hint_level=0)) == 1
        assert self.controller.next_hint_level(TeachingContext(hint_level=1)) == 2
        assert self.controller.next_hint_level(TeachingContext(hint_level=2)) == 3
        assert self.controller.next_hint_level(TeachingContext(hint_level=3)) == 4
        assert self.controller.next_hint_level(TeachingContext(hint_level=4)) == 4

    def test_next_hint_level_does_not_mutate_context(self) -> None:
        ctx = TeachingContext(hint_level=1)
        assert self.controller.next_hint_level(ctx) == 2
        assert ctx.hint_level == 1

    @pytest.mark.parametrize(
        "mode",
        [
            TeachingMode.SOCRATIC,
            TeachingMode.GUIDED_DISCOVERY,
            TeachingMode.PRACTICE,
            TeachingMode.HINT,
        ],
    )
    def test_should_withhold_answer_in_withholding_modes(self, mode: TeachingMode) -> None:
        ctx = TeachingContext(mode=mode, hint_level=2)
        assert self.controller.should_withhold_answer(ctx, "Mình chưa rõ bước này") is True

    @pytest.mark.parametrize(
        "mode",
        [
            TeachingMode.EXPLAIN,
            TeachingMode.WORKED_EXAMPLE,
            TeachingMode.REVIEW,
            TeachingMode.ERROR_CORRECTION,
        ],
    )
    def test_should_not_withhold_answer_in_direct_modes(self, mode: TeachingMode) -> None:
        ctx = TeachingContext(mode=mode, hint_level=0)
        assert self.controller.should_withhold_answer(ctx, "Giải thích giúp") is False

    def test_should_release_answer_on_explicit_request_or_level_4_or_flag(self) -> None:
        base = TeachingContext(mode=TeachingMode.SOCRATIC, hint_level=1)
        assert self.controller.should_withhold_answer(base, "Cho đáp án luôn") is False
        assert self.controller.should_withhold_answer(base, "Giải chi tiết giúp mình") is False

        level_4 = TeachingContext(mode=TeachingMode.HINT, hint_level=4)
        assert self.controller.should_withhold_answer(level_4, "Gợi ý nữa") is False

        allowed = TeachingContext(mode=TeachingMode.PRACTICE, hint_level=1, allow_full_solution=True)
        assert self.controller.should_withhold_answer(allowed, "Mình bí rồi") is False

    def test_record_attempt_returns_new_context_with_metadata(self) -> None:
        ctx = TeachingContext(
            learning_objective="Tính đạo hàm hàm hợp",
            hint_level=1,
            relevant_element_ids=["el_1"],
            explained_concepts=["quy tắc dây chuyền"],
        )
        updated = self.controller.record_attempt(ctx, "  2x cos(x^2)  ", is_correct=True)

        assert ctx.student_attempts == []
        assert len(updated.student_attempts) == 1
        assert updated.student_attempts[0] == {
            "attempt_number": 1,
            "response": "2x cos(x^2)",
            "is_correct": True,
            "hint_level": 1,
        }

        updated_2 = self.controller.record_attempt(updated, "sai rồi", is_correct=False)
        assert len(updated.student_attempts) == 1
        assert len(updated_2.student_attempts) == 2
        assert updated_2.student_attempts[1]["attempt_number"] == 2
        assert updated_2.student_attempts[1]["is_correct"] is False

    def test_build_pedagogy_directive_contains_high_signal_context(self) -> None:
        ctx = TeachingContext(
            learning_objective="Hiểu đạo hàm của hàm hợp",
            current_step="Xác định hàm trong và hàm ngoài",
            relevant_element_ids=["eq_1", "arrow_2"],
            pending_question="Nếu u = x^2 thì u' bằng gì?",
            hint_level=2,
            explained_concepts=["đạo hàm cơ bản"],
            mode=TeachingMode.SOCRATIC,
        )
        ctx = self.controller.record_attempt(ctx, "2x", is_correct=True)
        directive = self.controller.build_pedagogy_directive(ctx)

        assert "socratic" in directive
        assert "Hiểu đạo hàm của hàm hợp" in directive
        assert "Xác định hàm trong và hàm ngoài" in directive
        assert "Nếu u = x^2 thì u' bằng gì?" in directive
        assert "2/4 (Công thức/định lý liên quan)" in directive
        assert "GIỮ LẠI đáp án cuối" in directive
        assert "Số lượt thử: 1 (lượt gần nhất: đúng)" in directive
        assert "đạo hàm cơ bản" in directive
        assert "eq_1, arrow_2" in directive

    def test_build_pedagogy_directive_allows_answer_at_level_4(self) -> None:
        ctx = TeachingContext(mode=TeachingMode.HINT, hint_level=4)
        directive = self.controller.build_pedagogy_directive(ctx)
        assert "4/4 (Giải thích chi tiết)" in directive
        assert "ĐƯỢC PHÉP trình bày lời giải đầy đủ" in directive
