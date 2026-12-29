"""FastAPI + WebSocket real-time backend for the Collaborative AI Whiteboard.

Security model:
- Binds exclusively to 127.0.0.1 by default.
- Validates Host and Origin headers on mutating HTTP and WebSocket connections.
- Never executes arbitrary shell commands or serves files outside allowed directories.
"""

from __future__ import annotations

import base64
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .agent_manager import AgentSessionManager
from .db import (
    EXPORTS_DIR,
    SCREENSHOTS_DIR,
    UPLOADS_DIR,
    WORKSPACE_ROOT,
    WhiteboardDB,
    ensure_data_dirs,
)
from .layout import element_bbox, elements_in_bbox, estimate_text_box, find_free_spot
from .models import (
    AuthorType,
    BBox,
    BatchRequest,
    ElementCreate,
    ElementPatch,
    ElementStyle,
    ExplanationBlock,
    LectureSelection,
    LectureStepCreate,
    LectureStepPatch,
    QuestionCreate,
    TeacherPointer,
    Viewport,
    new_id,
    utc_now_iso,
)
from .lecture_export import export_lecture_html, export_lecture_markdown, export_lecture_pdf
from .pdf_service import export_page_annotations_to_pdf, import_pdf_to_images
from .screenshot import capture_live_screenshot, render_elements_fallback_png

SIMULATIONS_DIR = WORKSPACE_ROOT / "simulations"
LESSONS_DIR = WORKSPACE_ROOT / "lessons"
ENGINE_DIR = WORKSPACE_ROOT / "visualization-engine"
MEMORY_DIR = WORKSPACE_ROOT / "memory"
WEB_DIST_DIR = WORKSPACE_ROOT / "web" / "dist"

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def _is_local_host_header(host: str | None) -> bool:
    if not host:
        return True
    bare = host.split(":")[0].strip().lower()
    return bare in ALLOWED_HOSTS


def _is_local_origin(origin: str | None) -> bool:
    if not origin:
        # Allow non-browser local clients (CLI / MCP / httpx)
        return True
    low = origin.lower()
    return low.startswith("http://127.0.0.1") or low.startswith("http://localhost")


class ConnectionHub:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self.agent_bridge_seen_at: str | None = None
        self.agent_status: str = "idle"  # idle | processing | waiting

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._connections.discard(ws)

    @property
    def client_count(self) -> int:
        return len(self._connections)

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        raw = json.dumps(message, ensure_ascii=False)
        for ws in list(self._connections):
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections.discard(ws)


