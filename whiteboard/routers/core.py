"""Health, agent heartbeat, sessions, pages, and full board state routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from ..config import DEFAULT_HOST
from ..context import AppContext
from ..models import BBox, Viewport
from ..teaching import TeachingDirector


def build_core_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    @router.get("/api/health")
    async def health() -> dict[str, Any]:
        sess = db.latest_session()
        pending = len(db.list_questions(sess.id, status="pending")) if sess else 0
        return {
            "ok": True,
            "server": "running",
            "host": DEFAULT_HOST,
            "clients": hub.client_count,
            "agentBridgeSeenAt": hub.agent_bridge_seen_at,
            "agentStatus": "waiting" if pending > 0 and hub.agent_status == "idle" else hub.agent_status,
            "pendingQuestions": pending,
            "activeSessionId": sess.id if sess else None,
            "activePageId": sess.activePageId if sess else None,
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
        request = str(payload.get("learningRequest") or "").strip()[:4000]
        selected_subject = str(payload.get("subject") or "").strip()[:60]
        subject = selected_subject or "Tổng hợp"
        folder_id = payload.get("folderId")
        sess = db.create_session(title=title, subject=subject, folder_id=folder_id, organize=bool(request and selected_subject))
        pages = db.list_pages(sess.id)
        await hub.broadcast({"type": "session_created", "session": sess.model_dump()})
        return {"session": sess.model_dump(), "pages": [p.model_dump() for p in pages],
                "folderPath": db.get_folder_path(sess.folderId)}

    @router.get("/api/folders")
    async def list_folders() -> dict[str, Any]:
        return {"folders": [f.model_dump() for f in db.list_folders()]}

    @router.post("/api/folders")
    async def create_folder(payload: dict[str, Any]) -> dict[str, Any]:
        name = str(payload.get("name") or "Thư mục mới").strip()[:80]
        parent_id = payload.get("parentId")
        color = str(payload.get("color") or "#2563eb")
        try:
            folder = db.create_folder(name=name, parent_id=parent_id, color=color)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "folder_created", "folder": folder.model_dump()})
        return folder.model_dump()

    @router.patch("/api/folders/{folder_id}")
    async def patch_folder(folder_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            folder = db.update_folder(
                folder_id,
                name=payload.get("name"),
                color=payload.get("color"),
                parent_id=payload.get("parentId"),
                set_parent_id=("parentId" in payload),
                sort_order=payload.get("sortOrder"),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "folder_updated", "folder": folder.model_dump()})
        return folder.model_dump()

    @router.delete("/api/folders/{folder_id}")
    async def delete_folder(folder_id: str) -> dict[str, Any]:
        deleted = db.delete_folder(folder_id)
        if not deleted:
            raise HTTPException(404, f"Folder not found: {folder_id}")
        await hub.broadcast({"type": "folder_deleted", "folderId": folder_id})
        return {"ok": True, "deleted": folder_id}

    @router.get("/api/state")
    async def get_state(
        session_id: str | None = Query(default=None),
        page_id: str | None = Query(default=None),
        include_lecture: bool = False,
    ) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pages = db.list_pages(sess.id)
        if not pages:
            pages = [db.create_page(sess.id)]
        active_pid = page_id or sess.activePageId or pages[0].id
        if not any(p.id == active_pid for p in pages):
            active_pid = next((p.id for p in pages if p.id == sess.activePageId), pages[0].id)
        elements = db.get_elements(active_pid)
        questions = db.list_questions(sess.id)
        docs = db.list_documents(sess.id)
        state = {
            "session": sess.model_dump(),
            "pages": [p.model_dump() for p in pages],
            "activePageId": active_pid,
            "elements": [e.model_dump() for e in elements],
            "questions": [q.model_dump() for q in questions],
            "documents": docs,
            "agentStatus": hub.agent_status,
            "agentBridgeSeenAt": hub.agent_bridge_seen_at,
        }
        if include_lecture:
            state["activeLecture"] = db.active_lecture_content(sess.id, active_pid)
            tl = TeachingDirector(db).get_timeline(sess.id, active_pid)
            state["teachingTimeline"] = tl.to_dict() if tl else None
        return state

    @router.patch("/api/sessions/{session_id}")
    async def patch_session(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            vp = Viewport(**payload["viewport"]) if payload.get("viewport") else None
            box = BBox(**payload["selectionBox"]) if payload.get("selectionBox") else None
            sess = db.update_session(
                session_id,
                title=payload.get("title"),
                subject=payload.get("subject"),
                folder_id=payload.get("folderId"),
                set_folder_id=("folderId" in payload),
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

    @router.delete("/api/sessions/{session_id}")
    async def delete_session(session_id: str) -> dict[str, Any]:
        async with ctx.agent_mgr.lifecycle_lock:
            await ctx.agent_mgr.remove(session_id)
            deleted = db.delete_session(session_id)
            if not deleted:
                raise HTTPException(404, f"Session not found: {session_id}")
            fallback = db.latest_session()
        fallback_id = fallback.id if fallback else None
        await hub.broadcast({"type": "session_deleted", "sessionId": session_id, "fallbackSessionId": fallback_id})
        return {"ok": True, "deleted": session_id, "fallbackSessionId": fallback_id}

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
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        await hub.broadcast({"type": "page_updated", "page": page.model_dump()})
        return page.model_dump()

    @router.delete("/api/sessions/{session_id}/pages/{page_id}")
    async def delete_page(session_id: str, page_id: str) -> dict[str, Any]:
        async with ctx.agent_mgr.lifecycle_lock:
            try:
                db.get_session(session_id)
                agent = ctx.agent_mgr.get(session_id).snapshot()
                if agent.get("activeRequestId") or agent.get("queueLength"):
                    raise ValueError("Hãy đợi AI hoàn tất hoặc dừng yêu cầu đang chạy trước khi xóa trang.")
                fallback = db.delete_page(session_id, page_id)
            except KeyError as exc:
                raise HTTPException(404, str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
        event = {"type": "page_deleted", "sessionId": session_id, "pageId": page_id, "fallbackPageId": fallback}
        await hub.broadcast(event)
        return event

    return router
