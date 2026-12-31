from pathlib import Path

import pymupdf
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from whiteboard.agent_manager import AgentSessionManager
from whiteboard.context import AppContext, ConnectionHub
from whiteboard.db import WhiteboardDB
from whiteboard.documents import PdfImportService
from whiteboard.routers.files import build_files_router


def _pdf_bytes(page_count: int) -> bytes:
    with pymupdf.open() as pdf:
        for index in range(1, page_count + 1):
            page = pdf.new_page(width=300, height=300)
            page.insert_text((20, 40), f"Searchable content on page {index}")
        return pdf.tobytes()


def test_pdf_import_renders_selection_and_indexes_the_whole_document(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "test.db")
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    importer = PdfImportService(db, uploads)
    hub = ConnectionHub()
    context = AppContext(db=db, hub=hub, agent_mgr=AgentSessionManager(db, hub.broadcast))
    app = FastAPI()
    app.include_router(build_files_router(context, importer))
    session_id = db.create_session("Tài liệu").id

    with TestClient(app) as client:
        try:
            bad = client.post("/api/documents/import", params={"session_id": session_id},
                              files={"file": ("invalid.pdf", b"Invalid PDF", "application/pdf")})
            assert bad.status_code == 400
            assert not list(uploads.iterdir())

            opening_page = db.get_session(session_id).activePageId
            response = client.post("/api/documents/import", params={"session_id": session_id, "page_range": "2,4", "activate": False},
                                   files={"file": ("sample.pdf", _pdf_bytes(64), "application/pdf")})
            assert response.status_code == 200, response.text
            payload = response.json()
            assert payload["pageCount"] == 64 and payload["importedPages"] == 2
            output = uploads / payload["documentId"]
            assert sorted(path.name for path in output.iterdir()) == ["page_2.png", "page_4.png", "sample.pdf"]
            assert [page.documentPage for page in db.list_pages(session_id)][1:] == [2, 4]
            assert [page["title"] for page in payload["pages"]] == ["PDF · Trang 2", "PDF · Trang 4"]
            assert db.get_session(session_id).activePageId == opening_page
            match = db.search_documents(session_id, "Searchable content on page 64")[0]["matches"][0]
            assert match["pageNumber"] == 64 and match["pageId"] is None

            original_add = db._add_element_tx

            def fail_second_page(conn, sid, pid, element, *args, **kwargs):
                if element.meta["pageNumber"] == 2:
                    raise ValueError("Injected import commit failure")
                return original_add(conn, sid, pid, element, *args, **kwargs)

            monkeypatch.setattr(db, "_add_element_tx", fail_second_page)
            with pytest.raises(ValueError, match="Injected import commit failure"):
                client.post("/api/documents/import", params={"session_id": session_id},
                            files={"file": ("rollback.pdf", _pdf_bytes(2), "application/pdf")})
            assert len(db.list_documents(session_id)) == 1
            assert list(uploads.iterdir()) == [output]
            assert len(db.list_pages(session_id)) == 3
            assert not list(Path(tmp_path).glob(".pdf-import-*"))
        finally:
            assert client.portal is not None
            client.portal.call(importer.close)
