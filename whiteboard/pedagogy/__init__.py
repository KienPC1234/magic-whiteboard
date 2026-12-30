"""Lightweight, deterministic pedagogy controller for AI Whiteboard."""

from whiteboard.pedagogy.controller import (
    HINT_LEVEL_LABELS,
    HintLevel,
    TeachingContext,
    TeachingController,
    TeachingMode,
    detect_teaching_mode,
)

__all__ = [
    "HINT_LEVEL_LABELS",
    "HintLevel",
    "TeachingContext",
    "TeachingController",
    "TeachingMode",
    "detect_teaching_mode",
]
