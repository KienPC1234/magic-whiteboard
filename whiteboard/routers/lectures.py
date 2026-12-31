"""Synchronized Lecture Script routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..context import AppContext
from ..lecture_export import (
    export_lecture_html,
    export_lecture_markdown,
)
from ..raw_pdf_export import export_via_local_frontend_pdf
from ..models import (
    ExplanationBlock,
    LectureSelection,
    LectureStepCreate,
    LectureStepPatch,
    QuestionCreate,
)


def build_lectures_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    @router.get("/api/lectures")
    async def list_lectures(session_id: str | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id) if session_id else db.ensure_default_session()
        lecs = db.list_lectures(session_id=sess.id, page_id=page_id)
        return {"sessionId": sess.id, "lectures": [l.model_dump() for l in lecs]}

    @router.get("/api/lectures/active")
    async def get_active_lecture(session_id: str | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = page_id or sess.activePageId
        lec = db.get_active_lecture(sess.id, pid)
        if not lec:
            return {"lecture": None, "steps": []}
        steps = db.list_lecture_steps(lec.id)
        return {"lecture": lec.model_dump(), "steps": [s.model_dump() for s in steps]}

    @router.post("/api/lectures")
    async def create_lecture(payload: dict[str, Any]) -> dict[str, Any]:
        sess = db.get_session(payload.get("sessionId"))
        pid = payload.get("pageId") or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")
        title = str(payload.get("title") or "Bài giảng mới").strip()
        subject = str(payload.get("subject") or sess.subject).strip()
        summary = str(payload.get("summary") or "").strip()
        lec = db.create_lecture(sess.id, pid, title=title, subject=subject, summary=summary)
        hub.mark_agent_seen("idle")
        await hub.broadcast({"type": "lecture_created", "lecture": lec.model_dump()})
        return {"lecture": lec.model_dump(), "steps": []}

    @router.get("/api/lectures/{lecture_id}")
    async def get_lecture_detail(lecture_id: str) -> dict[str, Any]:
        try:
            lec = db.get_lecture(lecture_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        steps = db.list_lecture_steps(lecture_id)
        return {"lecture": lec.model_dump(), "steps": [s.model_dump() for s in steps]}

    @router.patch("/api/lectures/{lecture_id}/state")
    async def patch_lecture_state(lecture_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            sel = LectureSelection(**payload["lastSelection"]) if payload.get("lastSelection") else None
            lec = db.update_lecture_state(
                lecture_id,
                title=payload.get("title"),
                summary=payload.get("summary"),
                current_step_id=payload.get("currentStepId"),
                reading_mode=payload.get("readingMode"),
                scroll_y=payload.get("scrollY"),
                last_selection=sel,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "lecture_state_updated", "lecture": lec.model_dump()})
        return lec.model_dump()

    @router.post("/api/lectures/{lecture_id}/steps")
    async def add_lecture_step(lecture_id: str, step: LectureStepCreate) -> dict[str, Any]:
        try:
            created = db.add_lecture_step(lecture_id, step)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        hub.mark_agent_seen("idle")
        await hub.broadcast({"type": "lecture_step_added", "lectureId": lecture_id, "step": created.model_dump()})
        return created.model_dump()

    @router.patch("/api/lectures/{lecture_id}/steps/{step_id}")
    async def update_lecture_step(lecture_id: str, step_id: str, patch: LectureStepPatch) -> dict[str, Any]:
        try:
            updated = db.update_lecture_step(lecture_id, step_id, patch)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "lecture_step_updated", "lectureId": lecture_id, "step": updated.model_dump()})
        return updated.model_dump()

    @router.post("/api/lectures/{lecture_id}/steps/{step_id}/explanations")
    async def add_step_explanation(lecture_id: str, step_id: str, block: ExplanationBlock) -> dict[str, Any]:
        try:
            updated = db.append_step_explanation(lecture_id, step_id, block)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        hub.mark_agent_seen("idle")
        await hub.broadcast({"type": "lecture_step_updated", "lectureId": lecture_id, "step": updated.model_dump()})
        return updated.model_dump()

    @router.post("/api/lectures/{lecture_id}/steps/{step_id}/delta")
    async def stream_step_delta(lecture_id: str, step_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Broadcast live streaming narration or formula delta to connected classroom clients."""
        hub.mark_agent_seen("processing")
        event = {
            "type": "lecture_delta",
            "lectureId": lecture_id,
            "stepId": step_id,
            "field": str(payload.get("field") or "narration"),
            "delta": str(payload.get("delta") or ""),
            "replace": bool(payload.get("replace", False)),
            "done": bool(payload.get("done", False)),
        }
        await hub.broadcast(event)
        return {"ok": True}

    @router.delete("/api/lectures/{lecture_id}")
    async def delete_lecture(lecture_id: str) -> dict[str, Any]:
        deleted = db.delete_lecture(lecture_id)
        if not deleted:
            raise HTTPException(404, f"Lecture not found: {lecture_id}")
        await hub.broadcast({"type": "lecture_cleared", "lectureId": lecture_id})
        return {"ok": True, "deleted": lecture_id}

    @router.delete("/api/sessions/{session_id}/lectures")
    async def clear_session_lectures(session_id: str) -> dict[str, Any]:
        count = db.clear_session_lectures(session_id)
        await hub.broadcast({"type": "lecture_cleared", "sessionId": session_id, "count": count})
        return {"ok": True, "deletedCount": count}

    @router.post("/api/lectures/{lecture_id}/selection")
    async def save_lecture_selection(lecture_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        sel = LectureSelection(
            stepId=payload.get("stepId"),
            text=str(payload.get("text") or ""),
            actionType=str(payload.get("actionType") or "explain"),
        )
        try:
            lec = db.update_lecture_state(lecture_id, last_selection=sel)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

        if payload.get("enqueue", False) and sel.text:
            step_title = ""
            formulas: list[str] = []
            el_ids: list[str] = []
            if sel.stepId:
                try:
                    st = db.get_lecture_step(lecture_id, sel.stepId)
                    step_title = st.title
                    formulas = st.formulas
                    el_ids = st.elementIds
                except KeyError:
                    pass
            prompt = str(payload.get("prompt") or f"[{sel.actionType}] Giải thích đoạn: \"{sel.text[:160]}\"")
            q = db.create_question(
                lec.sessionId,
                lec.pageId,
                QuestionCreate(
                    prompt=prompt,
                    actionType=sel.actionType,
                    pageId=lec.pageId,
                    elementIds=el_ids,
                    contextText=f"Bài giảng: {lec.title} | Bước: {step_title}\nĐoạn chọn: {sel.text}",
                    mathSources=formulas,
                ),
            )
            await hub.broadcast({"type": "question_created", "question": q.model_dump()})
            return {"ok": True, "selection": sel.model_dump(), "question": q.model_dump()}

        return {"ok": True, "selection": sel.model_dump()}

    @router.get("/api/lectures/{lecture_id}/confusing")
    async def get_confusing_sections(lecture_id: str) -> dict[str, Any]:
        try:
            lec = db.get_lecture(lecture_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        steps = db.list_lecture_steps(lecture_id)
        confusing = [s.model_dump() for s in steps if s.status == "confusing" or s.bookmarked or s.userHighlights]
        return {"lectureId": lec.id, "title": lec.title, "items": confusing}

    @router.post("/api/lectures/{lecture_id}/export")
    async def export_lecture(lecture_id: str, request: Request, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        fmt = str(data.get("format") or "pdf").lower()
        try:
            lec = db.get_lecture(lecture_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        steps = db.list_lecture_steps(lecture_id)
        pages = db.list_pages(lec.sessionId)
        elements = []
        if pages:
            for p in pages:
                elements.extend(db.get_elements(p.id))
        else:
            elements = db.get_elements(lec.pageId)
        if fmt == "markdown" or fmt == "md":
            path = export_lecture_markdown(lec, steps, elements, pages)
        elif fmt == "html":
            path = export_lecture_html(lec, steps, elements, pages)
        else:
            try:
                path = await export_via_local_frontend_pdf(
                    str(request.base_url),
                    session_id=lec.sessionId,
                    board_pages=[],
                    teacher_only=False,
                    lecture_id=lec.id,
                    lecture_first=True,
                    output_name=f"lecture_{lec.id}_{fmt}.pdf",
                )
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(503, f"Không xuất được PDF bài giảng qua trình duyệt nội bộ: {exc}") from exc
        return {"ok": True, "format": fmt, "path": str(path), "url": f"/files/exports/{path.name}", "filename": path.name}

    return router
