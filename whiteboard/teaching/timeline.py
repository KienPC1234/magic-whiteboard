"""Typed, validated Teaching Timeline for progressive, synchronized classroom presentation."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from ..models import new_id, utc_now_iso
from .pacing import compute_segment_duration_ms


class TimelineActionType(StrEnum):
    REVEAL_ELEMENT = "reveal_element"
    REVEAL_GROUP = "reveal_group"
    HIDE_PRESENTATION_OVERLAY = "hide_presentation_overlay"
    HIGHLIGHT_ELEMENT = "highlight_element"
    HIGHLIGHT_REGION = "highlight_region"
    FOCUS_ELEMENT = "focus_element"
    FOCUS_GROUP = "focus_group"
    MOVE_POINTER = "move_pointer"
    REVEAL_FORMULA_STEP = "reveal_formula_step"
    EMPHASIZE_FORMULA_TERM = "emphasize_formula_term"
    DRAW_CONNECTION = "draw_connection"
    EXPLAIN = "explain"
    ANIMATE_PARAMETER = "animate_parameter"
    UPDATE_SIMULATION = "update_simulation"
    PLAY_SIMULATION = "play_simulation"
    PAUSE_SIMULATION = "pause_simulation"
    OBSERVE_SIMULATION = "observe_simulation"
    COMPARE_STATES = "compare_states"
    WAIT_FOR_RENDER = "wait_for_render"
    REFLECTION_PAUSE = "reflection_pause"
    ASK_OPTIONAL_QUESTION = "ask_optional_question"
    ASK_REQUIRED_QUESTION = "ask_required_question"
    SWITCH_PAGE = "switch_page"
    SUMMARIZE = "summarize"


class QuestionKind(StrEnum):
    RHETORICAL = "rhetorical"
    OPTIONAL_REFLECTION = "optional_reflection"
    REQUIRED_INTERACTION = "required_interaction"


@dataclass
class TimelineAction:
    type: TimelineActionType
    target: str | None = None
    targets: list[str] = field(default_factory=list)
    payload: dict[str, Any] = field(default_factory=dict)
    revision: int | None = None
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type.value}
        if self.target:
            out["target"] = self.target
        if self.targets:
            out["targets"] = list(self.targets)
        if self.payload:
            out["payload"] = dict(self.payload)
        if self.revision is not None:
            out["revision"] = self.revision
        if self.duration_ms > 0:
            out["durationMs"] = self.duration_ms
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TimelineAction:
        raw_type = str(data.get("type") or TimelineActionType.EXPLAIN.value)
        try:
            action_type = TimelineActionType(raw_type)
        except ValueError:
            action_type = TimelineActionType.EXPLAIN
        return cls(
            type=action_type,
            target=str(data["target"]) if data.get("target") else None,
            targets=[str(t) for t in (data.get("targets") or []) if t],
            payload=dict(data.get("payload") or {}),
            revision=int(data["revision"]) if isinstance(data.get("revision"), int) else None,
            duration_ms=max(0, int(data.get("durationMs") or 0)),
        )


@dataclass
class TeachingSegment:
    id: str
    title: str
    objective: str = ""
    narration: str = ""
    actions: list[TimelineAction] = field(default_factory=list)
    element_ids: list[str] = field(default_factory=list)
    lecture_step_id: str | None = None
    question_kind: QuestionKind | None = None
    question_text: str = ""
    estimated_duration_ms: int = 4500
    status: str = "pending"  # pending | presenting | presented | skipped

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "objective": self.objective,
            "narration": self.narration,
            "actions": [a.to_dict() for a in self.actions],
            "elementIds": list(self.element_ids),
            "lectureStepId": self.lecture_step_id,
            "questionKind": self.question_kind.value if self.question_kind else None,
            "questionText": self.question_text,
            "estimatedDurationMs": self.estimated_duration_ms,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TeachingSegment:
        raw_q = data.get("questionKind")
        q_kind = None
        if raw_q:
            try:
                q_kind = QuestionKind(str(raw_q))
            except ValueError:
                q_kind = None
        return cls(
            id=str(data.get("id") or new_id("seg")),
            title=str(data.get("title") or "Bước giảng"),
            objective=str(data.get("objective") or ""),
            narration=str(data.get("narration") or ""),
            actions=[TimelineAction.from_dict(a) for a in (data.get("actions") or []) if isinstance(a, dict)],
            element_ids=[str(e) for e in (data.get("elementIds") or []) if e],
            lecture_step_id=str(data["lectureStepId"]) if data.get("lectureStepId") else None,
            question_kind=q_kind,
            question_text=str(data.get("questionText") or ""),
            estimated_duration_ms=max(1200, int(data.get("estimatedDurationMs") or 4500)),
            status=str(data.get("status") or "pending"),
        )


@dataclass
class TeachingTimeline:
    id: str
    session_id: str
    page_id: str
    lecture_id: str | None = None
    lesson_title: str = ""
    objective: str = ""
    mode: str = "live_lecture"
    status: str = "ready"  # ready | playing | paused | interrupted | completed | stopped
    current_segment_index: int = 0
    playback_speed: float = 1.0
    generation_id: str = field(default_factory=lambda: new_id("gen"))
    segments: list[TeachingSegment] = field(default_factory=list)
    checkpoint: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    @property
    def current_segment(self) -> TeachingSegment | None:
        if 0 <= self.current_segment_index < len(self.segments):
            return self.segments[self.current_segment_index]
        return None

    def revealed_element_ids(self) -> list[str]:
        """Return all board element IDs that should be visible up to the current segment."""
        if not self.segments:
            return []
        ids: list[str] = []
        upto = min(self.current_segment_index, len(self.segments) - 1)
        for seg in self.segments[: upto + 1]:
            for eid in seg.element_ids:
                if eid not in ids:
                    ids.append(eid)
        return ids

    def future_element_ids(self) -> list[str]:
        """Return prepared element IDs belonging strictly to upcoming (not yet revealed) segments."""
        if not self.segments:
            return []
        revealed = set(self.revealed_element_ids())
        future: list[str] = []
        for seg in self.segments[self.current_segment_index + 1 :]:
            for eid in seg.element_ids:
                if eid not in revealed and eid not in future:
                    future.append(eid)
        return future

    def to_dict(self) -> dict[str, Any]:
        cur = self.current_segment
        return {
            "id": self.id,
            "sessionId": self.session_id,
            "pageId": self.page_id,
            "lectureId": self.lecture_id,
            "lessonTitle": self.lesson_title,
            "objective": self.objective,
            "mode": self.mode,
            "status": self.status,
            "currentSegmentIndex": self.current_segment_index,
            "currentSegmentId": cur.id if cur else None,
            "totalSegments": len(self.segments),
            "playbackSpeed": self.playback_speed,
            "generationId": self.generation_id,
            "segments": [s.to_dict() for s in self.segments],
            "revealedElementIds": self.revealed_element_ids(),
            "futureElementIds": self.future_element_ids(),
            "checkpoint": dict(self.checkpoint),
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TeachingTimeline:
        return cls(
            id=str(data.get("id") or new_id("tl")),
            session_id=str(data["sessionId"]),
            page_id=str(data["pageId"]),
            lecture_id=str(data["lectureId"]) if data.get("lectureId") else None,
            lesson_title=str(data.get("lessonTitle") or ""),
            objective=str(data.get("objective") or ""),
            mode=str(data.get("mode") or "live_lecture"),
            status=str(data.get("status") or "ready"),
            current_segment_index=max(0, int(data.get("currentSegmentIndex") or 0)),
            playback_speed=max(0.5, min(2.0, float(data.get("playbackSpeed") or 1.0))),
            generation_id=str(data.get("generationId") or new_id("gen")),
            segments=[TeachingSegment.from_dict(s) for s in (data.get("segments") or []) if isinstance(s, dict)],
            checkpoint=dict(data.get("checkpoint") or {}),
            created_at=str(data.get("createdAt") or utc_now_iso()),
            updated_at=str(data.get("updatedAt") or utc_now_iso()),
        )


def validate_timeline_targets(
    timeline: TeachingTimeline,
    live_revisions: dict[str, int],
) -> TeachingTimeline:
    """Filter out deleted element references and annotate current revisions to prevent stale actions."""
    for seg in timeline.segments:
        seg.element_ids = [eid for eid in seg.element_ids if eid in live_revisions]
        cleaned_actions: list[TimelineAction] = []
        for action in seg.actions:
            if action.target and action.target not in live_revisions:
                continue
            if action.targets:
                valid_targets = [t for t in action.targets if t in live_revisions]
                if not valid_targets:
                    continue
                action.targets = valid_targets
            if action.target and action.target in live_revisions:
                action.revision = live_revisions[action.target]
            cleaned_actions.append(action)
        seg.actions = cleaned_actions
    return timeline


def build_timeline_from_lecture(
    *,
    session_id: str,
    page_id: str,
    lecture: Any,
    steps: list[Any],
    live_elements: dict[str, Any],
    mode: str = "live_lecture",
    existing_timeline: TeachingTimeline | None = None,
) -> TeachingTimeline:
    """Build or incrementally extend a TeachingTimeline from persisted LectureScript steps."""
    segments: list[TeachingSegment] = []
    existing_by_step = (
        {s.lecture_step_id: s for s in existing_timeline.segments if s.lecture_step_id}
        if existing_timeline
        else {}
    )

    for idx, step in enumerate(steps):
        step_id = step.stepId
        elem_ids = [eid for eid in (step.elementIds or []) if eid in live_elements]
        highlight_ids = [eid for eid in (step.highlightIds or []) if eid in live_elements]
        actions: list[TimelineAction] = []

        if len(elem_ids) == 1:
            el = live_elements[elem_ids[0]]
            actions.append(TimelineAction(TimelineActionType.REVEAL_ELEMENT, target=el.id, revision=el.revision))
            actions.append(TimelineAction(TimelineActionType.WAIT_FOR_RENDER, target=el.id, revision=el.revision))
            actions.append(TimelineAction(TimelineActionType.FOCUS_ELEMENT, target=el.id, revision=el.revision))
            if el.type in ("simulation", "graph"):
                actions.append(
                    TimelineAction(
                        TimelineActionType.OBSERVE_SIMULATION,
                        target=el.id,
                        revision=el.revision,
                        duration_ms=2200,
                    )
                )
        elif len(elem_ids) > 1:
            actions.append(TimelineAction(TimelineActionType.REVEAL_GROUP, targets=elem_ids))
            actions.append(TimelineAction(TimelineActionType.FOCUS_GROUP, targets=elem_ids))

        for hid in highlight_ids[:2]:
            el = live_elements[hid]
            actions.append(TimelineAction(TimelineActionType.HIGHLIGHT_ELEMENT, target=el.id, revision=el.revision))

        narration = (getattr(step, "narration", "") or step.title or "").strip()
        if len(narration) > 420:
            narration = narration[:417].rsplit(" ", 1)[0] + "…"
        actions.append(TimelineAction(TimelineActionType.EXPLAIN, payload={"text": narration, "title": step.title}))

        thinking_q = (getattr(step, "thinkingQuestion", None) or "").strip()
        q_kind = QuestionKind.OPTIONAL_REFLECTION if thinking_q else None
        if thinking_q:
            actions.append(
                TimelineAction(
                    TimelineActionType.ASK_OPTIONAL_QUESTION,
                    payload={"question": thinking_q},
                    duration_ms=2600,
                )
            )

        has_sim = any(live_elements[eid].type in ("simulation", "graph") for eid in elem_ids)
        has_formula = (
            any(live_elements[eid].type == "formula" for eid in elem_ids)
            or bool(getattr(step, "formulas", None))
            or "$" in narration
        )
        duration_ms = compute_segment_duration_ms(
            narration=narration,
            has_formula=has_formula,
            has_simulation=has_sim,
            has_reflection=bool(thinking_q),
            action_count=len(actions),
        )

        prev_seg = existing_by_step.get(step_id)
        segments.append(
            TeachingSegment(
                id=prev_seg.id if prev_seg else f"seg_{idx + 1}_{step_id}",
                title=step.title,
                objective=step.title,
                narration=narration,
                actions=actions,
                element_ids=elem_ids,
                lecture_step_id=step_id,
                question_kind=q_kind,
                question_text=thinking_q,
                estimated_duration_ms=duration_ms,
                status=prev_seg.status if prev_seg else "pending",
            )
        )

    if existing_timeline:
        tl = existing_timeline
        tl.lecture_id = lecture.id
        tl.lesson_title = lecture.title
        tl.objective = lecture.summary or lecture.title
        tl.segments = segments
        if tl.current_segment_index >= len(segments) and segments:
            tl.current_segment_index = len(segments) - 1
        tl.updated_at = utc_now_iso()
        return tl

    return TeachingTimeline(
        id=new_id("tl"),
        session_id=session_id,
        page_id=page_id,
        lecture_id=lecture.id,
        lesson_title=lecture.title,
        objective=lecture.summary or lecture.title,
        mode=mode,
        status="ready" if segments else "completed",
        current_segment_index=0,
        segments=segments,
    )