def create_app() -> FastAPI:
    ensure_data_dirs()
    db = WhiteboardDB()
    db.ensure_default_session()
    hub = ConnectionHub()
    agent_mgr = AgentSessionManager(db, hub.broadcast)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await agent_mgr.stop_all()

    app = FastAPI(title="AI Learning Whiteboard", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def localhost_security_middleware(request: Request, call_next):
        if not _is_local_host_header(request.headers.get("host")):
            return JSONResponse({"detail": "Forbidden host"}, status_code=403)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not _is_local_origin(request.headers.get("origin")):
                return JSONResponse({"detail": "Forbidden origin"}, status_code=403)
        return await call_next(request)

    def _mark_agent_seen(status: str | None = None) -> None:
        hub.agent_bridge_seen_at = utc_now_iso()
        if status:
            hub.agent_status = status

    # ------------------------------------------------------------------
    # Health & Status
    # ------------------------------------------------------------------
    @app.get("/api/health")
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

    @app.post("/api/agent/heartbeat")
    async def agent_heartbeat(status: str = "idle") -> dict[str, Any]:
        _mark_agent_seen(status)
        await hub.broadcast({"type": "agent_status", "status": hub.agent_status, "seenAt": hub.agent_bridge_seen_at})
        return {"ok": True, "status": hub.agent_status, "seenAt": hub.agent_bridge_seen_at}

    # ------------------------------------------------------------------
    # Sessions & Pages
    # ------------------------------------------------------------------
    @app.get("/api/sessions")
    async def list_sessions() -> list[dict[str, Any]]:
        return [s.model_dump() for s in db.list_sessions()]

    @app.post("/api/sessions")
    async def create_session(payload: dict[str, Any]) -> dict[str, Any]:
        title = str(payload.get("title") or "Phiên học mới").strip()[:120]
        subject = str(payload.get("subject") or "Toán học").strip()[:60]
        sess = db.create_session(title=title, subject=subject)
        pages = db.list_pages(sess.id)
        await hub.broadcast({"type": "session_created", "session": sess.model_dump()})
        return {"session": sess.model_dump(), "pages": [p.model_dump() for p in pages]}

    @app.get("/api/state")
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

    @app.patch("/api/sessions/{session_id}")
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

    @app.post("/api/sessions/{session_id}/pages")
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

    @app.patch("/api/pages/{page_id}")
    async def patch_page(page_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            page = db.update_page(page_id, title=payload.get("title"), background=payload.get("background"))
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "page_updated", "page": page.model_dump()})
        return page.model_dump()

    # ------------------------------------------------------------------
    # Elements & Batch Transactions
    # ------------------------------------------------------------------
    @app.get("/api/elements")
    async def list_elements(session_id: str | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = page_id or sess.activePageId
        if not pid:
            return {"elements": []}
        return {"sessionId": sess.id, "pageId": pid, "elements": [e.model_dump() for e in db.get_elements(pid)]}

    @app.post("/api/elements")
    async def create_element(el: ElementCreate, session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = el.pageId or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")
        if el.author == "agent":
            _mark_agent_seen("processing")
        created = db.add_element(sess.id, pid, el)
        await hub.broadcast({"type": "element_added", "element": created.model_dump()})
        return created.model_dump()

    @app.patch("/api/elements/{element_id}")
    async def patch_element(element_id: str, patch: ElementPatch, author: AuthorType = "student") -> dict[str, Any]:
        try:
            updated = db.update_element(element_id, patch, author=author)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "element_updated", "element": updated.model_dump()})
        return updated.model_dump()

    @app.delete("/api/elements/{element_id}")
    async def remove_element(element_id: str, author: AuthorType = "student") -> dict[str, Any]:
        try:
            res = db.delete_element(element_id, author=author)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "element_deleted", "id": element_id, "pageId": res["pageId"], "author": author})
        return res

    @app.post("/api/batch")
    async def apply_batch(req: BatchRequest) -> dict[str, Any]:
        sess = db.get_session(req.sessionId)
        pid = req.pageId or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")
        if req.author == "agent":
            _mark_agent_seen("processing")

        tx_id = req.transactionId or new_id("tx")
        existing = db.get_elements(pid)
        snapshot: list[dict[str, Any]] = []
        results: list[dict[str, Any]] = []
        broadcast_events: list[dict[str, Any]] = []

        for item in req.actions:
            op = item.op
            if op == "add" and item.element is not None:
                el_create = item.element.model_copy(deep=True)
                el_create.author = item.author or req.author
                el_create.pageId = el_create.pageId or pid
                # Smart size & non-overlapping auto-placement
                if el_create.type in ("text", "formula", "sticky") and (el_create.width == 120.0 and el_create.height == 40.0):
                    tw, th = estimate_text_box(el_create.mathSource or el_create.content, el_create.style.fontSize, el_create.type == "formula")
                    el_create.width = tw
                    el_create.height = th
                if item.autoPlaceNear is not None:
                    fx, fy = find_free_spot(existing, el_create.width, el_create.height, anchor=item.autoPlaceNear)
                    el_create.x = fx
                    el_create.y = fy
                created = db.add_element(sess.id, el_create.pageId, el_create, transaction_id=tx_id, record_transaction=False)
                existing.append(created)
                snapshot.append({"id": created.id, "before": None, "beforeDeleted": True, "after": created.model_dump(), "afterDeleted": False})
                results.append({"op": "add", "id": created.id, "element": created.model_dump()})
                broadcast_events.append({"type": "element_added", "element": created.model_dump()})

            elif op == "update" and item.id and item.patch is not None:
                before = db.get_element(item.id)
                if not before:
                    results.append({"op": "update", "id": item.id, "error": "not_found"})
                    continue
                updated = db.update_element(item.id, item.patch, author=item.author or req.author, transaction_id=tx_id, record_transaction=False)
                snapshot.append({"id": updated.id, "before": before.model_dump(), "beforeDeleted": False, "after": updated.model_dump(), "afterDeleted": False})
                results.append({"op": "update", "id": updated.id, "element": updated.model_dump()})
                broadcast_events.append({"type": "element_updated", "element": updated.model_dump()})

            elif op == "move" and item.id:
                before = db.get_element(item.id)
                if not before:
                    results.append({"op": "move", "id": item.id, "error": "not_found"})
                    continue
                patch = ElementPatch(x=item.x, y=item.y)
                updated = db.update_element(item.id, patch, author=item.author or req.author, transaction_id=tx_id, record_transaction=False)
                snapshot.append({"id": updated.id, "before": before.model_dump(), "beforeDeleted": False, "after": updated.model_dump(), "afterDeleted": False})
                results.append({"op": "move", "id": updated.id, "element": updated.model_dump()})
                broadcast_events.append({"type": "element_updated", "element": updated.model_dump()})

            elif op == "delete" and item.id:
                before = db.get_element(item.id)
                if not before:
                    results.append({"op": "delete", "id": item.id, "error": "not_found"})
                    continue
                db.delete_element(item.id, author=item.author or req.author, transaction_id=tx_id, record_transaction=False)
                snapshot.append({"id": item.id, "before": before.model_dump(), "beforeDeleted": False, "after": before.model_dump(), "afterDeleted": True})
                results.append({"op": "delete", "id": item.id, "deleted": True})
                broadcast_events.append({"type": "element_deleted", "id": item.id, "pageId": pid, "author": req.author})

            elif op == "highlight":
                hx = item.x if item.x is not None else 100.0
                hy = item.y if item.y is not None else 100.0
                hw = item.width if item.width is not None else 120.0
                hh = item.height if item.height is not None else 44.0
                el_create = ElementCreate(
                    pageId=pid,
                    type="shape",
                    shapeType="rect",
                    author=item.author or req.author,
                    x=hx,
                    y=hy,
                    width=hw,
                    height=hh,
                    style=ElementStyle(strokeColor="#ea580c", fillColor="rgba(251, 146, 60, 0.22)", strokeWidth=2.0, opacity=0.9, rounded=True),
                    meta={"isHighlightBox": True},
                )
                created = db.add_element(sess.id, pid, el_create, transaction_id=tx_id, record_transaction=False)
                existing.append(created)
                snapshot.append({"id": created.id, "before": None, "beforeDeleted": True, "after": created.model_dump(), "afterDeleted": False})
                results.append({"op": "highlight", "id": created.id, "element": created.model_dump()})
                broadcast_events.append({"type": "element_added", "element": created.model_dump()})

            elif op == "focus":
                fx = item.x if item.x is not None else 0.0
                fy = item.y if item.y is not None else 0.0
                fw = item.width if item.width is not None else 400.0
                fh = item.height if item.height is not None else 250.0
                broadcast_events.append({"type": "focus_region", "pageId": pid, "bbox": {"x": fx, "y": fy, "width": fw, "height": fh}})
                results.append({"op": "focus", "bbox": {"x": fx, "y": fy, "width": fw, "height": fh}})

            elif op == "answer_question" and item.questionId:
                try:
                    q = db.update_question(item.questionId, "answered", item.response or "")
                    broadcast_events.append({"type": "question_updated", "question": q.model_dump()})
                    results.append({"op": "answer_question", "id": q.id, "status": "answered"})
                except KeyError:
                    results.append({"op": "answer_question", "id": item.questionId, "error": "not_found"})

        db.record_transaction(tx_id, sess.id, pid, req.author, req.label, snapshot)
        if req.author == "agent":
            _mark_agent_seen("idle")

        for ev in broadcast_events:
            await hub.broadcast(ev)

        return {"ok": True, "transactionId": tx_id, "pageId": pid, "results": results}

    # ------------------------------------------------------------------
    # Author-Scoped Undo / Redo
    # ------------------------------------------------------------------
    @app.post("/api/undo")
    async def undo_action(session_id: str | None = None, author: AuthorType | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        res = db.undo_last(sess.id, author=author, page_id=page_id)
        if not res:
            return {"ok": False, "message": "Không còn thao tác để hoàn tác"}
        elements = [e.model_dump() for e in db.get_elements(res["pageId"])]
        await hub.broadcast({"type": "page_elements_replaced", "pageId": res["pageId"], "elements": elements, "reason": "undo", "author": res["author"]})
        return {"ok": True, **res}

    @app.post("/api/redo")
    async def redo_action(session_id: str | None = None, author: AuthorType | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        res = db.redo_last(sess.id, author=author, page_id=page_id)
        if not res:
            return {"ok": False, "message": "Không còn thao tác để làm lại"}
        elements = [e.model_dump() for e in db.get_elements(res["pageId"])]
        await hub.broadcast({"type": "page_elements_replaced", "pageId": res["pageId"], "elements": elements, "reason": "redo", "author": res["author"]})
        return {"ok": True, **res}

    # ------------------------------------------------------------------
    # Selection, Spatial Context, Teacher Pointer, Events
    # ------------------------------------------------------------------
    @app.get("/api/selection")
    async def get_selection(session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = sess.activePageId
        elements = db.get_elements(pid) if pid else []
        selected = [e for e in elements if e.id in set(sess.selectionIds)]
        if sess.selectionBox and not selected:
            selected = elements_in_bbox(elements, sess.selectionBox, margin=10.0)
        return {
            "sessionId": sess.id,
            "pageId": pid,
            "viewport": sess.viewport.model_dump(),
            "selectionIds": sess.selectionIds,
            "selectionBox": sess.selectionBox.model_dump() if sess.selectionBox else None,
            "selectedElements": [e.model_dump() for e in selected],
            "freeSpotRight": (
                find_free_spot(elements, 280, 120, anchor=sess.selectionBox)
                if sess.selectionBox
                else find_free_spot(elements, 280, 120, anchor=element_bbox(selected[0]) if selected else None)
            ),
        }

    @app.get("/api/changes")
    async def get_changes(session_id: str | None = None, limit: int = 50, since_id: int = 0) -> dict[str, Any]:
        sess = db.get_session(session_id)
        events = db.get_events(sess.id, limit=min(limit, 500), since_id=since_id)
        return {"sessionId": sess.id, "events": [e.model_dump() for e in events]}

    @app.post("/api/pointer")
    async def move_pointer(ptr: TeacherPointer) -> dict[str, Any]:
        _mark_agent_seen("processing")
        await hub.broadcast({"type": "teacher_pointer", "pointer": ptr.model_dump()})
        return {"ok": True}

    # ------------------------------------------------------------------
    # Ask AI Question Queue
    # ------------------------------------------------------------------
    @app.get("/api/questions")
    async def list_questions(session_id: str | None = None, status: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        qs = db.list_questions(sess.id, status=status)
        return {"sessionId": sess.id, "questions": [q.model_dump() for q in qs]}

    @app.post("/api/questions")
    async def create_question(q: QuestionCreate, session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = q.pageId or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")
        # Enrich context automatically from elements in selection/bbox
        elements = db.get_elements(pid)
        related = [e for e in elements if e.id in set(q.elementIds)]
        if q.bbox:
            for e in elements_in_bbox(elements, q.bbox, margin=16.0):
                if e.id not in {r.id for r in related}:
                    related.append(e)
        if not q.contextText:
            q.contextText = "\n".join(filter(None, [(e.mathSource or e.content) for e in related]))
        if not q.mathSources:
            q.mathSources = [e.mathSource for e in related if e.mathSource]
        if not q.elementIds:
            q.elementIds = [e.id for e in related]

        rec = db.create_question(sess.id, pid, q)
        await hub.broadcast({"type": "question_created", "question": rec.model_dump()})
        return rec.model_dump()

    @app.patch("/api/questions/{question_id}")
    async def update_question(question_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        status = str(payload.get("status") or "answered")
        response = payload.get("agentResponse") or payload.get("response")
        try:
            rec = db.update_question(question_id, status=status, response=response)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "question_updated", "question": rec.model_dump()})
        return rec.model_dump()

    # ------------------------------------------------------------------
    # Screenshot (live browser or Pillow fallback) + Region
    # ------------------------------------------------------------------
    @app.post("/api/screenshot")
    async def take_screenshot(request: Request, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        pid = data.get("pageId") or sess.activePageId
        region_dict = data.get("region")
        region = BBox(**region_dict) if isinstance(region_dict, dict) else None

        # Prefer live canvas dataURL if frontend pushes one
        if data.get("dataUrl") and str(data["dataUrl"]).startswith("data:image/png;base64,"):
            b64 = str(data["dataUrl"]).split(",", 1)[1]
            out = SCREENSHOTS_DIR / f"canvas_{new_id('shot')}.png"
            out.write_bytes(base64.b64decode(b64))
            return {"ok": True, "path": str(out), "url": f"/files/screenshots/{out.name}", "engine": "canvas"}

        live_url = str(request.base_url)
        live = await capture_live_screenshot(live_url, region=None)
        if live is not None:
            return {"ok": True, "path": str(live), "url": f"/files/screenshots/{live.name}", "engine": "playwright"}

        elements = db.get_elements(pid) if pid else []
        out = render_elements_fallback_png(elements, region=region)
        return {"ok": True, "path": str(out), "url": f"/files/screenshots/{out.name}", "engine": "pillow-fallback"}

    # ------------------------------------------------------------------
    # Synchronized Lecture Script API
    # ------------------------------------------------------------------
    @app.get("/api/lectures")
    async def list_lectures(session_id: str | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id) if session_id else db.ensure_default_session()
        lecs = db.list_lectures(session_id=sess.id, page_id=page_id)
        return {"sessionId": sess.id, "lectures": [l.model_dump() for l in lecs]}

    @app.get("/api/lectures/active")
    async def get_active_lecture(session_id: str | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = page_id or sess.activePageId
        lec = db.get_active_lecture(sess.id, pid)
        if not lec:
            return {"lecture": None, "steps": []}
        steps = db.list_lecture_steps(lec.id)
        return {"lecture": lec.model_dump(), "steps": [s.model_dump() for s in steps]}

    @app.post("/api/lectures")
    async def create_lecture(payload: dict[str, Any]) -> dict[str, Any]:
        sess = db.get_session(payload.get("sessionId"))
        pid = payload.get("pageId") or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")
        title = str(payload.get("title") or "Bài giảng mới").strip()
        subject = str(payload.get("subject") or sess.subject).strip()
        summary = str(payload.get("summary") or "").strip()
        lec = db.create_lecture(sess.id, pid, title=title, subject=subject, summary=summary)
        _mark_agent_seen("idle")
        await hub.broadcast({"type": "lecture_created", "lecture": lec.model_dump()})
        return {"lecture": lec.model_dump(), "steps": []}

    @app.get("/api/lectures/{lecture_id}")
    async def get_lecture_detail(lecture_id: str) -> dict[str, Any]:
        try:
            lec = db.get_lecture(lecture_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        steps = db.list_lecture_steps(lecture_id)
        return {"lecture": lec.model_dump(), "steps": [s.model_dump() for s in steps]}

    @app.patch("/api/lectures/{lecture_id}/state")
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

    @app.post("/api/lectures/{lecture_id}/steps")
    async def add_lecture_step(lecture_id: str, step: LectureStepCreate) -> dict[str, Any]:
        try:
            created = db.add_lecture_step(lecture_id, step)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        _mark_agent_seen("idle")
        await hub.broadcast({"type": "lecture_step_added", "lectureId": lecture_id, "step": created.model_dump()})
        return created.model_dump()

    @app.patch("/api/lectures/{lecture_id}/steps/{step_id}")
    async def update_lecture_step(lecture_id: str, step_id: str, patch: LectureStepPatch) -> dict[str, Any]:
        try:
            updated = db.update_lecture_step(lecture_id, step_id, patch)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "lecture_step_updated", "lectureId": lecture_id, "step": updated.model_dump()})
        return updated.model_dump()

    @app.post("/api/lectures/{lecture_id}/steps/{step_id}/explanations")
    async def add_step_explanation(lecture_id: str, step_id: str, block: ExplanationBlock) -> dict[str, Any]:
        try:
            updated = db.append_step_explanation(lecture_id, step_id, block)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        _mark_agent_seen("idle")
        await hub.broadcast({"type": "lecture_step_updated", "lectureId": lecture_id, "step": updated.model_dump()})
        return updated.model_dump()

    @app.post("/api/lectures/{lecture_id}/selection")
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

        # Optionally also queue into existing Ask AI queue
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

    @app.get("/api/lectures/{lecture_id}/confusing")
    async def get_confusing_sections(lecture_id: str) -> dict[str, Any]:
        try:
            lec = db.get_lecture(lecture_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        steps = db.list_lecture_steps(lecture_id)
        confusing = [s.model_dump() for s in steps if s.status == "confusing" or s.bookmarked or s.userHighlights]
        return {"lectureId": lec.id, "title": lec.title, "items": confusing}

    @app.post("/api/lectures/{lecture_id}/export")
    async def export_lecture(lecture_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        fmt = str(data.get("format") or "pdf").lower()
        try:
            lec = db.get_lecture(lecture_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        steps = db.list_lecture_steps(lecture_id)
        elements = db.get_elements(lec.pageId)
        if fmt == "markdown" or fmt == "md":
            path = export_lecture_markdown(lec, steps)
        elif fmt == "html":
            path = export_lecture_html(lec, steps, elements)
        else:
            path = await export_lecture_pdf(lec, steps, elements)
        return {"ok": True, "format": fmt, "path": str(path), "url": f"/files/exports/{path.name}", "filename": path.name}

    # ------------------------------------------------------------------
    # Persistent AI Classroom & Bidirectional Agent Session API
    # ------------------------------------------------------------------
    @app.get("/api/classroom/status")
    async def classroom_status(session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        agent = agent_mgr.get(sess.id)
        return {"ok": True, "sessionId": sess.id, "agent": agent.snapshot()}

    @app.post("/api/classroom/start")
    async def classroom_start(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        agent = agent_mgr.get(sess.id)
        ok = await agent.ensure_started(resume=bool(data.get("resume", True)))
        return {"ok": ok, "agent": agent.snapshot()}

    @app.post("/api/classroom/stop")
    async def classroom_stop(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        agent = agent_mgr.get(sess.id)
        await agent.stop()
        return {"ok": True, "agent": agent.snapshot()}

    @app.post("/api/classroom/cancel")
    async def classroom_cancel(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        agent = agent_mgr.get(sess.id)
        return await agent.cancel_active()

    @app.get("/api/classroom/messages")
    async def classroom_messages(session_id: str | None = None, limit: int = 120) -> dict[str, Any]:
        sess = db.get_session(session_id)
        msgs = db.list_chat_messages(sess.id, limit=min(limit, 500))
        agent = agent_mgr.get(sess.id)
        return {"sessionId": sess.id, "messages": msgs, "agent": agent.snapshot()}

    @app.post("/api/classroom/chat")
    async def classroom_chat(payload: dict[str, Any]) -> dict[str, Any]:
        sess = db.get_session(payload.get("sessionId"))
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            raise HTTPException(400, "Empty prompt")
        agent = agent_mgr.get(sess.id)

        # Build concise context delta from live session & active lecture
        pid = payload.get("pageId") or sess.activePageId
        ctx: dict[str, Any] = dict(payload.get("context") or {})
        ctx.setdefault("pageId", pid)
        if not ctx.get("selectedIds") and sess.selectionIds:
            ctx["selectedIds"] = sess.selectionIds
        if not ctx.get("selectionBox") and sess.selectionBox:
            ctx["selectionBox"] = sess.selectionBox.model_dump()
        if pid and not ctx.get("mathSources") and ctx.get("selectedIds"):
            els = db.get_elements(pid)
            sel_set = set(ctx["selectedIds"])
            ctx["mathSources"] = [e.mathSource for e in els if e.id in sel_set and e.mathSource]
        lec = db.get_active_lecture(sess.id, pid)
        if lec:
            ctx.setdefault("lectureTitle", lec.title)
            ctx.setdefault("currentStepId", lec.currentStepId)
            if not ctx.get("highlightedText") and lec.lastSelection and lec.lastSelection.text:
                ctx["highlightedText"] = lec.lastSelection.text

        return await agent.enqueue_message(
            prompt,
            request_id=payload.get("requestId"),
            context=ctx,
            attachments=payload.get("attachments") or [],
        )

    @app.post("/api/classroom/status")
    async def classroom_set_status_api(payload: dict[str, Any]) -> dict[str, Any]:
        sess = db.get_session(payload.get("sessionId"))
        agent = agent_mgr.get(sess.id)
        status = str(payload.get("status") or "PROCESSING").upper()
        message = payload.get("message")
        task = payload.get("task")
        await agent.set_status(status, message=message, task=task)
        return {"ok": True, "agent": agent.snapshot()}

    @app.post("/api/classroom/visual-placeholder")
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

    # ------------------------------------------------------------------
    # Document Import (PDF / Images) & Export
    # ------------------------------------------------------------------
    @app.post("/api/documents/import")
    async def import_document(file: UploadFile = File(...), session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        filename = Path(file.filename or "upload.bin").name
        ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
        content = await file.read()
        if len(content) > 50 * 1024 * 1024:
            raise HTTPException(413, "File too large (max 50MB)")

        if ext == "pdf":
            info = import_pdf_to_images(content, filename)
            db.save_document_meta(
                info["docId"], sess.id, filename, info["storedPath"], "application/pdf", info["pageCount"], info["extractedText"]
            )
            created_pages: list[dict[str, Any]] = []
            for p_meta in info["pages"]:
                pg = db.create_page(
                    sess.id,
                    title=f"{filename} - Tr.{p_meta['pageNumber']}",
                    background="blank",
                    document_id=info["docId"],
                    document_page=p_meta["pageNumber"],
                    activate=(p_meta["pageNumber"] == 1),
                )
                bg_el = ElementCreate(
                    pageId=pg.id,
                    type="pdf_page",
                    author="system",
                    x=60.0,
                    y=40.0,
                    width=p_meta["width"],
                    height=p_meta["height"],
                    zIndex=0,
                    content=p_meta["imageUrl"],
                    locked=True,
                    meta={"documentId": info["docId"], "pageNumber": p_meta["pageNumber"]},
                )
                db.add_element(sess.id, pg.id, bg_el, record_transaction=False)
                created_pages.append(pg.model_dump())
            await hub.broadcast({"type": "document_imported", "documentId": info["docId"], "pages": created_pages})
            return {"ok": True, "documentId": info["docId"], "filename": filename, "pageCount": info["pageCount"], "pages": created_pages}

        if ext in ("png", "jpg", "jpeg", "webp", "svg"):
            doc_id = new_id("img")
            img_dir = UPLOADS_DIR / doc_id
            img_dir.mkdir(parents=True, exist_ok=True)
            img_path = img_dir / filename
            img_path.write_bytes(content)
            url = f"/files/uploads/{doc_id}/{filename}"
            pid = sess.activePageId or db.create_page(sess.id).id
            el = ElementCreate(
                pageId=pid,
                type="image",
                author="student",
                x=140.0,
                y=120.0,
                width=420.0,
                height=300.0,
                content=url,
                meta={"filename": filename},
            )
            created = db.add_element(sess.id, pid, el)
            await hub.broadcast({"type": "element_added", "element": created.model_dump()})
            return {"ok": True, "url": url, "element": created.model_dump()}

        raise HTTPException(400, f"Unsupported file type: .{ext}")

    @app.post("/api/export/pdf")
    async def export_pdf(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        mode = data.get("mode", "current")  # current | all | teacher_only
        pages = db.list_pages(sess.id)
        if mode == "current":
            target_pid = data.get("pageId") or sess.activePageId
            pages = [p for p in pages if p.id == target_pid]

        src_pdf: str | None = None
        page_bundle: list[tuple[int | None, list[Any]]] = []
        for p in pages:
            els = db.get_elements(p.id)
            if mode == "teacher_only":
                els = [e for e in els if e.author in ("agent", "system")]
            if p.documentId and src_pdf is None:
                doc = db.get_document(p.documentId)
                if doc:
                    src_pdf = doc["storedPath"]
            page_bundle.append((p.documentPage, els))

        out_path = export_page_annotations_to_pdf(src_pdf, page_bundle)
        return {"ok": True, "path": str(out_path), "url": f"/files/exports/{out_path.name}", "filename": out_path.name}

    @app.get("/api/export/json")
    async def export_json(session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pages = db.list_pages(sess.id)
        return {
            "session": sess.model_dump(),
            "pages": [
                {"page": p.model_dump(), "elements": [e.model_dump() for e in db.get_elements(p.id)]}
                for p in pages
            ],
            "questions": [q.model_dump() for q in db.list_questions(sess.id)],
            "events": [ev.model_dump() for ev in db.get_events(sess.id, limit=500)],
        }

    # ------------------------------------------------------------------
    # Learning Memory (read-only view of memory/*.md)
    # ------------------------------------------------------------------
    MEMORY_FILES = (
        ("learner-profile.md", "Hồ sơ người học"),
        ("learning-progress.md", "Tiến độ học tập"),
        ("knowledge-gaps.md", "Lỗ hổng kiến thức"),
        ("mistakes.md", "Lỗi sai thường gặp"),
        ("review-schedule.md", "Lịch ôn tập ngắt quãng"),
    )

    @app.get("/api/memory")
    async def get_learning_memory() -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for filename, label in MEMORY_FILES:
            path = MEMORY_DIR / filename
            if not path.is_file():
                continue
            content = path.read_text(encoding="utf-8")
            items.append(
                {
                    "id": filename,
                    "filename": filename,
                    "title": label,
                    "content": content,
                    "empty": "(Chưa có dữ liệu)" in content,
                }
            )
        return {"ok": True, "items": items}

    @app.put("/api/memory/{filename}")
    async def save_learning_memory(filename: str, payload: dict[str, Any]) -> dict[str, Any]:
        allowed = dict(MEMORY_FILES)
        if filename not in allowed:
            raise HTTPException(400, f"Invalid memory file: {filename}")
        content = str(payload.get("content") if "content" in payload else "")
        if len(content) > 200_000:
            raise HTTPException(413, "Memory file content too large")
        MEMORY_DIR.mkdir(parents=True, exist_ok=True)
        path = MEMORY_DIR / filename
        path.write_text(content, encoding="utf-8")
        return {
            "ok": True,
            "item": {
                "id": filename,
                "filename": filename,
                "title": allowed[filename],
                "content": content,
                "empty": "(Chưa có dữ liệu)" in content,
            },
        }

    # ------------------------------------------------------------------
    # WebSocket Realtime Sync
    # ------------------------------------------------------------------
    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        if not _is_local_origin(ws.headers.get("origin")):
            await ws.close(code=1008)
            return
        await hub.connect(ws)
        try:
            await ws.send_text(json.dumps({"type": "connected", "clients": hub.client_count, "agentStatus": hub.agent_status}))
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                mtype = msg.get("type")
                if mtype == "ping":
                    await ws.send_text(json.dumps({"type": "pong"}))
                elif mtype == "laser":
                    await hub.broadcast({"type": "laser", "x": msg.get("x"), "y": msg.get("y"), "pageId": msg.get("pageId")})
                elif mtype == "viewport":
                    sid = msg.get("sessionId")
                    vp = msg.get("viewport")
                    if sid and isinstance(vp, dict):
                        db.update_session(sid, viewport=Viewport(**vp))
        except WebSocketDisconnect:
            hub.disconnect(ws)
        except Exception:
            hub.disconnect(ws)

    # ------------------------------------------------------------------
    # Static Asset Mounts
    # ------------------------------------------------------------------
    app.mount("/files/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
    app.mount("/files/screenshots", StaticFiles(directory=str(SCREENSHOTS_DIR)), name="screenshots")
    app.mount("/files/exports", StaticFiles(directory=str(EXPORTS_DIR)), name="exports")
    if SIMULATIONS_DIR.exists():
        app.mount("/simulations", StaticFiles(directory=str(SIMULATIONS_DIR), html=True), name="simulations")
    if ENGINE_DIR.exists():
        app.mount("/engine", StaticFiles(directory=str(ENGINE_DIR)), name="engine")
    if LESSONS_DIR.exists():
        app.mount("/lessons", StaticFiles(directory=str(LESSONS_DIR), html=True), name="lessons")

    if WEB_DIST_DIR.exists():
        assets_dir = WEB_DIST_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            target = (WEB_DIST_DIR / full_path).resolve()
            if full_path and target.is_file() and str(target).startswith(str(WEB_DIST_DIR.resolve())):
                return FileResponse(str(target))
            return FileResponse(str(WEB_DIST_DIR / "index.html"))
    else:
        @app.get("/")
        async def root_notice():
            return {"ok": True, "message": "Whiteboard backend running. Build frontend in web/ with `npm run build`."}

    return app


app = create_app()
