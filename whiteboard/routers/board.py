"""Elements, batch transactions, undo/redo, selection, questions, and screenshot routes."""

from __future__ import annotations

import base64
import binascii
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request

from ..context import AppContext
from ..db import SCREENSHOTS_DIR
from ..layout import element_bbox, elements_in_bbox, estimate_text_box, find_free_spot
from ..models import (
    AuthorType,
    BatchRequest,
    BBox,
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
            data_url = str(data["dataUrl"])
            if len(data_url) > 25 * 1024 * 1024:
                raise HTTPException(413, "Screenshot payload too large (max 25MB)")
            b64 = data_url.split(",", 1)[1]
            try:
                raw_png = base64.b64decode(b64, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(400, "Invalid base64 screenshot payload") from exc
            out = SCREENSHOTS_DIR / f"canvas_{new_id('shot')}.png"
            out.write_bytes(raw_png)
            return {"ok": True, "path": str(out), "url": f"/files/screenshots/{out.name}", "engine": "canvas"}

        clip = region.model_dump() if region is not None else None
        url = str(request.base_url)
        board_only = bool(data.get("boardOnly"))
        if board_only:
            if not pid or not any(page.id == pid for page in db.list_pages(sess.id)):
                raise HTTPException(404, "Trang không thuộc bài học này.")
            viewport = data.get("viewport") or {}
            query = urlencode({
                "session_id": sess.id, "page_id": pid, "capture": "board",
                **{key: viewport.get(key, default) for key, default in (("x", 0), ("y", 0), ("zoom", 1))},
            })
            url = f"{url}?{query}"
        size = data.get("size")
        viewport_size = None
        if board_only and isinstance(size, dict):
            width, height = size.get("width"), size.get("height")
            if not isinstance(width, int) or not isinstance(height, int) or not (0 < width <= 8192 and 0 < height <= 8192):
                raise HTTPException(422, "Kích thước ảnh bảng không hợp lệ.")
            viewport_size = {"width": width, "height": height}
        live = await capture_live_screenshot(
            url, region=clip, board_page=pid if board_only else None, viewport_size=viewport_size
        )
        if live is not None:
            return {"ok": True, "path": str(live), "url": f"/files/screenshots/{live.name}", "engine": "playwright"}

        if board_only:
            raise HTTPException(503, "Không chụp được ảnh bảng. Kiểm tra trình duyệt Chromium của Playwright.")
        elements = db.get_elements(pid) if pid else []
        out = render_elements_fallback_png(elements, region=region)
        return {"ok": True, "path": str(out), "url": f"/files/screenshots/{out.name}", "engine": "pillow-fallback"}

    @router.post("/api/visuals/plot")
    async def create_visual_plot(payload: dict[str, Any]) -> dict[str, Any]:
        """Insert a declarative interactive Recharts plot directly from Python or JS."""
        sess = db.get_session(payload.get("sessionId"))
        pid = payload.get("pageId") or sess.activePageId
        if not pid:
            raise HTTPException(400, "No active page")

        title = str(payload.get("title") or "Đồ thị hàm số").strip()[:140]
        kind = str(payload.get("kind") or "line").lower()
        if kind not in ("line", "area", "bar", "scatter"):
            kind = "line"
        x_key = str(payload.get("xKey") or "x")
        x_label = str(payload.get("xLabel") or "x")
        y_label = str(payload.get("yLabel") or "y")
        palette = ["#2563eb", "#ea580c", "#16a34a", "#7c3aed", "#dc2626", "#0891b2"]

        raw_data = payload.get("data")
        raw_series = payload.get("series") or []
        data_rows: list[dict[str, Any]] = []
        norm_series: list[dict[str, Any]] = []

        if isinstance(raw_data, list) and raw_data:
            data_rows = raw_data
            if raw_series:
                for i, s in enumerate(raw_series):
                    key = str(s.get("key") or f"y{i + 1}")
                    norm_series.append(
                        {
                            "key": key,
                            "label": str(s.get("label") or key),
                            "color": str(s.get("color") or palette[i % len(palette)]),
                            "strokeWidth": float(s.get("strokeWidth") or 2.4),
                            "dashed": bool(s.get("dashed", False)),
                        }
                    )
            else:
                sample = raw_data[0] if isinstance(raw_data[0], dict) else {}
                for i, k in enumerate(k for k in sample if k != x_key):
                    norm_series.append(
                        {
                            "key": k,
                            "label": k,
                            "color": palette[i % len(palette)],
                            "strokeWidth": 2.4,
                            "dashed": False,
                        }
                    )
        elif isinstance(payload.get("x"), list) and raw_series:
            xs = payload["x"]
            n = len(xs)
            for i, s in enumerate(raw_series):
                key = str(s.get("key") or f"y{i + 1}")
                norm_series.append(
                    {
                        "key": key,
                        "label": str(s.get("label") or key),
                        "color": str(s.get("color") or palette[i % len(palette)]),
                        "strokeWidth": float(s.get("strokeWidth") or 2.4),
                        "dashed": bool(s.get("dashed", False)),
                    }
                )
            for idx in range(n):
                row: dict[str, Any] = {x_key: xs[idx]}
                for i, s in enumerate(raw_series):
                    vals = s.get("values") or []
                    if idx < len(vals):
                        row[norm_series[i]["key"]] = vals[idx]
                data_rows.append(row)
        else:
            raise HTTPException(400, "Provide either non-empty 'data' or both 'x' and 'series'.")

        width = float(payload.get("width") or 640.0)
        height = float(payload.get("height") or 380.0)
        existing = db.get_elements(pid)
        if payload.get("xPos") is not None and payload.get("yPos") is not None:
            px, py = float(payload["xPos"]), float(payload["yPos"])
        else:
            anchor = BBox(**payload["autoPlaceNear"]) if isinstance(payload.get("autoPlaceNear"), dict) else None
            px, py = find_free_spot(existing, width, height, anchor=anchor)

        plot_spec = {
            "kind": kind,
            "title": title,
            "xKey": x_key,
            "xLabel": x_label,
            "yLabel": y_label,
            "series": norm_series,
            "data": data_rows,
            "note": str(payload.get("note") or ""),
        }
        el_create = ElementCreate(
            id=payload.get("id"),
            pageId=pid,
            type="graph",
            author=payload.get("author") or "agent",
            x=px,
            y=py,
            width=width,
            height=height,
            content="",
            meta={"title": title, "plot": plot_spec},
        )
        created = db.add_element(sess.id, pid, el_create)
        hub.mark_agent_seen("idle")
        await hub.broadcast({"type": "element_added", "element": created.model_dump()})
        return {"ok": True, "element": created.model_dump()}

    return router
