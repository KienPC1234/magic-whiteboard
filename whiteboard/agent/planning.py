"""Track verifiable deliverables, quantities, PDF coverage, and bounded recovery."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from whiteboard.pedagogy.intent import (
    TeachingIntent,
    infer_teaching_intent,
    is_simulation_edit,
    normalize_vietnamese,
)

GRAPH_TOOLS = frozenset({"add_simulation", "add_plot", "add_python_figure"})
EDIT_TOOLS = frozenset({"set_simulation_params", "update_element"})
RENDER_CHECK = "kiểm tra hiển thị các phần tử đã lưu"
PDF_READING = "đọc đủ các trang PDF được yêu cầu"

_VI_NUMBERS: dict[str, int] = {
    "mot": 1,
    "hai": 2,
    "ba": 3,
    "bon": 4,
    "tu": 4,
    "nam": 5,
    "sau": 6,
    "bay": 7,
    "tam": 8,
    "chin": 9,
    "muoi": 10,
}
_NUM_TOKEN = r"(?:\d{1,2}|mot|hai|ba|bon|tu|nam|sau|bay|tam|chin|muoi)"

_MIN_PREFIX = re.compile(r"\b(?:it nhat|toi thieu)\s+$")
_APPROX_PREFIX = re.compile(r"\b(?:khoang|tam|chừng|chung)\s+$")
_VAGUE_PREFIX = re.compile(r"\b(?:mot vai|vai|may|nhieu)\s+$")

_DEFAULT_VAGUE_COUNTS: dict[str, int] = {
    "exercise": 3,
    "worked_example": 2,
    "graph": 1,
    "simulation": 1,
}


def merge_intervals(intervals: list[list[int]] | list[tuple[int, int]]) -> list[list[int]]:
    """Merge overlapping or adjacent half-open [start, end) character intervals."""
    valid = sorted((int(s), int(e)) for s, e in intervals if int(e) > int(s) and int(s) >= 0)
    if not valid:
        return []
    merged: list[list[int]] = [[valid[0][0], valid[0][1]]]
    for start, end in valid[1:]:
        if start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def intervals_cover_length(intervals: list[list[int]], total_length: int) -> bool:
    """Return True when merged [start, end) intervals cover [0, total_length)."""
    if total_length <= 0:
        return True
    merged = merge_intervals(intervals)
    return bool(merged) and merged[0][0] == 0 and merged[0][1] >= total_length


def first_missing_offset(intervals: list[list[int]], total_length: int) -> int | None:
    """Return the first uncovered character offset in [0, total_length), or None."""
    if total_length <= 0:
        return None
    merged = merge_intervals(intervals)
    cursor = 0
    for start, end in merged:
        if start > cursor:
            return cursor
        cursor = max(cursor, end)
        if cursor >= total_length:
            return None
    return cursor if cursor < total_length else None


def _parse_count_token(token: str) -> int | None:
    tok = token.strip()
    if tok.isdigit():
        val = int(tok)
        return val if 1 <= val <= 30 else None
    return _VI_NUMBERS.get(tok)


def _strip_math_and_refs(normalized: str) -> str:
    """Remove page/chapter references and inline equations so domain numbers are ignored."""
    text = re.sub(r"\b(?:chuong|muc|phan|bai)\s+\d{1,4}\b", " ", normalized)
    text = re.sub(r"\btrang\s+\d{1,5}(?:\s*(?:den|toi|[-–])\s*(?:trang\s+)?\d{1,5})?\b", " ", text)
    math_rhs = r"[0-9a-z+\-*/^().]+(?:\s*[+\-*/]\s*[0-9a-z+\-*/^().]+)*"
    text = re.sub(rf"\b[a-z]\s*\(\s*x\s*\)\s*=\s*{math_rhs}", " ", text)
    text = re.sub(rf"\b[yx]\s*=\s*{math_rhs}", " ", text)
    return " ".join(text.split())


def extract_quantity_for_noun(
    normalized: str,
    noun_pattern: str,
    *,
    default_vague: int = 2,
    default_missing: int = 1,
) -> tuple[int, str] | None:
    """Extract (count, mode) for a Vietnamese deliverable noun, avoiding domain numbers.

    Returns None when the noun is not requested in the prompt.
    """
    cleaned = _strip_math_and_refs(normalized)
    noun_re = re.compile(rf"\b(?:{noun_pattern})\b")
    matches = list(noun_re.finditer(cleaned))
    if not matches:
        return None

    for match in matches:
        prefix = cleaned[max(0, match.start() - 36) : match.start()]
        # Skip negated nouns like "đừng cho bài tập" or "bỏ phần chứng minh".
        if re.search(r"\b(?:dung|khong|bo|khong can)\s+(?:\w+\s+){0,2}$", prefix):
            continue
        # Handle "mỗi loại hai bài"
        each_match = re.search(rf"\bmoi loai\s+({_NUM_TOKEN})\s*$", prefix)
        if each_match:
            val = _parse_count_token(each_match.group(1))
            if val:
                return val, "exact"
        # Handle "ít nhất N", "tối thiểu N", "khoảng N"
        num_match = re.search(rf"({_NUM_TOKEN})\s*$", prefix)
        if num_match:
            val = _parse_count_token(num_match.group(1))
            if val:
                before_num = prefix[: num_match.start()]
                if _MIN_PREFIX.search(before_num):
                    return val, "minimum"
                if _APPROX_PREFIX.search(before_num):
                    return val, "approximate"
                return val, "exact"
        if _VAGUE_PREFIX.search(prefix):
            return default_vague, "vague"
        return default_missing, "exact"
    return None


def extract_requested_expressions(raw_prompt: str) -> tuple[str, ...]:
    """Extract simple explicit function expressions like y=x², f(x)=3x+2."""
    pattern = re.compile(
        r"\b(?:[yY]|[fFgGhH]\s*\(\s*[xX]\s*\))\s*=\s*"
        r"([0-9a-zA-Z+\-*/^²³√().]+(?:\s*[+\-*/]\s*[0-9a-zA-Z+\-*/^²³√().]+)*)"
    )
    results: list[str] = []
    for match in pattern.finditer(raw_prompt):
        expr = match.group(1).strip(" ,.;:!?")
        if expr and expr not in results:
            results.append(expr)
    return tuple(results[:8])


def _normalize_expr(expr: str) -> str:
    cleaned = (
        str(expr or "")
        .replace("²", "^2")
        .replace("³", "^3")
        .replace("**", "^")
        .replace(" ", "")
        .lower()
    )
    return re.sub(r"^(?:y|[fgh]\(x\))=", "", cleaned)


def is_plan_adaptation(prompt: str) -> bool:
    """Return True when a follow-up modifies quantity or constraints of an active partial task."""
    normalized = normalize_vietnamese(prompt)
    return bool(
        re.search(
            r"\b(?:thoi chi can|chi can|giam xuong|rut gon con|bo phan chung minh|khong can chung minh|"
            r"dung dua dap an|khong can dap an|giai day du luon|cho dap an luon)\b",
            normalized,
        )
    )


def _extract_curve_expressions(result: dict[str, Any]) -> tuple[str, ...]:
    curves: list[str] = []
    raw_curves = result.get("curves") or result.get("expressions")
    if isinstance(raw_curves, list):
        for item in raw_curves:
            if isinstance(item, str) and item.strip():
                curves.append(item.strip())
            elif isinstance(item, dict) and isinstance(item.get("fn"), str):
                curves.append(item["fn"].strip())
    params = result.get("params")
    if isinstance(params, dict):
        for key in ("data", "curves"):
            entries = params.get(key)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict) and isinstance(entry.get("fn"), str):
                        curves.append(entry["fn"].strip())
    return tuple(dict.fromkeys(curves))


def _withhold_answers_requested(normalized: str) -> bool:
    return bool(
        re.search(
            r"\b(?:dung|khong|chua)\s+(?:can\s+|voi\s+)?(?:dua|cho|noi|tiet lo|giai)\s*(?:minh\s+|em\s+)?(?:dap an|ket qua|loi giai|het)\b"
            r"|\bgoi y thoi\b|\btu luyen\b",
            normalized,
        )
    )


def _difficulty_progression_requested(normalized: str) -> bool:
    return bool(re.search(r"\b(?:tu de den kho|tang dan do kho|tu co ban den nang cao)\b", normalized))


def _is_same_axes_request(normalized: str) -> bool:
    return bool(re.search(r"\b(?:tren cung|cung mot|chung mot)\s+(?:he truc|do thi|mat phang)\b", normalized))


def _is_separate_graphs_request(normalized: str) -> bool:
    return bool(re.search(r"\b(?:rieng biet|tach rieng|moi do thi mot hinh)\b", normalized))


@dataclass(frozen=True)
class ToolObservation:
    executed: bool
    persisted: bool | None
    rendered: bool | None
    render_status: str | None
    element_ids: tuple[str, ...]
    revision: int | None = None
    error_code: str | None = None
    error: str | None = None
    curves: tuple[str, ...] = ()

    @classmethod
    def from_result(cls, result: dict[str, Any]) -> ToolObservation:
        ids = result.get("elementIds") or ([result["elementId"]] if result.get("elementId") else [])
        return cls(
            bool(result.get("ok", "error" not in result)),
            result.get("persisted"),
            result.get("rendered"),
            result.get("renderStatus"),
            tuple(ids),
            result.get("revision"),
            result.get("errorCode"),
            result.get("error"),
            _extract_curve_expressions(result),
        )


@dataclass
class TaskStep:
    objective: str
    tools: frozenset[str]
    evidence: dict[str, ToolObservation] = field(default_factory=dict)
    completed: bool = False
    pages: set[int] = field(default_factory=set)
    page_range: tuple[int, int] | None = None
    targets: frozenset[str] = frozenset()
    requirement_id: str = ""
    kind: str = "generic"
    required: bool = True
    expected_count: int = 1
    quantity_mode: str = "exact"
    expected_expressions: tuple[str, ...] = ()
    reveal_answers: bool | None = None
    difficulty_progression: bool = False
    completed_ids: set[str] = field(default_factory=set)
    page_coverage: dict[int, list[list[int]]] = field(default_factory=dict)
    page_lengths: dict[int, int] = field(default_factory=dict)
    page_unreadable: set[int] = field(default_factory=set)
    document_id: str | None = None
    text_completed_count: int = 0
    replaced_ids: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        if self.kind == "generic":
            if self.page_range is not None or self.tools == {"search_documents"}:
                self.kind = "pdf_reading"
            elif self.tools == {"create_exercise"}:
                self.kind = "exercise"
            elif self.tools == EDIT_TOOLS:
                self.kind = "edit"
            elif self.tools & GRAPH_TOOLS:
                self.kind = "graph"
        if not self.requirement_id:
            self.requirement_id = f"req_{self.kind}_{abs(hash(self.objective)) % 100000}"

    def observe(self, tool: str, outcome: ToolObservation) -> None:
        if tool not in self.tools and tool not in EDIT_TOOLS:
            return
        for element_id in outcome.element_ids if outcome.persisted and outcome.rendered is not None else ():
            if self.targets and element_id not in self.targets:
                continue
            if tool in self.tools or element_id in self.evidence:
                self.evidence[element_id] = outcome
                if outcome.rendered is True:
                    self.completed_ids.add(element_id)
                elif outcome.rendered is False and outcome.render_status in {"failed", "timeout", "stale_revision"}:
                    self.completed_ids.discard(element_id)

    def record_page_chunk(
        self,
        page_number: int,
        *,
        offset: int | None = None,
        end_offset: int | None = None,
        total_length: int | None = None,
        truncated: bool = False,
        complete: bool | None = None,
        text_available: bool = True,
    ) -> None:
        if not text_available:
            self.page_unreadable.add(page_number)
            return
        self.page_unreadable.discard(page_number)
        if isinstance(total_length, int) and total_length >= 0:
            self.page_lengths[page_number] = max(self.page_lengths.get(page_number, 0), total_length)
        if isinstance(offset, int) and isinstance(end_offset, int) and end_offset >= offset and offset >= 0:
            existing = self.page_coverage.get(page_number, [])
            existing.append([offset, end_offset])
            merged = merge_intervals(existing)
            self.page_coverage[page_number] = merged
            known_total = self.page_lengths.get(page_number)
            if known_total is not None and intervals_cover_length(merged, known_total) or complete is True and not truncated:
                self.pages.add(page_number)
            else:
                self.pages.discard(page_number)
            return
        if complete is False or truncated:
            self.pages.discard(page_number)
        else:
            self.pages.add(page_number)

    def is_page_complete(self, page_number: int) -> bool:
        if page_number in self.page_unreadable:
            # Scanned/empty-text page has been checked; do not loop forever on search_documents.
            return True
        if page_number not in self.pages:
            return False
        total = self.page_lengths.get(page_number)
        if total is not None and page_number in self.page_coverage:
            return intervals_cover_length(self.page_coverage[page_number], total)
        return True

    def next_offset_for_page(self, page_number: int) -> int | None:
        total = self.page_lengths.get(page_number)
        if total is None:
            return None
        return first_missing_offset(self.page_coverage.get(page_number, []), total)

    @property
    def has_visual_failure(self) -> bool:
        return any(
            item.persisted and item.render_status in {"failed", "timeout", "stale_revision"}
            for item in self.evidence.values()
        )

    @property
    def rendered_curves(self) -> set[str]:
        curves: set[str] = set()
        for item in self.evidence.values():
            if item.rendered is True:
                curves.update(_normalize_expr(c) for c in item.curves)
        return curves

    @property
    def missing_expressions(self) -> tuple[str, ...]:
        if not self.expected_expressions:
            return ()
        rendered = self.rendered_curves
        if not rendered:
            # If the tool returned no curve metadata, do not falsely reject when rendered count passes
            return ()
        return tuple(expr for expr in self.expected_expressions if _normalize_expr(expr) not in rendered)

    @property
    def completed_count(self) -> int:
        if self.page_range is not None:
            first, last = self.page_range
            return sum(1 for page in range(first, last + 1) if self.is_page_complete(page))
        if self.kind == "exercise" or self.tools == {"create_exercise"}:
            if self.completed_ids:
                return len(self.completed_ids)
            return self.expected_count if self.completed else 0
        if self.kind in {"graph", "simulation", "edit"} or (self.tools & (GRAPH_TOOLS | EDIT_TOOLS)):
            rendered_ids = {eid for eid, item in self.evidence.items() if item.rendered is True}
            if rendered_ids:
                return len(rendered_ids)
            return 1 if self.completed and not self.evidence else 0
        return max(self.text_completed_count, len(self.completed_ids), 1 if self.completed else 0)

    @property
    def remaining_count(self) -> int:
        if self.page_range is not None:
            first, last = self.page_range
            return max(0, (last - first + 1) - self.completed_count)
        return max(0, self.expected_count - self.completed_count)

    @property
    def verified(self) -> bool:
        if not self.required:
            return True
        if self.page_range is not None:
            first, last = self.page_range
            return all(self.is_page_complete(page) for page in range(first, last + 1))
        if self.kind == "exercise" or self.tools == {"create_exercise"}:
            return self.completed_count >= self.expected_count
        if self.kind in {"graph", "simulation", "edit"} or (self.tools & (GRAPH_TOOLS | EDIT_TOOLS)):
            if self.has_visual_failure:
                return False
            if self.completed and not self.evidence:
                return True
            if self.completed_count < self.expected_count:
                return False
            return not self.missing_expressions
        return self.completed or self.completed_count >= self.expected_count

    @property
    def status(self) -> str:
        if self.verified:
            return "COMPLETED"
        if self.has_visual_failure and self.completed_count == 0:
            return "FAILED"
        if self.completed_count > 0:
            return "PARTIAL"
        if self.evidence:
            return "UNVERIFIED"
        return "PENDING"

    def to_progress_dict(self) -> dict[str, Any]:
        expected = (
            self.page_range[1] - self.page_range[0] + 1
            if self.page_range is not None
            else self.expected_count
        )
        return {
            "requirementId": self.requirement_id,
            "kind": self.kind,
            "objective": self.objective,
            "required": self.required,
            "expectedCount": expected,
            "completedCount": self.completed_count,
            "remainingCount": self.remaining_count,
            "quantityMode": self.quantity_mode,
            "verified": self.verified,
            "status": self.status,
            **({"revealAnswers": self.reveal_answers} if self.reveal_answers is not None else {}),
            **({"difficultyProgression": True} if self.difficulty_progression else {}),
        }


def _extract_graph_requirement(
    raw_prompt: str,
    normalized: str,
    intent: TeachingIntent,
) -> tuple[int, str, tuple[str, ...]] | None:
    if re.match(r"^(?:luyen|tap|minh muon tu)\b", normalized):
        return None
    has_graph_request = bool(
        re.search(
            r"\b(?:tao|ve|co|kem|bang|them|cho)\b.{0,24}\b(?:do thi|mo phong|bieu do)\b|^ve\s+(?:[yx]\s*=|f\s*\()",
            normalized,
        )
    )
    if not (
        intent in {
            TeachingIntent.NEW_TOPIC,
            TeachingIntent.FULL_LESSON,
            TeachingIntent.VISUALIZE,
            TeachingIntent.PRACTICE,
            TeachingIntent.WORKED_EXAMPLE,
            TeachingIntent.SOLVE_PROBLEM,
            TeachingIntent.AMBIGUOUS,
        }
        and has_graph_request
    ):
        return None

    exprs = extract_requested_expressions(raw_prompt)
    qty = extract_quantity_for_noun(normalized, r"do thi|mo phong|bieu do", default_vague=2, default_missing=1)
    if _is_same_axes_request(normalized):
        return 1, "exact", exprs
    if qty is not None and qty[0] > 1:
        return qty[0], qty[1], exprs
    # Detect explicit multiple separate draw verbs: "vẽ đồ thị y=x² và vẽ đồ thị y=x³"
    draw_verbs = len(re.findall(r"\bve\s+(?:do thi|bieu do|ham)\b", normalized))
    if draw_verbs > 1 or (_is_separate_graphs_request(normalized) and len(exprs) > 1):
        return max(draw_verbs, len(exprs) if _is_separate_graphs_request(normalized) else 1), "exact", exprs
    if len(exprs) >= 2 and re.search(r"\b(?:va|cung)\b", normalized) and not _is_separate_graphs_request(normalized):
        # Multiple requested curves on one plot unless separated explicitly
        return 1, "exact", exprs
    return 1, "exact", exprs


_EXAMPLE_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?:#{1,4}\s*)?(?:\*{1,2})?(?:\d+[.)]\s*)?"
    r"(?:vi du(?:\s+(?:mau|thuc te))?|example)"
    r"(?:\s*(?:\d+|mot|hai|ba|bon|nam))?"
    r"(?:\s+(?:ve|cho)\b[^\n:]{0,40})?"
    r"\s*(?:[:.\-–—]|\*{1,2}|\n)",
    re.IGNORECASE,
)
_FUTURE_ANNOUNCEMENT_RE = re.compile(
    r"\b(?:se giai thich sau|se trinh bay sau|lat nua|o phan sau|de sau|will explain later|coming next)\b"
)
_SUBSTANTIVE_WORKED_SIGNAL_RE = re.compile(
    r"(?:=|=>|->|≈|\b(?:ta co|suy ra|ap dung|thay\s+\w+|buoc\s+\d+|ket qua|vay\b|do do|dap so|kiem tra|chung minh|output|return)\b)"
)


def count_substantive_worked_examples(text: str) -> int:
    """Count distinct, substantive worked examples while rejecting bare headings, filler, and announcements."""
    if not text or len(text.strip()) < 30:
        return 0
    # Preserve newlines when normalizing so line-start example headings are accurately detected
    lines = [normalize_vietnamese(line) for line in text.splitlines()]
    normalized = "\n".join(lines)
    matches = list(_EXAMPLE_HEADING_RE.finditer(normalized))
    if not matches:
        return 0

    seen_fingerprints: set[str] = set()
    valid = 0
    for idx, match in enumerate(matches):
        body_start = match.end()
        body_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(normalized)
        body = normalized[body_start:body_end].strip(" .:-–—*\n")
        if len(body) < 30:
            continue
        if _FUTURE_ANNOUNCEMENT_RE.search(body):
            continue
        if not _SUBSTANTIVE_WORKED_SIGNAL_RE.search(body):
            continue
        fingerprint = re.sub(r"[^a-z0-9=+-]", "", body)[:120]
        if len(fingerprint) < 16 or fingerprint in seen_fingerprints:
            continue
        seen_fingerprints.add(fingerprint)
        valid += 1
    return valid


def _is_chat_only_request(normalized: str) -> bool:
    return bool(re.search(r"\b(?:trong chat|ngay tai day|chi tra loi chu)\b", normalized))


@dataclass
class TaskPlan:
    steps: list[TaskStep]
    recovery_rounds: int = 0
    failures: dict[tuple[str, str], int] = field(default_factory=dict)
    visual_failures: dict[str, ToolObservation] = field(default_factory=dict)
    uncertain_mutation: bool = False
    goal: str = ""
    workflow: str = ""
    constraints: dict[str, Any] = field(default_factory=dict)
    recovery_history: list[dict[str, Any]] = field(default_factory=list)
    max_recovery_rounds: int = 3
    _last_progress_signature: tuple[Any, ...] | None = None
    no_progress_rounds: int = 0

    @classmethod
    def for_turn(cls, prompt: str, context: dict[str, Any], intent: TeachingIntent) -> TaskPlan:
        raw_goal = str(context.get("originalGoal") or prompt)
        normalized = normalize_vietnamese(raw_goal)
        effective_intent = (
            infer_teaching_intent(normalized, {"lessonWorkspace": context.get("lessonWorkspace")})
            if context.get("originalGoal")
            else intent
        )
        steps: list[TaskStep] = []
        constraints: dict[str, Any] = {}
        withhold = _withhold_answers_requested(normalized) or bool(context.get("withholdFinalAnswer"))
        if withhold:
            constraints["withholdAnswers"] = True
        if re.search(r"\bgiu nguyen\b", normalized):
            constraints["preserveExisting"] = True
        if re.search(r"\bgoi y thoi\b|\bchi goi y\b", normalized):
            constraints["hintOnly"] = True

        # 1. Edit vs graph/simulation deliverable
        if is_simulation_edit(normalized, context):
            steps.append(
                TaskStep(
                    "cập nhật đồ thị hoặc mô phỏng đang có",
                    EDIT_TOOLS,
                    targets=frozenset(context.get("selectedIds") or ()),
                    requirement_id="edit_target",
                    kind="edit",
                )
            )
        elif graph_req := _extract_graph_requirement(raw_goal, normalized, effective_intent):
            count, mode, exprs = graph_req
            steps.append(
                TaskStep(
                    "hiển thị đồ thị hoặc mô phỏng",
                    GRAPH_TOOLS,
                    requirement_id="visual_graph",
                    kind="graph",
                    expected_count=count,
                    quantity_mode=mode,
                    expected_expressions=exprs,
                )
            )

        # 2. Worked example deliverable (tracked when explicitly requested in lesson/multi-part turns)
        example_qty = extract_quantity_for_noun(normalized, r"vi du(?: mau| thuc te)?", default_vague=2, default_missing=1)
        if example_qty is not None and (
            effective_intent in {TeachingIntent.NEW_TOPIC, TeachingIntent.FULL_LESSON, TeachingIntent.VISUALIZE, TeachingIntent.WORKED_EXAMPLE}
            or example_qty[0] > 1
        ):
            steps.append(
                TaskStep(
                    "trình bày ví dụ mẫu",
                    frozenset(),
                    requirement_id="worked_example",
                    kind="worked_example",
                    expected_count=example_qty[0],
                    quantity_mode=example_qty[1],
                    difficulty_progression=_difficulty_progression_requested(normalized),
                )
            )

        # 3. Exercise deliverable (quantity-aware)
        exercise_qty = extract_quantity_for_noun(
            normalized,
            r"bai tap|bai tu luyen|cau hoi luyen tap|cau hoi on tap|cau hoi|bai thu",
            default_vague=_DEFAULT_VAGUE_COUNTS["exercise"],
            default_missing=1,
        )
        should_track_exercise = (
            effective_intent == TeachingIntent.PRACTICE
            or (
                exercise_qty is not None
                and effective_intent in {
                    TeachingIntent.NEW_TOPIC,
                    TeachingIntent.FULL_LESSON,
                    TeachingIntent.VISUALIZE,
                    TeachingIntent.AMBIGUOUS,
                }
            )
        )
        if (
            should_track_exercise
            and not _is_chat_only_request(normalized)
            and effective_intent != TeachingIntent.PRACTICE
            and not re.search(r"\b(?:bai tap|bai tu luyen|cau hoi luyen tap|cau hoi on tap|bai thu)\b", normalized)
            and (exercise_qty is None or exercise_qty[0] <= 1)
        ):
            should_track_exercise = False
        if should_track_exercise and not _is_chat_only_request(normalized):
            count, mode = exercise_qty or (1, "exact")
            steps.append(
                TaskStep(
                    "tạo bài tập",
                    frozenset({"create_exercise"}),
                    requirement_id="exercise",
                    kind="exercise",
                    expected_count=count,
                    quantity_mode=mode,
                    reveal_answers=False if withhold else None,
                )
            )

        # 4. Document reading deliverable
        if scope := context.get("documentScope"):
            first, last = scope.get("pageStart"), scope.get("pageEnd")
            if type(first) is int and type(last) is int and 1 <= first <= last <= 99_999:
                steps.append(
                    TaskStep(
                        PDF_READING,
                        frozenset({"search_documents"}),
                        page_range=(first, last),
                        requirement_id="pdf_reading",
                        kind="pdf_reading",
                        document_id=str(context.get("documentId") or "") or None,
                    )
                )

        # Restore persisted checkpoint evidence
        saved = context.get("taskEvidence") or {}
        for step in steps:
            previous = saved.get(step.objective, {})
            if step.kind == "exercise":
                saved_ids = previous.get("completedIds") or ()
                step.completed_ids.update(str(i) for i in saved_ids if i)
                step.completed = (
                    previous.get("completed") is True
                    and (len(step.completed_ids) >= step.expected_count or not saved_ids)
                )
            elif step.kind == "worked_example":
                step.text_completed_count = int(previous.get("completedCount") or 0)
                step.completed = previous.get("completed") is True
            if step.page_range and previous.get("documentId") and step.document_id and previous.get("documentId") != step.document_id:
                # Different PDF with overlapping page numbers: do not reuse prior coverage.
                previous = {}
            elif step.page_range and not step.document_id and previous.get("documentId"):
                step.document_id = str(previous["documentId"])
            step.pages.update(previous.get("pages") or ())
            if isinstance(previous.get("pageCoverage"), dict):
                for page_key, spans in previous["pageCoverage"].items():
                    try:
                        pnum = int(page_key)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(spans, list):
                        step.page_coverage[pnum] = merge_intervals(spans)
            if isinstance(previous.get("pageLengths"), dict):
                for page_key, total in previous["pageLengths"].items():
                    try:
                        pnum = int(page_key)
                    except (TypeError, ValueError):
                        continue
                    if type(total) is int and total >= 0:
                        step.page_lengths[pnum] = total
            if isinstance(previous.get("unreadablePages"), list):
                step.page_unreadable.update(int(p) for p in previous["unreadablePages"] if type(p) is int)

            rendered = set(previous.get("renderedElements") or ())
            revisions = previous.get("revisions") or {}
            for identifier in previous.get("persistedElements") or ():
                revision = revisions.get(identifier)
                is_rendered = revision is not None and identifier in rendered
                step.evidence[identifier] = ToolObservation(
                    True, True, is_rendered, "restored" if is_rendered else "unverified", (identifier,), revision,
                )
                if is_rendered:
                    step.completed_ids.add(identifier)

        plan = cls(
            steps,
            goal=raw_goal[:500],
            workflow=effective_intent.value,
            constraints=constraints,
        )
        for identifier in saved.get(RENDER_CHECK, {}).get("persistedElements") or ():
            plan.visual_failures[identifier] = ToolObservation(True, True, False, "unverified", (identifier,))

        # Apply follow-up quantity/constraint overrides if continuing with a new prompt
        if context.get("originalGoal") and prompt and prompt != context.get("originalGoal"):
            plan.adapt_to_followup(prompt)
        return plan

    def adapt_to_followup(self, prompt: str) -> list[str]:
        """Apply incremental learner changes like 'thôi chỉ cần 2 bài' or 'đừng đưa đáp án'."""
        normalized = normalize_vietnamese(prompt)
        changes: list[str] = []
        if re.search(r"\b(?:thoi chi can|chi can|giam xuong|rut gon con)\b", normalized):
            if ex_qty := extract_quantity_for_noun(normalized, r"bai(?: tap| tu luyen)?", default_vague=2):
                for step in self.steps:
                    if step.kind == "exercise":
                        step.expected_count = ex_qty[0]
                        step.quantity_mode = ex_qty[1]
                        changes.append(f"exercise.expectedCount={ex_qty[0]}")
            if vd_qty := extract_quantity_for_noun(normalized, r"vi du", default_vague=2):
                for step in self.steps:
                    if step.kind == "worked_example":
                        step.expected_count = vd_qty[0]
                        step.quantity_mode = vd_qty[1]
                        changes.append(f"worked_example.expectedCount={vd_qty[0]}")
        if _withhold_answers_requested(normalized):
            self.constraints["withholdAnswers"] = True
            for step in self.steps:
                if step.kind == "exercise":
                    step.reveal_answers = False
            changes.append("withholdAnswers=true")
        elif re.search(r"\b(?:giai day du|cho dap an luon|giai luon)\b", normalized):
            self.constraints["withholdAnswers"] = False
            for step in self.steps:
                if step.kind == "exercise":
                    step.reveal_answers = True
            changes.append("withholdAnswers=false")
        if re.search(r"\bbo phan chung minh\b|\bkhong can chung minh\b", normalized):
            for step in self.steps:
                if step.kind == "proof":
                    step.required = False
                    changes.append("proof.required=false")
        return changes

    def checkpoint_evidence(self) -> dict[str, Any]:
        evidence: dict[str, Any] = {}
        for step in self.steps:
            data: dict[str, Any] = {
                "completed": step.verified,
                "kind": step.kind,
                "expectedCount": step.expected_count,
                "completedCount": step.completed_count,
                "pages": sorted(step.pages),
                "persistedElements": [element for element, item in step.evidence.items() if item.persisted][:24],
                "renderedElements": [element for element, item in step.evidence.items() if item.rendered][:24],
                "revisions": {element: step.evidence[element].revision for element in list(step.evidence)[:24]},
            }
            if step.completed_ids:
                data["completedIds"] = sorted(step.completed_ids)[:40]
            if step.page_coverage:
                data["pageCoverage"] = {str(p): spans for p, spans in step.page_coverage.items()}
            if step.page_lengths:
                data["pageLengths"] = {str(p): length for p, length in step.page_lengths.items()}
            if step.page_unreadable:
                data["unreadablePages"] = sorted(step.page_unreadable)
            if step.document_id:
                data["documentId"] = step.document_id
            evidence[step.objective] = data
        if self.visual_failures:
            evidence[RENDER_CHECK] = {"persistedElements": list(self.visual_failures)[:24]}
        return evidence

    def forget_element(self, element_id: str) -> None:
        self.visual_failures.pop(element_id, None)
        for step in self.steps:
            step.evidence.pop(element_id, None)
            step.completed_ids.discard(element_id)
            if step.kind in {"graph", "simulation", "edit"} and not step.evidence:
                step.completed = False

    @property
    def visual_element_ids(self) -> set[str]:
        return self.visual_failures.keys() | {element_id for step in self.steps for element_id in step.evidence}

    def check_visual_revisions(self, live: dict[str, int]) -> None:
        for element_id in self.visual_element_ids - live.keys():
            self.forget_element(element_id)
        for step in self.steps:
            for element_id, observation in list(step.evidence.items()):
                if observation.revision is not None and live[element_id] != observation.revision:
                    step.evidence[element_id] = ToolObservation(
                        True, True, False, "stale_revision", (element_id,), live[element_id],
                    )
                    step.completed_ids.discard(element_id)

    @property
    def remaining(self) -> list[str]:
        items: list[str] = []
        for step in self.steps:
            if not step.verified:
                if step.expected_count > 1 and step.kind != "pdf_reading" and step.completed_count > 0:
                    items.append(f"{step.objective} ({step.completed_count}/{step.expected_count})")
                elif step.has_visual_failure:
                    failed_ids = sorted(
                        eid for eid, obs in step.evidence.items()
                        if obs.persisted and obs.render_status in {"failed", "timeout", "stale_revision"}
                    )
                    if failed_ids:
                        items.append(f"{step.objective} (chưa hiển thị: {', '.join(failed_ids)})")
                    else:
                        items.append(step.objective)
                else:
                    items.append(step.objective)
        tracked = {element_id for step in self.steps for element_id in step.evidence}
        if self.visual_failures.keys() - tracked:
            items.append(RENDER_CHECK)
        if self.uncertain_mutation:
            items.append("kiểm tra thay đổi có thể đã được lưu")
        return items

    def progress_summary(self) -> list[dict[str, Any]]:
        return [step.to_progress_dict() for step in self.steps]

    def overall_status(self) -> str:
        if not self.remaining:
            return "COMPLETED"
        if any(step.completed_count > 0 for step in self.steps):
            return "PARTIAL"
        if self.visual_failures and not any(step.completed_count > 0 for step in self.steps):
            return "FAILED"
        return "UNVERIFIED"

    def observe(self, tool: str, arguments: str, result: dict[str, Any]) -> None:
        if result.get("replayed"):
            return
        outcome = ToolObservation.from_result(result)
        if tool == "delete_element" and outcome.executed and outcome.persisted:
            for element_id in outcome.element_ids:
                self.forget_element(element_id)
        observations = [
            ToolObservation.from_result({**item, "persisted": outcome.persisted, "ok": outcome.executed})
            for item in result.get("renderResults") or ()
        ] or [outcome]
        for observation in observations:
            for element_id in observation.element_ids:
                if observation.rendered:
                    self.visual_failures.pop(element_id, None)
                elif observation.persisted and observation.render_status in {"failed", "timeout"}:
                    self.visual_failures[element_id] = observation
        for step in self.steps:
            for observation in observations:
                step.observe(tool, observation)
            if tool == "create_exercise" and tool in step.tools and outcome.executed and result.get("exerciseId"):
                ex_id = str(result["exerciseId"])
                step.completed_ids.add(ex_id)
                step.completed = step.completed_count >= step.expected_count
            if step.page_range and tool == "search_documents" and outcome.executed:
                result_doc_id = str(result.get("documentId") or "") or None
                if result_doc_id and step.document_id and result_doc_id != step.document_id:
                    continue
                if result_doc_id and not step.document_id:
                    step.document_id = result_doc_id
                for page in result.get("pages", []):
                    page_number = page.get("pageNumber")
                    if type(page_number) is not int or not (step.page_range[0] <= page_number <= step.page_range[1]):
                        continue
                    # A keyword snippet search (queryFound is not None) must not satisfy full-page coverage.
                    if page.get("queryFound") is not None:
                        continue
                    step.record_page_chunk(
                        page_number,
                        offset=page.get("offset"),
                        end_offset=page.get("endOffset"),
                        total_length=page.get("totalLength"),
                        truncated=bool(page.get("truncated", False)),
                        complete=page.get("complete"),
                        text_available=bool(page.get("textAvailable", False)),
                    )
        if not outcome.persisted and (not outcome.executed or outcome.render_status in {"failed", "timeout"}):
            key = (tool, arguments)
            self.failures[key] = self.failures.get(key, 0) + 1

    def observe_assistant_text(self, text: str) -> None:
        """Verify substantive worked examples rather than bare headings or future announcements."""
        if not text or len(text.strip()) < 24:
            return
        for step in self.steps:
            if step.kind != "worked_example" or step.verified:
                continue
            valid_count = count_substantive_worked_examples(text)
            if valid_count > 0:
                step.text_completed_count = max(step.text_completed_count, valid_count)
            step.completed = step.text_completed_count >= step.expected_count

    def _progress_signature(self) -> tuple[Any, ...]:
        return (
            tuple((s.requirement_id, s.completed_count, s.verified) for s in self.steps),
            tuple(sorted(self.visual_failures.keys())),
            tuple(
                (p, tuple(tuple(span) for span in spans))
                for s in self.steps if s.page_range
                for p, spans in sorted(s.page_coverage.items())
            ),
            self.uncertain_mutation,
        )

    def _classify_recovery_category(self) -> str:
        if self.uncertain_mutation:
            return "uncertain_mutation"
        for obs in self.visual_failures.values():
            if obs.render_status == "timeout":
                return "render_timeout"
            if obs.render_status == "stale_revision":
                return "stale_revision"
            if obs.render_status == "failed":
                return "render_failure"
        for step in self.steps:
            if step.verified:
                continue
            if step.has_visual_failure:
                return "render_failure"
            if step.page_range is not None:
                return "pdf_incomplete"
            if step.kind == "exercise" and step.remaining_count > 0:
                return "missing_quantity"
            if step.missing_expressions:
                return "missing_expression"
        return "incomplete_required_action"

    def recovery_instruction(self) -> str | None:
        if not self.remaining:
            return None
        if self.uncertain_mutation:
            return None
        unresolved = [step for step in self.steps if not step.verified]
        if not self.visual_failures and unresolved and all(
            step.evidence and not step.has_visual_failure
            and all(item.render_status == "skipped" for item in step.evidence.values())
            for step in unresolved
        ):
            return None
        if self.recovery_rounds >= self.max_recovery_rounds:
            return None
        signature = self._progress_signature()
        if self._last_progress_signature is not None and signature == self._last_progress_signature:
            self.no_progress_rounds += 1
            if self.no_progress_rounds >= 1:
                return None
        else:
            self.no_progress_rounds = 0
        self._last_progress_signature = signature
        self.recovery_rounds += 1
        category = self._classify_recovery_category()

        hints: list[str] = []
        existing = sorted(
            self.visual_failures.keys()
            | {element for step in unresolved for element, item in step.evidence.items() if item.persisted}
        )
        if existing:
            hints.append(f"Persisted element IDs: {', '.join(existing)}.")
        for step in unresolved:
            if step.kind == "exercise" and step.remaining_count > 0:
                hints.append(
                    f"Create {step.remaining_count} more exercise(s) ({step.completed_count}/{step.expected_count} done)."
                )
            elif step.kind == "worked_example" and step.remaining_count > 0:
                hints.append(
                    f"Include {step.remaining_count} more worked example(s) ({step.completed_count}/{step.expected_count} done)."
                )
            elif step.kind == "graph" and step.remaining_count > 0:
                hints.append(
                    f"Ensure {step.remaining_count} more required graph(s)/simulation(s) render."
                )
            elif step.page_range is not None:
                first, last = step.page_range
                for page_num in range(first, last + 1):
                    if not step.is_page_complete(page_num):
                        next_off = step.next_offset_for_page(page_num)
                        if next_off is not None:
                            hints.append(f"Continue reading page {page_num} from offset={next_off}.")
                        else:
                            hints.append(f"Read remaining page {page_num}.")
                        break
        self.recovery_history.append({
            "round": self.recovery_rounds,
            "category": category,
            "remaining": list(self.remaining),
        })
        return (
            f"Remaining requested deliverables ({category}, attempt {self.recovery_rounds}/{self.max_recovery_rounds}): "
            + "; ".join(self.remaining)
            + ". Use a targeted tool. Repair existing elements without recreating them. "
            + " ".join(hints)
        ).strip()
