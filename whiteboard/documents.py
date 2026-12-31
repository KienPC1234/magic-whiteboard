"""Stage PDF imports, run PyMuPDF in a bounded worker, then commit board data."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, BinaryIO

from .db import WhiteboardDB
from .models import new_id
from .pdf_service import PreparedPdf, prepare_pdf_images

MAX_UPLOAD_SIZE = 50 * 1024 * 1024


async def _finish_before_cleanup[T](operation: Awaitable[T]) -> T:
    work = asyncio.ensure_future(operation)
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        # The worker still owns its input and output files until the operation returns.
        await asyncio.gather(work, return_exceptions=True)
        raise


class UploadTooLarge(ValueError):
    pass


def _stage_upload(stream: BinaryIO, path: Path) -> None:
    stream.seek(0)
    with path.open("xb") as staged:
        size = 0
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_SIZE:
                raise UploadTooLarge("File too large (max 50MB)")
            staged.write(chunk)


class PdfImportService:
    def __init__(self, db: WhiteboardDB, uploads: Path) -> None:
        self._db = db
        self._uploads = uploads
        self._slot = asyncio.Semaphore(1)
        self._executor: ProcessPoolExecutor | None = None

    def _publish(self, session_id: str, doc_id: str, stored: Path, pdf: PreparedPdf, *, activate: bool) -> dict[str, Any]:
        target = self._uploads / doc_id
        stored.parent.rename(target)
        try:
            pages = self._db.save_pdf_import(session_id, doc_id, target / stored.name, pdf, activate=activate)
        except BaseException:
            target.rename(stored.parent)
            raise
        return {
            "ok": True, "documentId": doc_id, "filename": stored.name, "pageCount": pdf["pageCount"],
            "importedPages": len(pages), "truncated": pdf["truncated"], "pages": [page.model_dump() for page in pages],
        }

    async def import_pdf(
        self, session_id: str, stream: BinaryIO, filename: str, page_range: str | None, max_pages: int,
        *, activate: bool = True,
    ) -> dict[str, Any]:
        async with self._slot:
            doc_id = new_id("doc")
            with TemporaryDirectory(prefix=".pdf-import-", dir=self._uploads.parent) as directory:
                stage = Path(directory) / doc_id
                stage.mkdir()
                stored = stage / filename
                await _finish_before_cleanup(asyncio.to_thread(_stage_upload, stream, stored))
                if self._executor is None:
                    self._executor = ProcessPoolExecutor(max_workers=1)
                pdf = await _finish_before_cleanup(asyncio.get_running_loop().run_in_executor(
                    self._executor, prepare_pdf_images, stored, page_range, max_pages,
                ))
                return await _finish_before_cleanup(asyncio.to_thread(
                    self._publish, session_id, doc_id, stored, pdf, activate=activate,
                ))

    async def close(self) -> None:
        if self._executor is not None:
            executor, self._executor = self._executor, None
            await asyncio.to_thread(executor.shutdown, cancel_futures=True)
