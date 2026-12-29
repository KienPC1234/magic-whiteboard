"""Health, agent heartbeat, sessions, pages, and full board state routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from ..context import AppContext
from ..models import BBox, Viewport


def build_core_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    @router.get("/api/health")
    async def health() -> dict[str, Any]:
        sess = db.ensure_default_session()
        pending = len(db.list_questions(sess.id, status="pending"))
        return {
            "ok": True,
            "server": "running",
            "host": "127.0.0.1",
            "clients": hub.client_count,
            "agentBridgeSeenAt": hub.agent_bridge_seen_at,
            "agentStatus": "waiting" if pending > 0 and hub.agent_status == "idle" else hub.agent_status,
            "pendingQuestions": pending,
            "activeSessionId": sess.id,
            "activePageId": sess.activePageId,
        }

    @router.post("/api/agent/heartbeat")
    async def agent_heartbeat(status: str = "idle") -> dict[str, Any]:
        hub.mark_agent_seen(status)
        await hub.broadcast({"type": "agent_status", "status": hub.agent_status, "seenAt": hub.agent_bridge_seen_at})
        return {"ok": True, "status": hub.agent_status, "seenAt": hub.agent_bridge_seen_at}

    @router.get("/api/sessions")
    async def list_sessions() -> list[dict[str, Any]]:
        return [s.model_dump() for s in db.list_sessions()]

    @router.post("/api/sessions")
    async def create_session(payload: dict[str, Any]) -> dict[str, Any]:
        title = str(payload.get("title") or "Phiên học mới").strip()[:120]
        subject = str(payload.get("subject") or "Toán học").strip()[:60]
        sess = db.create_session(title=title, subject=subject)
        pages = db.list_pages(sess.id)
        await hub.broadcast({"type": "session_created", "session": sess.model_dump()})
        return {"session": sess.model_dump(), "pages": [p.model_dump() for p in pages]}

    @router.get("/api/state")
    async def get_state(session_id: str | None = Query(default=None), page_id: str | None = Query(default=None)) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pages = db.list_pages(sess.id)
        if not pages:
            pages = [db.create_page(sess.id)]
        active_pid = page_id or sess.activePageId or pages[0].id
        if not any(p.id == active_pid for p in pages):
            active_pid = pages[0].id
        elements = db.get_elements(active_pid)
        questions = db.list_questions(sess.id)
        docs = db.list_documents(sess.id)
        return {
            "session": sess.model_dump(),
            "pages": [p.model_dump() for p in pages],
            "activePageId": active_pid,
            "elements": [e.model_dump() for e in elements],
            "questions": [q.model_dump() for q in questions],
            "documents": docs,
            "agentStatus": hub.agent_status,
            "agentBridgeSeenAt": hub.agent_bridge_seen_at,
        }

    @router.patch("/api/sessions/{session_id}")
    async def patch_session(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            vp = Viewport(**payload["viewport"]) if "viewport" in payload and payload["viewport"] else None
            box = BBox(**payload["selectionBox"]) if payload.get("selectionBox") else None
            sess = db.update_session(
                session_id,
                title=payload.get("title"),
                subject=payload.get("subject"),
                active_page_id=payload.get("activePageId"),
                viewport=vp,
                selection_ids=payload.get("selectionIds"),
                selection_box=box,
                clear_selection_box=("selectionBox" in payload and payload["selectionBox"] is None),
                theme=payload.get("theme"),
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "session_updated", "session": sess.model_dump()})
        return sess.model_dump()

    @router.post("/api/sessions/{session_id}/pages")
    async def add_page(session_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        page = db.create_page(
            session_id,
            title=data.get("title"),
            background=data.get("background", "grid"),
            activate=bool(data.get("activate", True)),
        )
        await hub.broadcast({"type": "page_created", "page": page.model_dump(), "activate": bool(data.get("activate", True))})
        return page.model_dump()

    @router.patch("/api/pages/{page_id}")
    async def patch_page(page_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            page = db.update_page(page_id, title=payload.get("title"), background=payload.get("background"))
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "page_updated", "page": page.model_dump()})
        return page.model_dump()

    return router
