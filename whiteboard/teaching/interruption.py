"""Natural student interruption classification and checkpoint handling."""

from __future__ import annotations

import re
from enum import StrEnum

from ..pedagogy.intent import normalize_vietnamese


class InterruptionKind(StrEnum):
    NONE = "none"
    EXPLICIT_PAUSE = "explicit_pause"
    RESUME = "resume"
    TEMPORARY_CLARIFICATION = "temporary_clarification"
    REPEAT_SIMPLER = "repeat_simpler"
    SPEED_DOWN = "speed_down"
    SPEED_UP = "speed_up"
    SKIP_SEGMENT = "skip_segment"
    PREVIOUS_SEGMENT = "previous_segment"
    PERMANENT_STOP = "permanent_stop"
    TOPIC_CHANGE = "topic_change"


_PAUSE_RE = re.compile(
    r"^(?:khoan(?: da| chut)?|dung(?: lai| chut)?|cho chut|doi chut|tam dung|pause)"
    r"(?:\s+(?:de minh doc|chut|da|nhe|di))?[.!? ]*$"
)
_RESUME_RE = re.compile(
    r"^(?:tiep tuc(?: di| nhe| bai| bai vua roi)?|giang tiep(?: di)?|tiep di|chay tiep|resume)[.!? ]*$"
)
_STOP_RE = re.compile(
    r"^(?:thoi\s+)?(?:dung bai nay|huy bai giang|ket thuc bai giang|dung han|thoat trinh chieu|stop presentation)[.!? ]*$"
)
_SPEED_DOWN_RE = re.compile(
    r"^(?:hay\s+)?(?:noi cham lai|giang cham lai|cham lai chut|cham thoi|giam toc do giang|slow down)(?:\s+(?:nhe|di|mot chut))?[.!? ]*$"
)
_SPEED_UP_RE = re.compile(
    r"^(?:hay\s+)?(?:noi nhanh hon|giang nhanh hon|nhanh len chut|tang toc do giang|speed up)(?:\s+(?:nhe|di|mot chut))?[.!? ]*$"
)
_SKIP_RE = re.compile(
    r"^(?:hay\s+)?(?:bo qua phan nay|bo qua buoc nay|qua phan tiep(?: theo)?|sang buoc tiep(?: theo)?|skip(?: step| segment)?)(?:\s+(?:nhe|di))?[.!? ]*$"
)
_PREV_RE = re.compile(
    r"^(?:hay\s+)?(?:quay lai (?:do thi|buoc|phan|hinh) vua roi|xem lai buoc truoc|lui lai buoc truoc)(?:\s+(?:nhe|di))?[.!? ]*$"
)
_REPEAT_SIMPLER_RE = re.compile(
    r"\b(?:giai thich(?:\s+\w+){0,6}\s+(?:de hieu hon|de hon|theo cach khac|cach de hon|lai doan vua roi)|"
    r"cho vi du de hon|kho hieu qua|chua hieu|co cach nao truc quan hon)\b"
)
_CLARIFICATION_RE = re.compile(
    r"\b(?:khoan[, ]+|tai sao|vi sao|sao lai|doan nay la sao|giai thich cong thuc do|"
    r"cho nay la sao|khong hieu cho nay)\b"
)


def classify_interruption(
    prompt: str,
    *,
    has_active_presentation: bool,
    is_playing: bool = False,
) -> InterruptionKind:
    """Classify a student message arriving during an active live teaching presentation."""
    if not has_active_presentation:
        return InterruptionKind.NONE
    normalized = normalize_vietnamese(prompt)
    if not normalized:
        return InterruptionKind.NONE
    if _RESUME_RE.match(normalized):
        return InterruptionKind.RESUME
    if _PAUSE_RE.match(normalized):
        return InterruptionKind.EXPLICIT_PAUSE
    if _STOP_RE.match(normalized):
        return InterruptionKind.PERMANENT_STOP
    if _SPEED_DOWN_RE.match(normalized):
        return InterruptionKind.SPEED_DOWN
    if _SPEED_UP_RE.match(normalized):
        return InterruptionKind.SPEED_UP
    if _SKIP_RE.match(normalized):
        return InterruptionKind.SKIP_SEGMENT
    if _PREV_RE.match(normalized):
        return InterruptionKind.PREVIOUS_SEGMENT
    if _REPEAT_SIMPLER_RE.search(normalized):
        return InterruptionKind.REPEAT_SIMPLER
    if _CLARIFICATION_RE.search(normalized):
        return InterruptionKind.TEMPORARY_CLARIFICATION
    if is_playing:
        return InterruptionKind.TEMPORARY_CLARIFICATION
    return InterruptionKind.NONE
