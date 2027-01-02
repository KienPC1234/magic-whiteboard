"""Learning evidence classification, skill matching, and reasoning-aware analysis."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class EvidenceType(StrEnum):
    EXPOSURE = "exposure"
    ASSISTED_PRACTICE = "assisted_practice"
    INDEPENDENT_CORRECT = "independent_correct"
    INDEPENDENT_INCORRECT = "independent_incorrect"
    DELAYED_INDEPENDENT = "delayed_independent"
    TRANSFER = "transfer"
    SELF_REPORTED_REVIEW = "self_reported_review"
    VERIFIED_RECALL = "verified_recall"
    WRAPUP = "wrapup"


class AssistanceStatus(StrEnum):
    INDEPENDENT = "independent"
    HINTED = "hinted"
    SOLUTION_ASSISTED = "solution_assisted"
    AI_ASSISTED = "ai_assisted"


class ErrorCategory(StrEnum):
    NONE = "none"
    ARITHMETIC_SLIP = "arithmetic_slip"
    SIGN_ERROR = "sign_error"
    UNIT_ERROR = "unit_error"
    NOTATION_MISTAKE = "notation_mistake"
    MISSING_CONDITIONS = "missing_conditions"
    INCORRECT_RULE_SELECTION = "incorrect_rule_selection"
    CONCEPTUAL_REASONING = "conceptual_reasoning"
    INCOMPLETE_SOLUTION = "incomplete_solution"
    MISSING_PREREQUISITE = "missing_prerequisite"
    UNKNOWN = "unknown"


class MisconceptionStatus(StrEnum):
    OBSERVED = "observed"
    SUSPECTED = "suspected"
    CONFIRMED = "confirmed"
    NEEDS_REVIEW = "needs_review"
    IMPROVING = "improving"
    RESOLVED = "resolved"


def normalize_key(text: str) -> str:
    """Normalize Vietnamese/ASCII text into a canonical slug for matching."""
    cleaned = unicodedata.normalize("NFD", " ".join(str(text or "").casefold().split()))
    ascii_str = "".join(ch for ch in cleaned if not unicodedata.combining(ch)).replace("đ", "d")
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_str).strip("_")
    return slug or "general"


def topics_match(topic_a: str, topic_b: str) -> bool:
    """Return True when two topic labels refer to the same topic (strictly avoiding cross-topic leaks)."""
    a = normalize_key(topic_a)
    b = normalize_key(topic_b)
    if not a or not b:
        return False
    if a == b:
        return True
    tokens_a = set(a.split("_"))
    tokens_b = set(b.split("_"))
    # Avoid matching overly generic single words like "toan", "bai", "chuong"
    generic = {"toan", "hoc", "bai", "tap", "chuong", "phan", "on", "tong", "quat", "general"}
    meaningful_a = tokens_a - generic
    meaningful_b = tokens_b - generic
    if not meaningful_a or not meaningful_b:
        return False
    return meaningful_a == meaningful_b


def infer_skill_id(topic: str, prompt_md: str = "", explicit_skill: str = "") -> tuple[str, str]:
    """Return (skill_id, skill_name) from explicit skill or deterministic topic/prompt cues."""
    if explicit_skill.strip():
        return normalize_key(explicit_skill), explicit_skill.strip()[:120]
    combined = normalize_key(f"{topic} {prompt_md}")
    # Derivative sub-skills to prevent power-rule exercises from resolving chain-rule misconceptions
    if "dao_ham" in combined or "derivative" in combined:
        if any(k in combined for k in ("ham_hop", "chain", "u_x", "sin_2x", "cos_2x", "e_2x", "ln_2x")):
            return "derivative_chain_rule", "Quy tắc đạo hàm hàm hợp (Chain Rule)"
        if any(k in combined for k in ("thuong", "quotient", "chia")):
            return "derivative_quotient_rule", "Quy tắc đạo hàm thương"
        if any(k in combined for k in ("tich", "product")):
            return "derivative_product_rule", "Quy tắc đạo hàm tích"
        if any(k in combined for k in ("tiep_tuyen", "tangent", "do_doc")):
            return "derivative_tangent_slope", "Độ dốc tiếp tuyến"
        if any(k in combined for k in ("gioi_han", "difference_quotient", "dinh_nghia", "lim")):
            return "derivative_definition", "Định nghĩa đạo hàm qua giới hạn"
        if any(k in combined for k in ("luy_thua", "power", "x_2", "x_3", "x_n", "da_thuc")):
            return "derivative_power_rule", "Quy tắc đạo hàm lũy thừa"
    if "tich_phan" in combined or "integral" in combined:
        if any(k in combined for k in ("tung_phan", "by_parts")):
            return "integral_by_parts", "Tích phân từng phần"
        if any(k in combined for k in ("doi_bien", "substitution")):
            return "integral_substitution", "Tích phân đổi biến"
        return "integral_basics", "Tích phân cơ bản"
    clean_topic = topic.strip()[:120] or "Tổng quát"
    return normalize_key(clean_topic), clean_topic


def classify_assistance(
    *,
    hint_count: int,
    highest_hint_level: int,
    solution_revealed: bool,
    relevant_ai_assistance: bool,
) -> AssistanceStatus:
    if solution_revealed:
        return AssistanceStatus.SOLUTION_ASSISTED
    if relevant_ai_assistance:
        return AssistanceStatus.AI_ASSISTED
    if hint_count > 0 or highest_hint_level > 0:
        return AssistanceStatus.HINTED
    return AssistanceStatus.INDEPENDENT


@dataclass
class MethodAssessment:
    status: str  # not_provided | plausible | incomplete | invalid_method | verified
    error_category: ErrorCategory = ErrorCategory.NONE
    feedback_note: str = ""
    overrides_verdict: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


_INVALID_METHOD_PATTERNS: tuple[tuple[re.Pattern[str], ErrorCategory, str], ...] = (
    (
        re.compile(r"(?:chia cho 0|divide by 0|/\s*0(?:\D|$))", re.IGNORECASE),
        ErrorCategory.MISSING_CONDITIONS,
        "Cách làm có phép chia cho 0 hoặc thiếu điều kiện mẫu khác 0.",
    ),
    (
        re.compile(r"(?:\(\s*a\s*\+\s*b\s*\)\s*(?:\^2|²)\s*=\s*a\s*(?:\^2|²)\s*\+\s*b\s*(?:\^2|²))", re.IGNORECASE),
        ErrorCategory.CONCEPTUAL_REASONING,
        "Lưu ý hằng đẳng thức (a + b)² = a² + 2ab + b², không phải a² + b².",
    ),
    (
        re.compile(r"(?:đoán|doan|bấm bừa|chon bua|đoán đại|copy|chép)", re.IGNORECASE),
        ErrorCategory.CONCEPTUAL_REASONING,
        "Đáp án chưa có lập luận hợp lệ kèm theo; hãy trình bày ngắn gọn các bước biến đổi.",
    ),
)


def analyze_student_method(
    *,
    verdict: str,
    student_answer: str,
    student_method: str,
    expected_solution: str = "",
    verification_details: dict[str, Any] | None = None,
) -> MethodAssessment:
    """Deterministically assess student reasoning without claiming unseen knowledge."""
    method = student_method.strip()
    details = verification_details or {}

    # Check incomplete root sets (e.g. x = 2 for x^2 = 4 where expected is {2, -2})
    if verdict == "partially_correct":
        missing = details.get("missingElements") or details.get("missing")
        if missing:
            missing_str = ", ".join(str(m) for m in missing[:4])
            note = (
                f"Bạn đã tìm được một phần nghiệm đúng. "
                f"Thử kiểm tra thêm giá trị {missing_str} vào phương trình ban đầu xem có thỏa mãn không nhé."
            )
        else:
            note = (
                "Bạn đã tìm được một phần kết quả đúng nhưng lời giải chưa đầy đủ. "
                "Hãy kiểm tra lại xem còn nghiệm hoặc trường hợp nào bị bỏ sót không."
            )
        return MethodAssessment(
            status="incomplete" if method else "not_provided",
            error_category=ErrorCategory.INCOMPLETE_SOLUTION,
            feedback_note=note,
            details={"missing": missing} if missing else {},
        )

    # Check sign error on incorrect answers
    if verdict == "incorrect":
        ans_clean = student_answer.strip().replace(" ", "")
        exp_clean = expected_solution.strip().replace(" ", "")
        if ans_clean and exp_clean and (ans_clean == f"-{exp_clean}" or f"-{ans_clean}" == exp_clean):
            return MethodAssessment(
                status="plausible" if method else "not_provided",
                error_category=ErrorCategory.SIGN_ERROR,
                feedback_note="Giá trị tuyệt đối đã khớp nhưng bị ngược dấu. Hãy kiểm tra lại dấu ở bước biến đổi cuối.",
            )
        if details.get("unitMismatch") or "đơn vị" in str(details.get("reason") or "").lower():
            return MethodAssessment(
                status="plausible" if method else "not_provided",
                error_category=ErrorCategory.UNIT_ERROR,
                feedback_note="Chú ý kiểm tra lại đơn vị đo và quy đổi về cùng hệ SI.",
            )

    if not method:
        # Never claim knowledge of reasoning when only a final answer was provided.
        return MethodAssessment(
            status="not_provided",
            error_category=ErrorCategory.NONE if verdict == "correct" else ErrorCategory.UNKNOWN,
            feedback_note="",
        )

    for pattern, category, msg in _INVALID_METHOD_PATTERNS:
        if pattern.search(method):
            return MethodAssessment(
                status="invalid_method",
                error_category=category,
                feedback_note=msg,
                overrides_verdict="partially_correct" if verdict == "correct" else None,
            )

    # If the final answer is incorrect but the student wrote a structured method with equations/steps,
    # recognize that a method was attempted and classify as arithmetic/step discrepancy.
    if verdict == "incorrect":
        if re.search(r"[=+\-*/]", method) and len(method) >= 12:
            return MethodAssessment(
                status="plausible",
                error_category=ErrorCategory.ARITHMETIC_SLIP,
                feedback_note="Cách tiếp cận có các bước biến đổi rõ ràng, nhưng kết quả cuối chưa khớp. Hãy rà soát lại phép tính số học hoặc dấu ở từng dòng.",
            )
        return MethodAssessment(
            status="incomplete",
            error_category=ErrorCategory.CONCEPTUAL_REASONING,
            feedback_note="Hãy kiểm tra lại quy tắc áp dụng ở bước đầu tiên trong cách làm của bạn.",
        )

    return MethodAssessment(
        status="plausible",
        error_category=ErrorCategory.NONE,
        feedback_note="",
    )
