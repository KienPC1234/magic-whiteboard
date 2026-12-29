"""Elements, batch transactions, undo/redo, selection, questions, and screenshot routes."""

from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..context import AppContext
from ..db import SCREENSHOTS_DIR
from ..layout import element_bbox, elements_in_bbox, estimate_text_box, find_free_spot
from ..models import (
    AuthorType,
    BBox,
    BatchRequest,
    ElementCreate,
    ElementPatch,
    ElementStyle,
    QuestionCreate,
    TeacherPointer,
    new_id,
)
from ..screenshot import capture_live_screenshot, render_elements_fallback_png


def build_board_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    @router.get("/api/elements")
    async def list_elements(session_id: str | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = page_id or sess.activePageId
        if not pid:
            return {"elements": []}
        return {"sessionId": sess.id, "pageId": pid, "elements": [e.model_dump() for e in db.get_elements(pid)]}

    @router.post("/api/elements")
    async def create_element(el: ElementCreate, session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = el.pageId or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")
        if el.author == "agent":
            hub.mark_agent_seen("processing")
        created = db.add_element(sess.id, pid, el)
        await hub.broadcast({"type": "element_added", "element": created.model_dump()})
        return created.model_dump()

    @router.patch("/api/elements/{element_id}")
    async def patch_element(element_id: str, patch: ElementPatch, author: AuthorType = "student") -> dict[str, Any]:
        try:
            updated = db.update_element(element_id, patch, author=author)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "element_updated", "element": updated.model_dump()})
        return updated.model_dump()

    @router.delete("/api/elements/{element_id}")
    async def remove_element(element_id: str, author: AuthorType = "student") -> dict[str, Any]:
        try:
            res = db.delete_element(element_id, author=author)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "element_deleted", "id": element_id, "pageId": res["pageId"], "author": author})
        return res

    @router.post("/api/batch")
    async def apply_batch(req: BatchRequest) -> dict[str, Any]:
        sess = db.get_session(req.sessionId)
        pid = req.pageId or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")
        if req.author == "agent":
            hub.mark_agent_seen("processing")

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
            hub.mark_agent_seen("idle")

        for ev in broadcast_events:
            await hub.broadcast(ev)

        return {"ok": True, "transactionId": tx_id, "pageId": pid, "results": results}

    @router.post("/api/undo")
    async def undo_action(session_id: str | None = None, author: AuthorType | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        res = db.undo_last(sess.id, author=author, page_id=page_id)
        if not res:
            return {"ok": False, "message": "Không còn thao tác để hoàn tác"}
        elements = [e.model_dump() for e in db.get_elements(res["pageId"])]
        await hub.broadcast({"type": "page_elements_replaced", "pageId": res["pageId"], "elements": elements, "reason": "undo", "author": res["author"]})
        return {"ok": True, **res}

    @router.post("/api/redo")
    async def redo_action(session_id: str | None = None, author: AuthorType | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        res = db.redo_last(sess.id, author=author, page_id=page_id)
        if not res:
            return {"ok": False, "message": "Không còn thao tác để làm lại"}
        elements = [e.model_dump() for e in db.get_elements(res["pageId"])]
        await hub.broadcast({"type": "page_elements_replaced", "pageId": res["pageId"], "elements": elements, "reason": "redo", "author": res["author"]})
        return {"ok": True, **res}

    @router.get("/api/selection")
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

    @router.get("/api/changes")
    async def get_changes(session_id: str | None = None, limit: int = 50, since_id: int = 0) -> dict[str, Any]:
        sess = db.get_session(session_id)
        events = db.get_events(sess.id, limit=min(limit, 500), since_id=since_id)
        return {"sessionId": sess.id, "events": [e.model_dump() for e in events]}

    @router.post("/api/pointer")
    async def move_pointer(ptr: TeacherPointer) -> dict[str, Any]:
        hub.mark_agent_seen("processing")
        await hub.broadcast({"type": "teacher_pointer", "pointer": ptr.model_dump()})
        return {"ok": True}

    @router.get("/api/questions")
    async def list_questions(session_id: str | None = None, status: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        qs = db.list_questions(sess.id, status=status)
        return {"sessionId": sess.id, "questions": [q.model_dump() for q in qs]}

    @router.post("/api/questions")
    async def create_question(q: QuestionCreate, session_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        pid = q.pageId or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")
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

    @router.patch("/api/questions/{question_id}")
    async def update_question(question_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        status = str(payload.get("status") or "answered")
        response = payload.get("agentResponse") or payload.get("response")
        try:
            rec = db.update_question(question_id, status=status, response=response)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "question_updated", "question": rec.model_dump()})
        return rec.model_dump()

    @router.post("/api/screenshot")
    async def take_screenshot(request: Request, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        pid = data.get("pageId") or sess.activePageId
        region_dict = data.get("region")
        region = BBox(**region_dict) if isinstance(region_dict, dict) else None

        if data.get("dataUrl") and str(data["dataUrl"]).startswith("data:image/png;base64,"):
            b64 = str(data["dataUrl"]).split(",", 1)[1]
            out = SCREENSHOTS_DIR / f"canvas_{new_id('shot')}.png"
            out.write_bytes(base64.b64decode(b64))
            return {"ok": True, "path": str(out), "url": f"/files/screenshots/{out.name}", "engine": "canvas"}

        live = await capture_live_screenshot(str(request.base_url), region=None)
        if live is not None:
            return {"ok": True, "path": str(live), "url": f"/files/screenshots/{live.name}", "engine": "playwright"}

        elements = db.get_elements(pid) if pid else []
        out = render_elements_fallback_png(elements, region=region)
        return {"ok": True, "path": str(out), "url": f"/files/screenshots/{out.name}", "engine": "pillow-fallback"}

    return router
