"""Document import, board export, and learning memory routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile

from ..context import MEMORY_DIR, MEMORY_FILES, AppContext
from ..db import UPLOADS_DIR
from ..models import ElementCreate, new_id
from ..pdf_service import export_page_annotations_to_pdf, import_pdf_to_images


def build_files_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    @router.post("/api/documents/import")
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
            await hub.broadcast({"type": "document_imported", "sessionId": sess.id, "documentId": info["docId"], "pages": created_pages})
            return {"ok": True, "documentId": info["docId"], "filename": filename, "pageCount": info["pageCount"], "pages": created_pages}

        if ext in ("png", "jpg", "jpeg", "webp"):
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

    @router.post("/api/export/pdf")
    async def export_pdf(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        sess = db.get_session(data.get("sessionId"))
        mode = data.get("mode", "current")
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
