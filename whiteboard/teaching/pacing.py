"""Adaptive presentation pacing without arbitrary fixed delays."""

from __future__ import annotations

import re

_MATH_TOKEN_RE = re.compile(r"(?:\$[^$]+\$|\\frac|\\lim|\\int|\\sum|[=^²³√∫∑→])")


def compute_segment_duration_ms(
    *,
    narration: str,
    has_formula: bool = False,
    has_simulation: bool = False,
    has_reflection: bool = False,
    action_count: int = 1,
    playback_speed: float = 1.0,
) -> int:
    """Estimate natural reading + visual observation time in milliseconds.

    Considers Vietnamese reading speed (~3.5 words/sec for technical prose),
    formula parsing overhead, diagram/simulation observation time, and speed.
    """
    words = len(narration.split())
    math_tokens = len(_MATH_TOKEN_RE.findall(narration))

    # Base reading time: ~280 ms per word + 450 ms per math token
    base_ms = 1800 + words * 280 + math_tokens * 450
    if has_formula:
        base_ms += 1400
    if has_simulation:
        base_ms += 2400
    if has_reflection:
        base_ms += 2800
    base_ms += min(action_count, 5) * 350

    speed = max(0.5, min(2.0, float(playback_speed or 1.0)))
    scaled = round(base_ms / speed)
    return max(2200, min(18000, scaled))
