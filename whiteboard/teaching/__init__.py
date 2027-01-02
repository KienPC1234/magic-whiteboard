"""Live Teaching Director, Timeline, Pacing, and Interruption engine."""

from .director import TeachingDirector
from .interruption import InterruptionKind, classify_interruption
from .pacing import compute_segment_duration_ms
from .timeline import (
    QuestionKind,
    TeachingSegment,
    TeachingTimeline,
    TimelineAction,
    TimelineActionType,
    build_timeline_from_lecture,
    validate_timeline_targets,
)

__all__ = [
    "InterruptionKind",
    "QuestionKind",
    "TeachingDirector",
    "TeachingSegment",
    "TeachingTimeline",
    "TimelineAction",
    "TimelineActionType",
    "build_timeline_from_lecture",
    "classify_interruption",
    "compute_segment_duration_ms",
    "validate_timeline_targets",
]
