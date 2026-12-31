"""Elements, batch transactions, undo/redo, selection, questions, and screenshot routes."""

from __future__ import annotations

import base64
import binascii
import logging
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..board_reflow import apply_board_reflow
from ..context import AppContext
from ..db import SCREENSHOTS_DIR
from ..layout import element_bbox, elements_in_bbox, find_free_spot
from ..models import (
    AuthorType,
    BatchRequest,
    BBox,
    ElementCreate,
    ElementPatch,
    QuestionCreate,
    TeacherPointer,
    new_id,
)
from ..replay import page_replay, restored_board_events
from ..screenshot import capture_live_screenshot, render_elements_fallback_png

logger = logging.getLogger(__name__)


class BoardMeasurement(BaseModel):
    revision: int
    height: float = Field(ge=24, le=10000)


class ReflowRequest(BaseModel):
    width: float = Field(default=1220, ge=900, le=1800)
    currentStepId: str | None = None
    measurements: dict[str, BoardMeasurement] = Field(default_factory=dict, max_length=500)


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
        try:
            created = db.add_element(sess.id, pid, el)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        await hub.broadcast({"type": "element_added", "element": created.model_dump()})
        return created.model_dump()

    @router.get("/api/elements/locations")
    async def locate_elements(session_id: str, ids: Annotated[list[str], Query(max_length=100)]) -> dict[str, Any]:
        elements = db.get_visible_elements_by_ids(session_id, ids)
        return {"locations": {element.id: element.pageId for element in elements}}

    @router.post("/api/sessions/{session_id}/pages/{page_id}/reflow")
    async def reflow_page(session_id: str, page_id: str, req: ReflowRequest) -> dict[str, Any]:
        if not any(page.id == page_id for page in db.list_pages(session_id)):
            raise HTTPException(404, "Không tìm thấy trang.")
        measures = {key: (value.revision, value.height) for key, value in req.measurements.items()}
        try:
            events, focus = apply_board_reflow(db, session_id, page_id, req.width, measures, req.currentStepId)
        except (KeyError, ValueError) as exc:
            raise HTTPException(409, "Bảng vừa thay đổi. Hãy thử sắp xếp lại.") from exc
        for event in events:
            await hub.broadcast(event)
        return {"changed": len(events), "focus": focus.model_dump() if focus else None}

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

        try:
            result = db.apply_batch_atomic(
                sess.id,
                pid,
                req.actions,
                author=req.author,
                label=req.label,
                transaction_id=req.transactionId,
                fail_on_missing=True,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

        if result.get("deduplicated"):
            return result

        if req.author == "agent":
            hub.mark_agent_seen("idle")

        response: dict[str, Any] = {
            "ok": True,
            "deduplicated": False,
            "transactionId": result["transactionId"],
            "pageId": result["pageId"],
            "results": result["results"],
        }
        try:
            await hub.broadcast_batch(result["events"])
        except (RuntimeError, TypeError, ValueError) as exc:
            logger.exception("Failed to broadcast committed transaction %s", result["transactionId"])
            response["broadcastWarning"] = str(exc)
        return response

    @router.post("/api/undo")
    async def undo_action(session_id: str | None = None, author: AuthorType | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        res = db.undo_last(sess.id, author=author, page_id=page_id)
        if not res:
            return {"ok": False, "message": "Không còn thao tác để hoàn tác"}
        await hub.broadcast_batch(restored_board_events(db, sess.id, res, "undo"))
        return {"ok": True, **res, "conflicts": res.get("conflicts", []), "skippedIds": res.get("skippedIds", [])}

    @router.post("/api/redo")
    async def redo_action(session_id: str | None = None, author: AuthorType | None = None, page_id: str | None = None) -> dict[str, Any]:
        sess = db.get_session(session_id)
        res = db.redo_last(sess.id, author=author, page_id=page_id)
        if not res:
            return {"ok": False, "message": "Không còn thao tác để làm lại"}
        await hub.broadcast_batch(restored_board_events(db, sess.id, res, "redo"))
        return {"ok": True, **res, "conflicts": res.get("conflicts", []), "skippedIds": res.get("skippedIds", [])}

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

    @router.get("/api/sessions/{session_id}/pages/{page_id}/replay")
    def get_replay(session_id: str, page_id: str) -> dict[str, Any]:
        try:
            return page_replay(db, session_id, page_id)
        except KeyError as exc:
            raise HTTPException(404, "Không tìm thấy trang.") from exc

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
