"""Live Teaching Director coordinating timeline persistence, playback state, and interruption."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from ..db import WhiteboardDB
from ..learning import MasteryService
from ..models import new_id, utc_now_iso
from .interruption import InterruptionKind, classify_interruption
from .timeline import (
    TeachingTimeline,
    build_timeline_from_lecture,
    validate_timeline_targets,
)

BroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]


class TeachingDirector:
    """Authoritative coordinator for autonomous progressive classroom presentation.

    Persists timeline state and checkpoints in SQLite (`teaching_timelines`) so
    restarts restore exact teaching position without duplicating content.
    """

    def __init__(self, db: WhiteboardDB, broadcast: BroadcastFn | None = None) -> None:
        self.db = db
        self.broadcast = broadcast

    def get_timeline(self, session_id: str, page_id: str) -> TeachingTimeline | None:
        with self.db._lock, self.db._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM teaching_timelines
                WHERE session_id = ? AND page_id = ?
                ORDER BY updated_at DESC LIMIT 1
                """,
                (session_id, page_id),
            ).fetchone()
        if not row:
            return None
        data = json.loads(row["timeline_json"] or "{}")
        if not data:
            return None
        tl = TeachingTimeline.from_dict(data)
        tl.status = row["status"]
        tl.current_segment_index = int(row["current_segment_index"])
        tl.playback_speed = float(row["playback_speed"])
        tl.generation_id = row["generation_id"]
        tl.checkpoint = json.loads(row["checkpoint_json"] or "{}")
        live_revisions = {el.id: el.revision for el in self.db.get_elements(page_id)}
        return validate_timeline_targets(tl, live_revisions)

    def save_timeline(self, timeline: TeachingTimeline) -> TeachingTimeline:
        timeline.updated_at = utc_now_iso()
        cur = timeline.current_segment
        with self.db._lock, self.db._connect() as conn:
            conn.execute(
                """
                INSERT INTO teaching_timelines (
                    id, session_id, page_id, lecture_id, lesson_title, objective, mode,
                    status, current_segment_index, current_segment_id, playback_speed,
                    generation_id, timeline_json, checkpoint_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    lecture_id = excluded.lecture_id,
                    lesson_title = excluded.lesson_title,
                    objective = excluded.objective,
                    mode = excluded.mode,
                    status = excluded.status,
                    current_segment_index = excluded.current_segment_index,
                    current_segment_id = excluded.current_segment_id,
                    playback_speed = excluded.playback_speed,
                    generation_id = excluded.generation_id,
                    timeline_json = excluded.timeline_json,
                    checkpoint_json = excluded.checkpoint_json,
                    updated_at = excluded.updated_at
                """,
                (
                    timeline.id,
                    timeline.session_id,
                    timeline.page_id,
                    timeline.lecture_id,
                    timeline.lesson_title,
                    timeline.objective,
                    timeline.mode,
                    timeline.status,
                    timeline.current_segment_index,
                    cur.id if cur else None,
                    timeline.playback_speed,
                    timeline.generation_id,
                    json.dumps(timeline.to_dict(), ensure_ascii=False),
                    json.dumps(timeline.checkpoint, ensure_ascii=False),
                    timeline.created_at,
                    timeline.updated_at,
                ),
            )
            conn.commit()
        return timeline

    async def _emit(self, event_type: str, timeline: TeachingTimeline, extra: dict[str, Any] | None = None) -> None:
        if not self.broadcast:
            return
        payload: dict[str, Any] = {
            "type": event_type,
            "sessionId": timeline.session_id,
            "pageId": timeline.page_id,
            "timeline": timeline.to_dict(),
        }
        if extra:
            payload.update(extra)
        await self.broadcast(payload)

    async def sync_from_lecture(
        self,
        session_id: str,
        page_id: str,
        *,
        mode: str = "live_lecture",
        auto_play: bool = False,
    ) -> TeachingTimeline | None:
        """Build or update the page's TeachingTimeline from its active LectureScript."""
        lecture = self.db.get_active_lecture(session_id, page_id)
        if not lecture:
            return None
        steps = self.db.list_lecture_steps(lecture.id)
        if not steps:
            return None
        live_elements = {el.id: el for el in self.db.get_elements(page_id)}
        existing = self.get_timeline(session_id, page_id)
        tl = build_timeline_from_lecture(
            session_id=session_id,
            page_id=page_id,
            lecture=lecture,
            steps=steps,
            live_elements=live_elements,
            mode=mode,
            existing_timeline=existing,
        )
        prev_count = len(existing.segments) if existing else 0
        if auto_play and tl.status in ("ready", "completed") and tl.segments:
            if tl.status == "completed" and len(tl.segments) > prev_count:
                tl.current_segment_index = prev_count
            tl.status = "playing"
            tl.generation_id = new_id("gen")
            tl.segments[tl.current_segment_index].status = "presenting"
        self.save_timeline(tl)
        # Passive exposure tracking only (never promotes mastery above level 1)
        MasteryService(self.db).record_exposure(
            subject=lecture.subject or "Toán học",
            topic=lecture.title or "Bài giảng",
            session_id=session_id,
        )
        await self._emit("teaching_timeline_updated", tl)
        return tl

    async def play(self, session_id: str, page_id: str) -> TeachingTimeline | None:
        tl = self.get_timeline(session_id, page_id)
        if not tl:
            tl = await self.sync_from_lecture(session_id, page_id, auto_play=True)
            return tl
        if not tl.segments:
            return tl
        if tl.status == "completed":
            tl.current_segment_index = 0
            tl.checkpoint["segmentIndex"] = 0
            for seg in tl.segments:
                seg.status = "pending"
        tl.status = "playing"
        tl.generation_id = new_id("gen")
        tl.segments[tl.current_segment_index].status = "presenting"
        self.save_timeline(tl)
        await self._emit("teaching_presentation_state", tl)
        return tl

    async def pause(
        self,
        session_id: str,
        page_id: str,
        *,
        reason: str = "manual_pause",
    ) -> TeachingTimeline | None:
        tl = self.get_timeline(session_id, page_id)
        if not tl:
            return None
        tl.status = "paused"
        tl.generation_id = new_id("gen")
        tl.checkpoint = {
            **tl.checkpoint,
            "pausedReason": reason,
            "segmentIndex": tl.current_segment_index,
            "segmentId": tl.current_segment.id if tl.current_segment else None,
            "pausedAt": utc_now_iso(),
        }
        self.save_timeline(tl)
        await self._emit("teaching_presentation_state", tl, {"reason": reason})
        return tl

    async def resume(self, session_id: str, page_id: str) -> TeachingTimeline | None:
        tl = self.get_timeline(session_id, page_id)
        if not tl or not tl.segments:
            return tl
        saved_idx = tl.checkpoint.get("segmentIndex")
        if isinstance(saved_idx, int) and 0 <= saved_idx < len(tl.segments):
            tl.current_segment_index = saved_idx
        tl.status = "playing"
        tl.generation_id = new_id("gen")
        tl.checkpoint.pop("pausedReason", None)
        tl.segments[tl.current_segment_index].status = "presenting"
        self.save_timeline(tl)
        await self._emit("teaching_presentation_state", tl, {"resumed": True})
        return tl

    async def next_segment(
        self,
        session_id: str,
        page_id: str,
        *,
        auto_advance: bool = False,
        expected_generation_id: str | None = None,
        expected_segment_index: int | None = None,
    ) -> TeachingTimeline | None:
        tl = self.get_timeline(session_id, page_id)
        if not tl or not tl.segments:
            return tl
        if auto_advance:
            # Guard against stale client timers firing after pause/interruption or duplicate tabs
            if tl.status != "playing":
                return tl
            if expected_generation_id and tl.generation_id != expected_generation_id:
                return tl
            if expected_segment_index is not None and tl.current_segment_index != expected_segment_index:
                return tl
        cur = tl.current_segment
        if cur and cur.status != "skipped":
            cur.status = "presented"
        if tl.current_segment_index + 1 < len(tl.segments):
            tl.current_segment_index += 1
            tl.segments[tl.current_segment_index].status = "presenting"
        else:
            tl.status = "completed"
        tl.generation_id = new_id("gen")
        tl.checkpoint["segmentIndex"] = tl.current_segment_index
        self.save_timeline(tl)
        await self._emit("teaching_segment_changed", tl)
        return tl

    async def prev_segment(self, session_id: str, page_id: str) -> TeachingTimeline | None:
        tl = self.get_timeline(session_id, page_id)
        if not tl or not tl.segments:
            return tl
        if tl.current_segment_index > 0:
            tl.current_segment_index -= 1
            tl.segments[tl.current_segment_index].status = "presenting"
            if tl.status == "completed":
                tl.status = "paused"
        tl.checkpoint["segmentIndex"] = tl.current_segment_index
        self.save_timeline(tl)
        await self._emit("teaching_segment_changed", tl)
        return tl

    async def seek(self, session_id: str, page_id: str, segment_index: int) -> TeachingTimeline | None:
        tl = self.get_timeline(session_id, page_id)
        if not tl or not tl.segments:
            return tl
        clamped = max(0, min(len(tl.segments) - 1, int(segment_index)))
        for idx, seg in enumerate(tl.segments):
            if idx < clamped:
                seg.status = "presented"
            elif idx == clamped:
                seg.status = "presenting"
            else:
                seg.status = "pending"
        tl.current_segment_index = clamped
        tl.checkpoint["segmentIndex"] = clamped
        if tl.status == "completed" and clamped < len(tl.segments) - 1:
            tl.status = "paused"
        self.save_timeline(tl)
        await self._emit("teaching_segment_changed", tl)
        return tl

    async def set_speed(self, session_id: str, page_id: str, speed: float) -> TeachingTimeline | None:
        tl = self.get_timeline(session_id, page_id)
        if not tl:
            return None
        tl.playback_speed = max(0.5, min(2.0, round(float(speed), 2)))
        self.save_timeline(tl)
        await self._emit("teaching_presentation_state", tl)
        return tl

    async def stop(self, session_id: str, page_id: str) -> TeachingTimeline | None:
        tl = self.get_timeline(session_id, page_id)
        if not tl:
            return None
        tl.status = "stopped"
        tl.generation_id = new_id("gen")
        self.save_timeline(tl)
        await self._emit("teaching_presentation_state", tl)
        return tl

    async def handle_student_message(
        self,
        session_id: str,
        page_id: str,
        prompt: str,
    ) -> dict[str, Any]:
        """Inspect incoming student message during a live presentation and coordinate interruption.

        Returns a dict describing:
        - `interruptionKind`: InterruptionKind value
        - `handledDirectly`: True if pure playback command (pause/resume/speed/skip/stop)
        - `assistantReply`: short Vietnamese confirmation when handled directly
        - `presentationContext`: visible segment/elements context to inject into the AI turn
        """
        tl = self.get_timeline(session_id, page_id)
        active = tl is not None and tl.status in ("playing", "paused", "interrupted", "ready")
        kind = classify_interruption(
            prompt,
            has_active_presentation=active,
            is_playing=bool(tl is not None and tl.status == "playing"),
        )
        if not tl or not active or kind == InterruptionKind.NONE:
            return {"interruptionKind": kind.value, "handledDirectly": False, "presentationContext": None}

        if kind == InterruptionKind.EXPLICIT_PAUSE:
            paused = await self.pause(session_id, page_id, reason="explicit_student_pause")
            return {
                "interruptionKind": kind.value,
                "handledDirectly": True,
                "assistantReply": "Mình đã tạm dừng bài giảng tại bước hiện tại để bạn đọc kỹ. Khi nào sẵn sàng, bạn nhắn \"Tiếp tục\" hoặc bấm nút Tiếp tục nhé.",
                "timeline": paused.to_dict() if paused else None,
            }

        if kind == InterruptionKind.RESUME:
            resumed = await self.resume(session_id, page_id)
            return {
                "interruptionKind": kind.value,
                "handledDirectly": bool(resumed and resumed.segments),
                "assistantReply": (
                    f"Mình tiếp tục từ bước: {resumed.current_segment.title}."
                    if resumed and resumed.current_segment
                    else "Mình tiếp tục bài học nhé."
                ),
                "timeline": resumed.to_dict() if resumed else None,
            }

        if kind == InterruptionKind.SPEED_DOWN:
            updated = await self.set_speed(session_id, page_id, max(0.5, tl.playback_speed - 0.25))
            return {
                "interruptionKind": kind.value,
                "handledDirectly": True,
                "assistantReply": f"Mình đã giảm tốc độ trình bày xuống {updated.playback_speed}x.",
                "timeline": updated.to_dict() if updated else None,
            }

        if kind == InterruptionKind.SPEED_UP:
            updated = await self.set_speed(session_id, page_id, min(2.0, tl.playback_speed + 0.25))
            return {
                "interruptionKind": kind.value,
                "handledDirectly": True,
                "assistantReply": f"Mình đã tăng tốc độ trình bày lên {updated.playback_speed}x.",
                "timeline": updated.to_dict() if updated else None,
            }

        if kind == InterruptionKind.SKIP_SEGMENT:
            updated = await self.next_segment(session_id, page_id)
            return {
                "interruptionKind": kind.value,
                "handledDirectly": True,
                "assistantReply": (
                    f"Đã chuyển sang bước: {updated.current_segment.title}."
                    if updated and updated.current_segment
                    else "Đã hoàn thành các bước trình bày trên trang này."
                ),
                "timeline": updated.to_dict() if updated else None,
            }

        if kind == InterruptionKind.PREVIOUS_SEGMENT:
            updated = await self.prev_segment(session_id, page_id)
            return {
                "interruptionKind": kind.value,
                "handledDirectly": True,
                "assistantReply": (
                    f"Đã quay lại bước: {updated.current_segment.title}."
                    if updated and updated.current_segment
                    else "Đang ở bước đầu tiên."
                ),
                "timeline": updated.to_dict() if updated else None,
            }

        if kind == InterruptionKind.PERMANENT_STOP:
            updated = await self.stop(session_id, page_id)
            return {
                "interruptionKind": kind.value,
                "handledDirectly": True,
                "assistantReply": "Mình đã dừng bài giảng hiện tại. Bạn có thể hỏi bất kỳ chủ đề nào khác.",
                "timeline": updated.to_dict() if updated else None,
            }

        # TEMPORARY_CLARIFICATION or REPEAT_SIMPLER:
        # Pause presentation, preserve exact checkpoint, and pass current visible context to AI!
        if tl.status == "playing":
            tl.status = "interrupted"
            tl.generation_id = new_id("gen")
            tl.checkpoint = {
                **tl.checkpoint,
                "interruptedBy": kind.value,
                "segmentIndex": tl.current_segment_index,
                "segmentId": tl.current_segment.id if tl.current_segment else None,
                "interruptedAt": utc_now_iso(),
            }
            self.save_timeline(tl)
            await self._emit("teaching_presentation_state", tl, {"reason": kind.value})

        cur = tl.current_segment
        return {
            "interruptionKind": kind.value,
            "handledDirectly": False,
            "presentationContext": {
                "timelineId": tl.id,
                "lessonTitle": tl.lesson_title,
                "objective": tl.objective,
                "segmentIndex": tl.current_segment_index,
                "segmentTitle": cur.title if cur else "",
                "segmentNarration": cur.narration if cur else "",
                "visibleElementIds": cur.element_ids if cur else [],
                "interruptionKind": kind.value,
                "adaptiveReexplain": kind == InterruptionKind.REPEAT_SIMPLER,
            },
        }
