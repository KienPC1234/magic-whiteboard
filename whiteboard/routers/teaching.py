"""REST API routes for the Live Teaching Director and presentation controls."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from ..context import AppContext
from ..teaching import TeachingDirector


def build_teaching_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    director = TeachingDirector(db, ctx.hub.broadcast)

    def _resolve_session_and_page(session_id: str | None, page_id: str | None) -> tuple[str, str]:
        try:
            sess = db.get_session(session_id) if session_id else db.ensure_default_session()
        except KeyError as exc:
            raise HTTPException(404, "Không tìm thấy bài học.") from exc
        pid = page_id or sess.activePageId
        if not pid:
            pages = db.list_pages(sess.id)
            if not pages:
                raise HTTPException(404, "Bài học chưa có trang.")
            pid = pages[0].id
        return sess.id, pid

    @router.get("/api/teaching/state")
    async def get_teaching_state(session_id: str | None = None, page_id: str | None = None) -> dict[str, Any]:
        sid, pid = _resolve_session_and_page(session_id, page_id)
        tl = director.get_timeline(sid, pid)
        return {"ok": True, "sessionId": sid, "pageId": pid, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/sync")
    async def sync_teaching_timeline(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sid, pid = _resolve_session_and_page(data.get("sessionId"), data.get("pageId"))
        tl = await director.sync_from_lecture(
            sid,
            pid,
            mode=str(data.get("mode") or "live_lecture"),
            auto_play=bool(data.get("autoPlay", False)),
        )
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/play")
    async def play_presentation(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sid, pid = _resolve_session_and_page(data.get("sessionId"), data.get("pageId"))
        tl = await director.play(sid, pid)
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/pause")
    async def pause_presentation(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sid, pid = _resolve_session_and_page(data.get("sessionId"), data.get("pageId"))
        tl = await director.pause(sid, pid, reason=str(data.get("reason") or "manual_pause"))
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/resume")
    async def resume_presentation(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sid, pid = _resolve_session_and_page(data.get("sessionId"), data.get("pageId"))
        tl = await director.resume(sid, pid)
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/next")
    async def next_presentation_segment(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sid, pid = _resolve_session_and_page(data.get("sessionId"), data.get("pageId"))
        raw_idx = data.get("expectedSegmentIndex")
        tl = await director.next_segment(
            sid,
            pid,
            auto_advance=bool(data.get("autoAdvance", False)),
            expected_generation_id=str(data["expectedGenerationId"]) if data.get("expectedGenerationId") else None,
            expected_segment_index=int(raw_idx) if isinstance(raw_idx, int) else None,
        )
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/prev")
    async def prev_presentation_segment(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sid, pid = _resolve_session_and_page(data.get("sessionId"), data.get("pageId"))
        tl = await director.prev_segment(sid, pid)
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/seek")
    async def seek_presentation_segment(payload: dict[str, Any]) -> dict[str, Any]:
        sid, pid = _resolve_session_and_page(payload.get("sessionId"), payload.get("pageId"))
        if "segmentIndex" not in payload:
            raise HTTPException(400, "Thiếu segmentIndex.")
        tl = await director.seek(sid, pid, int(payload["segmentIndex"]))
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/speed")
    async def set_presentation_speed(payload: dict[str, Any]) -> dict[str, Any]:
        sid, pid = _resolve_session_and_page(payload.get("sessionId"), payload.get("pageId"))
        if "speed" not in payload:
            raise HTTPException(400, "Thiếu speed.")
        tl = await director.set_speed(sid, pid, float(payload["speed"]))
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    @router.post("/api/teaching/stop")
    async def stop_presentation(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sid, pid = _resolve_session_and_page(data.get("sessionId"), data.get("pageId"))
        tl = await director.stop(sid, pid)
        return {"ok": True, "timeline": tl.to_dict() if tl else None}

    return router
