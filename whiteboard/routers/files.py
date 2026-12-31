"""Document import, board export, and learning memory routes."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from PIL import Image, UnidentifiedImageError

from ..context import MEMORY_DIR, MEMORY_FILES, AppContext
from ..db import UPLOADS_DIR
from ..models import ElementCreate, new_id
from ..pdf_service import import_pdf_to_images
from ..raw_pdf_export import export_via_local_frontend_pdf


def build_files_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    def _fit_image_size(raw: bytes, max_side: float = 640.0, min_side: float = 180.0) -> tuple[float, float, int, int]:
        try:
            with Image.open(BytesIO(raw)) as img:
                orig_w, orig_h = img.size
        except (UnidentifiedImageError, OSError):
            return 420.0, 300.0, 0, 0
        if orig_w <= 0 or orig_h <= 0:
            return 420.0, 300.0, orig_w, orig_h
        scale = min(max_side / max(orig_w, orig_h), 1.0)
        fit_w = orig_w * scale
        fit_h = orig_h * scale
        if max(fit_w, fit_h) < min_side:
            upscale = min_side / max(fit_w, fit_h)
            fit_w *= upscale
            fit_h *= upscale
        return round(fit_w, 1), round(fit_h, 1), orig_w, orig_h

    @router.post("/api/documents/import")
    async def import_document(
        file: UploadFile = File(...),  # noqa: B008
        session_id: str | None = None,
        page_range: str | None = Query(default=None),
        max_pages: int = Query(default=20, ge=1, le=50),
    ) -> dict[str, Any]:
        sess = db.get_session(session_id)
        filename = Path(file.filename or "upload.bin").name
        ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
        content = await file.read()
        if len(content) > 50 * 1024 * 1024:
            raise HTTPException(413, "File too large (max 50MB)")

        if ext == "pdf":
            info = import_pdf_to_images(content, filename, page_range=page_range, max_pages=max_pages)
            db.save_document_meta(
                info["docId"], sess.id, filename, info["storedPath"], "application/pdf", info["pageCount"], info["extractedText"]
            )
            created_pages: list[dict[str, Any]] = []
            for idx, p_meta in enumerate(info["pages"]):
                pg = db.create_page(
                    sess.id,
                    title=f"{filename} - Tr.{p_meta['pageNumber']}",
                    background="blank",
                    document_id=info["docId"],
                    document_page=p_meta["pageNumber"],
                    activate=(idx == 0),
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
            await hub.broadcast({"type": "document_imported", "sessionId": sess.id, "documentId": info["docId"], "pages": created_pages})
            return {
                "ok": True,
                "documentId": info["docId"],
                "filename": filename,
                "pageCount": info["pageCount"],
                "importedPages": info["importedPages"],
                "truncated": info["truncated"],
                "pages": created_pages,
            }

        if ext in ("png", "jpg", "jpeg", "webp"):
            doc_id = new_id("img")
            img_dir = UPLOADS_DIR / doc_id
            img_dir.mkdir(parents=True, exist_ok=True)
            img_path = img_dir / filename
            img_path.write_bytes(content)
            fit_w, fit_h, orig_w, orig_h = _fit_image_size(content)
            url = f"/files/uploads/{doc_id}/{filename}"
            pid = sess.activePageId or db.create_page(sess.id).id
            el = ElementCreate(
                pageId=pid,
                type="image",
                author="student",
                x=140.0,
                y=120.0,
                width=fit_w,
                height=fit_h,
                content=url,
                meta={"filename": filename, "naturalWidth": orig_w, "naturalHeight": orig_h},
            )
            created = db.add_element(sess.id, pid, el)
            await hub.broadcast({"type": "element_added", "element": created.model_dump()})
            return {"ok": True, "url": url, "element": created.model_dump()}

        raise HTTPException(400, f"Unsupported file type: .{ext}")

    @router.post("/api/export/pdf")
    async def export_pdf(request: Request, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        mode = str(data.get("mode") or "current")
        include_lecture = bool(data.get("includeLecture", False))
        pages = db.list_pages(sess.id)
        if mode == "current":
            target_pid = data.get("pageId") or sess.activePageId
            pages = [p for p in pages if p.id == target_pid]

        board_pages = [(p.id, db.get_elements(p.id)) for p in pages]
        lecture_id: str | None = None
        if include_lecture:
            try:
                lec_page = pages[0].id if pages else sess.activePageId
                lec = db.get_active_lecture(sess.id, lec_page)
                if lec:
                    lecture_id = lec.id
            except Exception:  # noqa: BLE001 - session may not have an active lecture
                lecture_id = None

        try:
            out_path = await export_via_local_frontend_pdf(
                str(request.base_url),
                session_id=sess.id,
                board_pages=board_pages,
                teacher_only=(mode == "teacher_only"),
                lecture_id=lecture_id,
                lecture_first=False,
                output_name=f"board_export_{new_id('pdf')}.pdf",
            )
        except Exception as exc:  # noqa: BLE001 - surface real Playwright/Chromium error instead of broken fallback
            raise HTTPException(503, f"Không xuất được PDF qua trình duyệt nội bộ: {exc}") from exc
        return {"ok": True, "path": str(out_path), "url": f"/files/exports/{out_path.name}", "filename": out_path.name}

    @router.get("/api/export/json")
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

    @router.get("/api/memory")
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

    @router.put("/api/memory/{filename}")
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

    return router
