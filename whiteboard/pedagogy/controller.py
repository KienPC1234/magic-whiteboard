"""Deterministic teaching mode detection, hint ladder, and directive builder."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from enum import IntEnum, StrEnum
from typing import Any


class TeachingMode(StrEnum):
    """Supported pedagogical modes for a tutoring turn."""

    LIVE_LECTURE = "live_lecture"
    INTERACTIVE_DEMO = "interactive_demo"
    EXPLAIN = "explain"
    GUIDED_DISCOVERY = "guided_discovery"
    INDEPENDENT_PRACTICE = "independent_practice"
    DISCUSSION = "discussion"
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

_HINT_LEVEL_PROMPTS: dict[HintLevel, str] = {
    HintLevel.CONCEPTUAL: "concept or intuition",
    HintLevel.FORMULA: "relevant formula or theorem",
    HintLevel.PARTIAL_STEP: "first-step hint",
    HintLevel.DETAILED: "detailed explanation",
}

_WITHHOLDING_MODES: frozenset[TeachingMode] = frozenset(
    {
        TeachingMode.SOCRATIC,
        TeachingMode.GUIDED_DISCOVERY,
        TeachingMode.INDEPENDENT_PRACTICE,
        TeachingMode.PRACTICE,
        TeachingMode.HINT,
    }
)

_MODE_LABELS: dict[TeachingMode, str] = {
    TeachingMode.LIVE_LECTURE: "autonomous live lecture",
    TeachingMode.INTERACTIVE_DEMO: "interactive simulation demo",
    TeachingMode.EXPLAIN: "direct explanation",
    TeachingMode.GUIDED_DISCOVERY: "guided discovery",
    TeachingMode.INDEPENDENT_PRACTICE: "independent practice",
    TeachingMode.DISCUSSION: "contextual discussion",
    TeachingMode.SOCRATIC: "Socratic questioning",
    TeachingMode.WORKED_EXAMPLE: "worked solution",
    TeachingMode.PRACTICE: "practice",
    TeachingMode.HINT: "progressive hints",
    TeachingMode.REVIEW: "review",
    TeachingMode.ERROR_CORRECTION: "error correction",
}

_MODE_RULES: dict[TeachingMode, str] = {
    TeachingMode.LIVE_LECTURE: (
        "Teach progressively from familiar intuition to visual demonstration, formula, and worked example. "
        "Do not block with mandatory quizzes or setup questionnaires. Use optional reflection instead of ask_student."
    ),
    TeachingMode.INTERACTIVE_DEMO: (
        "Select, configure, and run a suitable interactive simulation automatically. "
        "Guide observation (Predict-Observe-Explain) without asking the student to configure parameters."
    ),
    TeachingMode.EXPLAIN: (
        "Explain briefly from intuition to definition and formula. "
        "Define unfamiliar notation as needed. Check understanding only when it serves the learner's goal."
    ),
    TeachingMode.GUIDED_DISCOVERY: (
        "Break the problem into small steps. Let the learner reason through each step. "
        "Hold back the final result initially."
    ),
    TeachingMode.INDEPENDENT_PRACTICE: (
        "Let the learner attempt the problem independently. Withhold unsolicited hints and final answers until requested."
    ),
    TeachingMode.DISCUSSION: (
        "Answer the specific 'why' or clarification question directly using the visible board and current lesson context, "
        "then preserve continuity with the active lesson."
    ),
    TeachingMode.SOCRATIC: (
        "Ask one manageable guiding question per turn. Hold back the final answer. "
        "Respond to what the learner actually says."
    ),
    TeachingMode.WORKED_EXAMPLE: (
        "Give the full solution, explain each step, verify the result, "
        "and briefly point out likely mistakes."
    ),
    TeachingMode.PRACTICE: (
        "Give a practice problem tied to the current goal. "
        "Let the learner attempt it before solving it."
    ),
    TeachingMode.HINT: (
        "Give only the current hint level on the 1 to 4 scale. "
        "Hold back the final answer while withholding is requested."
    ),
    TeachingMode.REVIEW: (
        "Use active recall before reviewing theory. "
        "Summarize the key ideas covered."
    ),
    TeachingMode.ERROR_CORRECTION: (
        "Identify correct work, locate and explain the first error, "
        "and suggest how the learner can fix it."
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
    re.compile(r"giai het"),
    re.compile(r"xem lời giải"),
    re.compile(r"xem loi giai"),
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

_LIVE_LECTURE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"dạy mình"),
    re.compile(r"day minh"),
    re.compile(r"giảng từ đầu"),
    re.compile(r"giang tu dau"),
    re.compile(r"giảng liên tục"),
    re.compile(r"giang lien tuc"),
    re.compile(r"giảng bài"),
    re.compile(r"giang bai"),
    re.compile(r"dạy chương"),
    re.compile(r"day chuong"),
)

_INTERACTIVE_DEMO_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"mô phỏng"),
    re.compile(r"mo phong"),
    re.compile(r"thí nghiệm ảo"),
    re.compile(r"thi nghiem ao"),
)

_INDEPENDENT_PRACTICE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^để mình tự làm\b"),
    re.compile(r"^de minh tu lam\b"),
    re.compile(r"tự làm không cần gợi ý"),
    re.compile(r"tu lam khong can goi y"),
)

_DISCUSSION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:khoan[, ]+)?tại sao\b"),
    re.compile(r"^(?:khoan[, ]+)?tai sao\b"),
    re.compile(r"^(?:khoan[, ]+)?vì sao\b"),
    re.compile(r"^(?:khoan[, ]+)?vi sao\b"),
)

_GUIDED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"hướng dẫn mình tự giải"),
    re.compile(r"huong dan minh tu giai"),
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

_WITHHOLD_ANSWER_RE = re.compile(
    r"\b(?:đừng|dung|không|khong|chưa|chua)\s+"
    r"(?:(?:cần|can|vội|voi|được|duoc)\s+)?"
    r"(?:(?:cho|nói|noi|tiết lộ|tiet lo)\s+(?:(?:mình|minh|em)\s+)?(?:đáp án|dap an|kết quả|ket qua|lời giải|loi giai)"
    r"|(?:giải|giai)\s+(?:hết|het|luôn|luon))\b"
    r"|\bcho\s+(?:mình|minh|em)\s+(?:thử |thu )?tự làm\b|\bcho\s+(?:mình|minh|em)\s+(?:thu )?tu lam\b"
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
    if _matches_any(normalized, _INDEPENDENT_PRACTICE_PATTERNS):
        return TeachingMode.INDEPENDENT_PRACTICE
    if _WITHHOLD_ANSWER_RE.search(normalized):
        return TeachingMode.HINT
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
    if _matches_any(normalized, _INTERACTIVE_DEMO_PATTERNS):
        return TeachingMode.INTERACTIVE_DEMO
    if _matches_any(normalized, _LIVE_LECTURE_PATTERNS):
        return TeachingMode.LIVE_LECTURE
    if _matches_any(normalized, _DISCUSSION_PATTERNS):
        return TeachingMode.DISCUSSION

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
    withhold_final_answer: bool = False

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

    def is_explicit_withhold_request(self, user_prompt: str) -> bool:
        return bool(_WITHHOLD_ANSWER_RE.search(_normalize_prompt(user_prompt)))

    def should_withhold_answer(self, ctx: TeachingContext, user_prompt: str) -> bool:
        """Return True when the tutor should avoid revealing the final answer yet.

        An explicit withhold_final_answer request persists across hint levels and
        restarts until the learner explicitly requests the full solution.
        """
        if ctx.allow_full_solution:
            return False
        if self.is_explicit_full_solution_request(user_prompt):
            return False
        if ctx.withhold_final_answer or self.is_explicit_withhold_request(user_prompt):
            return True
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
        """Build a concise pedagogical directive for the agent runtime."""
        lines: list[str] = [
            f"[TEACHING MODE] {ctx.mode.value} ({_MODE_LABELS[ctx.mode]})",
            f"Method: {_MODE_RULES[ctx.mode]}",
        ]

        if ctx.learning_objective.strip():
            lines.append(f"Goal: {ctx.learning_objective.strip()}")
        if ctx.current_step.strip():
            lines.append(f"Current step: {ctx.current_step.strip()}")
        if ctx.pending_question.strip():
            lines.append(f"Pending question: {ctx.pending_question.strip()}")

        if ctx.hint_level >= HintLevel.CONCEPTUAL:
            level = HintLevel(ctx.hint_level)
            lines.append(f"Hint level: {int(level)}/4 ({_HINT_LEVEL_PROMPTS[level]})")

        if ctx.mode in _WITHHOLDING_MODES:
            withhold = not ctx.allow_full_solution and (ctx.withhold_final_answer or ctx.hint_level < HintLevel.DETAILED)
            if withhold:
                lines.append("Answer policy: Withhold the final answer and offer step-by-step hints.")
            else:
                lines.append("Answer policy: The full solution is allowed.")
        elif ctx.allow_full_solution:
            lines.append("Answer policy: The full solution is allowed.")

        if ctx.student_attempts:
            last = ctx.student_attempts[-1]
            status_map = {True: "correct", False: "incorrect", None: "not graded"}
            status = status_map.get(last.get("is_correct"), "not graded")
            lines.append(f"Attempts: {len(ctx.student_attempts)} (latest: {status})")

        if ctx.explained_concepts:
            lines.append(f"Concepts covered: {', '.join(ctx.explained_concepts)}")
        if ctx.relevant_element_ids:
            lines.append(f"Related board elements: {', '.join(ctx.relevant_element_ids)}")

        return "\n".join(lines)
