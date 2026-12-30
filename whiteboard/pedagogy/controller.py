"""Deterministic teaching mode detection, hint ladder, and directive builder."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from enum import IntEnum, StrEnum
from typing import Any


class TeachingMode(StrEnum):
    """Supported pedagogical modes for a tutoring turn."""

    EXPLAIN = "explain"
    GUIDED_DISCOVERY = "guided_discovery"
    SOCRATIC = "socratic"
    WORKED_EXAMPLE = "worked_example"
    PRACTICE = "practice"
    HINT = "hint"
    REVIEW = "review"
    ERROR_CORRECTION = "error_correction"


class HintLevel(IntEnum):
    """Progressive 4-step hint ladder."""

    CONCEPTUAL = 1
    FORMULA = 2
    PARTIAL_STEP = 3
    DETAILED = 4


HINT_LEVEL_LABELS: dict[HintLevel, str] = {
    HintLevel.CONCEPTUAL: "Nhắc lại khái niệm/trực giác",
    HintLevel.FORMULA: "Công thức/định lý liên quan",
    HintLevel.PARTIAL_STEP: "Gợi ý bước đầu tiên",
    HintLevel.DETAILED: "Giải thích chi tiết",
}

_WITHHOLDING_MODES: frozenset[TeachingMode] = frozenset(
    {
        TeachingMode.SOCRATIC,
        TeachingMode.GUIDED_DISCOVERY,
        TeachingMode.PRACTICE,
        TeachingMode.HINT,
    }
)

_MODE_LABELS: dict[TeachingMode, str] = {
    TeachingMode.EXPLAIN: "Giải thích trực tiếp",
    TeachingMode.GUIDED_DISCOVERY: "Khám phá có dẫn dắt",
    TeachingMode.SOCRATIC: "Socrates (hỏi đáp dẫn dắt)",
    TeachingMode.WORKED_EXAMPLE: "Ví dụ mẫu / Lời giải đầy đủ",
    TeachingMode.PRACTICE: "Luyện tập",
    TeachingMode.HINT: "Gợi ý từng mức",
    TeachingMode.REVIEW: "Ôn tập củng cố",
    TeachingMode.ERROR_CORRECTION: "Sửa lỗi bài làm",
}

_MODE_RULES: dict[TeachingMode, str] = {
    TeachingMode.EXPLAIN: (
        "Giải thích ngắn gọn từ trực giác đến định nghĩa và công thức. "
        "Giải nghĩa từng ký hiệu mới và kết thúc bằng 1 câu hỏi kiểm tra nhẹ."
    ),
    TeachingMode.GUIDED_DISCOVERY: (
        "Chia vấn đề thành các bước nhỏ. Dẫn dắt người học tự suy luận từng ý, "
        "chưa đưa ngay kết quả cuối cùng."
    ),
    TeachingMode.SOCRATIC: (
        "Đặt duy nhất 1 câu hỏi gợi mở vừa sức mỗi lượt. Không tiết lộ đáp án cuối, "
        "phản hồi dựa trực tiếp vào câu trả lời của người học."
    ),
    TeachingMode.WORKED_EXAMPLE: (
        "Trình bày lời giải đầy đủ, rõ từng bước, kiểm chứng kết quả và nêu "
        "ngắn gọn lỗi sai dễ gặp."
    ),
    TeachingMode.PRACTICE: (
        "Giao bài tập phù hợp mục tiêu hiện tại để người học tự làm. "
        "Không giải thay trước khi người học thử trả lời."
    ),
    TeachingMode.HINT: (
        "Chỉ cung cấp gợi ý đúng với mức hiện tại trên thang 1-4. "
        "Giữ lại đáp án cuối cho đến khi người học tự làm hoặc đạt mức 4."
    ),
    TeachingMode.REVIEW: (
        "Tập trung gợi nhớ chủ động (active recall) trước khi nhắc lại lý thuyết. "
        "Tóm gọn các ý cốt lõi đã học."
    ),
    TeachingMode.ERROR_CORRECTION: (
        "Chỉ rõ bước đúng, vị trí sai đầu tiên, nguyên nhân sai và hướng tự sửa. "
        "Giữ nguyên tinh thần trung thực học thuật."
    ),
}

_FULL_SOLUTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"giải chi tiết"),
    re.compile(r"giai chi tiet"),
    re.compile(r"lời giải đầy đủ"),
    re.compile(r"loi giai day du"),
    re.compile(r"cho đáp án luôn"),
    re.compile(r"cho dap an luon"),
    re.compile(r"cho đáp án"),
    re.compile(r"cho dap an"),
    re.compile(r"đáp án chi tiết"),
    re.compile(r"giải luôn"),
    re.compile(r"giải giúp mình luôn"),
    re.compile(r"giải hết"),
    re.compile(r"\bfull solution\b"),
    re.compile(r"\bworked example\b"),
)

_HINT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"gợi ý"),
    re.compile(r"goi y"),
    re.compile(r"\bhint\b"),
    re.compile(r"chỉ dẫn"),
    re.compile(r"chi dan"),
    re.compile(r"mớm ý"),
)

_ERROR_CORRECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sai ở đâu"),
    re.compile(r"sai o dau"),
    re.compile(r"đúng chưa"),
    re.compile(r"dung chua"),
    re.compile(r"đúng không"),
    re.compile(r"dung khong"),
    re.compile(r"kiểm tra giúp"),
    re.compile(r"kiem tra giup"),
    re.compile(r"chấm giúp"),
    re.compile(r"sửa bài"),
    re.compile(r"sua bai"),
    re.compile(r"lỗi ở đâu"),
    re.compile(r"\bcheck giúp\b"),
)

_SOCRATIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsocratic\b"),
    re.compile(r"hỏi từng bước"),
    re.compile(r"hoi tung buoc"),
    re.compile(r"dẫn dắt từng bước"),
    re.compile(r"đặt câu hỏi"),
    re.compile(r"tự tìm ra"),
)

_GUIDED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"dạy mình"),
    re.compile(r"day minh"),
    re.compile(r"gợi mở"),
    re.compile(r"goi mo"),
    re.compile(r"kèm mình"),
    re.compile(r"\bguided\b"),
)

_PRACTICE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"bài tập"),
    re.compile(r"bai tap"),
    re.compile(r"luyện tập"),
    re.compile(r"luyen tap"),
    re.compile(r"cho bài"),
    re.compile(r"cho bai"),
    re.compile(r"đề luyện"),
    re.compile(r"\bpractice\b"),
    re.compile(r"\bquiz\b"),
)

_REVIEW_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ôn tập"),
    re.compile(r"on tap"),
    re.compile(r"ôn bài"),
    re.compile(r"nhắc lại"),
    re.compile(r"nhac lai"),
    re.compile(r"\breview\b"),
    re.compile(r"củng cố"),
)


_NEGATION_PREFIX_RE = re.compile(
    r"(?:^|\b)(?:đừng|dung|không|khong|chưa|chua)(?:\s+\w+){0,2}\s*$"
)


def _normalize_prompt(prompt: str) -> str:
    """Lowercase and collapse whitespace for deterministic pattern matching."""
    return " ".join(prompt.lower().split())


def _matches_any(
    text: str,
    patterns: tuple[re.Pattern[str], ...],
    *,
    skip_negated: bool = False,
) -> bool:
    for pattern in patterns:
        for match in pattern.finditer(text):
            if skip_negated:
                clause_prefix = re.split(r"[,.;!?]", text[: match.start()])[-1]
                if _NEGATION_PREFIX_RE.search(clause_prefix):
                    continue
            return True
    return False


def detect_teaching_mode(
    prompt: str,
    *,
    has_pending_prompt: bool = False,
    has_selection: bool = False,
) -> TeachingMode:
    """Infer the most appropriate teaching mode from a student prompt."""
    normalized = _normalize_prompt(prompt)
    if not normalized:
        if has_selection and has_pending_prompt:
            return TeachingMode.ERROR_CORRECTION
        return TeachingMode.EXPLAIN

    if _matches_any(normalized, _FULL_SOLUTION_PATTERNS, skip_negated=True):
        return TeachingMode.WORKED_EXAMPLE
    if _matches_any(normalized, _HINT_PATTERNS):
        return TeachingMode.HINT
    if _matches_any(normalized, _ERROR_CORRECTION_PATTERNS):
        return TeachingMode.ERROR_CORRECTION
    if _matches_any(normalized, _SOCRATIC_PATTERNS):
        return TeachingMode.SOCRATIC
    if _matches_any(normalized, _GUIDED_PATTERNS):
        return TeachingMode.GUIDED_DISCOVERY
    if _matches_any(normalized, _PRACTICE_PATTERNS):
        return TeachingMode.PRACTICE
    if _matches_any(normalized, _REVIEW_PATTERNS):
        return TeachingMode.REVIEW

    return TeachingMode.EXPLAIN


@dataclass
class TeachingContext:
    """Structured pedagogical state for a tutoring turn."""

    learning_objective: str = ""
    current_step: str = ""
    relevant_element_ids: list[str] = field(default_factory=list)
    pending_question: str = ""
    student_attempts: list[dict[str, Any]] = field(default_factory=list)
    hint_level: int = 0
    explained_concepts: list[str] = field(default_factory=list)
    mode: TeachingMode = TeachingMode.EXPLAIN
    allow_full_solution: bool = False

    def __post_init__(self) -> None:
        if not 0 <= self.hint_level <= HintLevel.DETAILED:
            msg = f"hint_level must be between 0 and {HintLevel.DETAILED}, got {self.hint_level}"
            raise ValueError(msg)


class TeachingController:
    """Lightweight deterministic controller for tutoring policy and directives."""

    def is_explicit_full_solution_request(self, user_prompt: str) -> bool:
        """Return True when the student explicitly requests a complete solution."""
        return _matches_any(
            _normalize_prompt(user_prompt),
            _FULL_SOLUTION_PATTERNS,
            skip_negated=True,
        )

    def next_hint_level(self, ctx: TeachingContext) -> int:
        """Compute the next hint level on the 1-4 ladder without mutating ctx."""
        return min(max(ctx.hint_level, 0) + 1, int(HintLevel.DETAILED))

    def should_withhold_answer(self, ctx: TeachingContext, user_prompt: str) -> bool:
        """Return True when the tutor should avoid revealing the final answer yet."""
        if ctx.allow_full_solution:
            return False
        if self.is_explicit_full_solution_request(user_prompt):
            return False
        if ctx.hint_level >= HintLevel.DETAILED:
            return False
        return ctx.mode in _WITHHOLDING_MODES

    def record_attempt(
        self,
        ctx: TeachingContext,
        student_response: str,
        *,
        is_correct: bool | None = None,
    ) -> TeachingContext:
        """Return an updated TeachingContext with the recorded student attempt."""
        entry: dict[str, Any] = {
            "attempt_number": len(ctx.student_attempts) + 1,
            "response": student_response.strip(),
            "is_correct": is_correct,
            "hint_level": ctx.hint_level,
        }
        return replace(
            ctx,
            relevant_element_ids=list(ctx.relevant_element_ids),
            explained_concepts=list(ctx.explained_concepts),
            student_attempts=[*ctx.student_attempts, entry],
        )

    def build_pedagogy_directive(self, ctx: TeachingContext) -> str:
        """Build a concise Vietnamese pedagogical directive for the agent runtime."""
        lines: list[str] = [
            f"[CHẾ ĐỘ GIẢNG DẠY] {ctx.mode.value} ({_MODE_LABELS[ctx.mode]})",
            f"Nguyên tắc: {_MODE_RULES[ctx.mode]}",
        ]

        if ctx.learning_objective.strip():
            lines.append(f"Mục tiêu: {ctx.learning_objective.strip()}")
        if ctx.current_step.strip():
            lines.append(f"Bước hiện tại: {ctx.current_step.strip()}")
        if ctx.pending_question.strip():
            lines.append(f"Câu hỏi đang chờ: {ctx.pending_question.strip()}")

        if ctx.hint_level >= HintLevel.CONCEPTUAL:
            level = HintLevel(ctx.hint_level)
            lines.append(f"Mức gợi ý: {int(level)}/4 ({HINT_LEVEL_LABELS[level]})")

        if ctx.mode in _WITHHOLDING_MODES:
            withhold = not ctx.allow_full_solution and ctx.hint_level < HintLevel.DETAILED
            if withhold:
                lines.append("Chính sách đáp án: GIỮ LẠI đáp án cuối, ưu tiên gợi ý từng bước.")
            else:
                lines.append("Chính sách đáp án: ĐƯỢC PHÉP trình bày lời giải đầy đủ.")
        elif ctx.allow_full_solution:
            lines.append("Chính sách đáp án: ĐƯỢC PHÉP trình bày lời giải đầy đủ.")

        if ctx.student_attempts:
            last = ctx.student_attempts[-1]
            status_map = {True: "đúng", False: "chưa đúng", None: "chưa chấm"}
            status = status_map.get(last.get("is_correct"), "chưa chấm")
            lines.append(f"Số lượt thử: {len(ctx.student_attempts)} (lượt gần nhất: {status})")

        if ctx.explained_concepts:
            lines.append(f"Khái niệm đã giải thích: {', '.join(ctx.explained_concepts)}")
        if ctx.relevant_element_ids:
            lines.append(f"Phần tử bảng liên quan: {', '.join(ctx.relevant_element_ids)}")

        return "\n".join(lines)
