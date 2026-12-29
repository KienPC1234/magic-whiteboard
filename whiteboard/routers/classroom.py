"""Persistent AI Classroom and bidirectional agent session routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from ..context import AppContext


def build_classroom_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub
    agent_mgr = ctx.agent_mgr

    @router.get("/api/classroom/status")
    async def classroom_status(session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        agent = agent_mgr.get(sess.id)
        return {"ok": True, "sessionId": sess.id, "agent": agent.snapshot()}

    @router.post("/api/classroom/start")
    async def classroom_start(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        agent = agent_mgr.get(sess.id)
        ok = await agent.ensure_started(resume=bool(data.get("resume", True)))
        return {"ok": ok, "agent": agent.snapshot()}

    @router.post("/api/classroom/stop")
    async def classroom_stop(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        agent = agent_mgr.get(sess.id)
        await agent.stop()
        return {"ok": True, "agent": agent.snapshot()}

    @router.post("/api/classroom/cancel")
    async def classroom_cancel(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        agent = agent_mgr.get(sess.id)
        return await agent.cancel_active()

    @router.get("/api/classroom/messages")
    async def classroom_messages(session_id: str | None = None, limit: int = 120) -> dict[str, Any]:
        sess = db.get_session(session_id)
        msgs = db.list_chat_messages(sess.id, limit=min(limit, 500))
        agent = agent_mgr.get(sess.id)
        return {"sessionId": sess.id, "messages": msgs, "agent": agent.snapshot()}

    @router.post("/api/classroom/chat")
    async def classroom_chat(payload: dict[str, Any]) -> dict[str, Any]:
        sess = db.get_session(payload.get("sessionId"))
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            raise HTTPException(400, "Empty prompt")
        agent = agent_mgr.get(sess.id)

        pid = payload.get("pageId") or sess.activePageId
        context: dict[str, Any] = dict(payload.get("context") or {})
        context.setdefault("pageId", pid)
        if not context.get("selectedIds") and sess.selectionIds:
            context["selectedIds"] = sess.selectionIds
        if not context.get("selectionBox") and sess.selectionBox:
            context["selectionBox"] = sess.selectionBox.model_dump()
        if pid and not context.get("mathSources") and context.get("selectedIds"):
            els = db.get_elements(pid)
            sel_set = set(context["selectedIds"])
            context["mathSources"] = [e.mathSource for e in els if e.id in sel_set and e.mathSource]
        lec = db.get_active_lecture(sess.id, pid)
        if lec:
            context.setdefault("lectureTitle", lec.title)
            context.setdefault("currentStepId", lec.currentStepId)
            if not context.get("highlightedText") and lec.lastSelection and lec.lastSelection.text:
                context["highlightedText"] = lec.lastSelection.text

        return await agent.enqueue_message(
            prompt,
            request_id=payload.get("requestId"),
            context=context,
            attachments=payload.get("attachments") or [],
        )

    @router.post("/api/classroom/status")
    async def classroom_set_status_api(payload: dict[str, Any]) -> dict[str, Any]:
        sess = db.get_session(payload.get("sessionId"))
        agent = agent_mgr.get(sess.id)
        status = str(payload.get("status") or "PROCESSING").upper()
        await agent.set_status(status, message=payload.get("message"), task=payload.get("task"))
        return {"ok": True, "agent": agent.snapshot()}

    @router.post("/api/classroom/visual-placeholder")
    async def classroom_visual_placeholder(payload: dict[str, Any]) -> dict[str, Any]:
        sess = db.get_session(payload.get("sessionId"))
        pid = payload.get("pageId") or sess.activePageId
        await hub.broadcast(
            {
                "type": "visual_placeholder",
                "sessionId": sess.id,
                "pageId": pid,
                "action": payload.get("action", "prepare"),
                "elementId": payload.get("elementId"),
                "label": payload.get("label", "Đang dựng đồ thị…"),
                "bbox": payload.get("bbox"),
            }
        )
        return {"ok": True}

    return router
