"""FastAPI + WebSocket real-time backend for the Collaborative AI Whiteboard.

Security model:
- Binds exclusively to 127.0.0.1 by default.
- Validates Host and Origin headers on mutating HTTP and WebSocket connections.
- Never executes arbitrary shell commands or serves files outside allowed directories.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .agent_manager import AgentSessionManager
from .context import (
    ENGINE_DIR,
    LESSONS_DIR,
    SIMULATIONS_DIR,
    WEB_DIST_DIR,
    AppContext,
    ConnectionHub,
    is_local_host_header,
    is_local_origin,
)
from .db import (
    EXPORTS_DIR,
    SCREENSHOTS_DIR,
    UPLOADS_DIR,
    WhiteboardDB,
    ensure_data_dirs,
)
from .documents import PdfImportService
from .routers.board import build_board_router
from .routers.classroom import build_classroom_router
from .routers.core import build_core_router
from .routers.files import build_files_router
from .routers.learning import build_learning_router
from .routers.lectures import build_lectures_router
from .routers.teaching import build_teaching_router
from .routers.ws import build_ws_router


def create_app() -> FastAPI:
    ensure_data_dirs()
    db = WhiteboardDB()
    hub = ConnectionHub()
    agent_mgr = AgentSessionManager(db, hub.broadcast, hub=hub)
    ctx = AppContext(db=db, hub=hub, agent_mgr=agent_mgr)
    pdf_importer = PdfImportService(db, UPLOADS_DIR)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            try:
                await agent_mgr.stop_all()
            finally:
                await pdf_importer.close()

    app = FastAPI(title="AI Learning Whiteboard", version="0.2.0", lifespan=lifespan)

    @app.middleware("http")
    async def localhost_security_middleware(request: Request, call_next):
        if not is_local_host_header(request.headers.get("host")):
            return JSONResponse({"detail": "Forbidden host"}, status_code=403)
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and not is_local_origin(request.headers.get("origin")):
            return JSONResponse({"detail": "Forbidden origin"}, status_code=403)
        return await call_next(request)

    app.include_router(build_core_router(ctx))
    app.include_router(build_board_router(ctx))
    app.include_router(build_lectures_router(ctx))
    app.include_router(build_classroom_router(ctx))
    app.include_router(build_files_router(ctx, pdf_importer))
    app.include_router(build_learning_router(ctx))
    app.include_router(build_teaching_router(ctx))
    app.include_router(build_ws_router(ctx))

    app.mount("/files/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
    app.mount("/files/screenshots", StaticFiles(directory=str(SCREENSHOTS_DIR)), name="screenshots")
    app.mount("/files/exports", StaticFiles(directory=str(EXPORTS_DIR)), name="exports")
    katex_dist_dir = Path(__file__).resolve().parent.parent / "web" / "node_modules" / "katex" / "dist"
    if katex_dist_dir.exists():
        app.mount("/files/katex", StaticFiles(directory=str(katex_dist_dir)), name="katex")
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
            dist_root = WEB_DIST_DIR.resolve()
            target = (dist_root / full_path).resolve()
            if full_path and target.is_file() and target.is_relative_to(dist_root):
                return FileResponse(str(target))
            return FileResponse(str(dist_root / "index.html"))
    else:
        @app.get("/")
        async def root_notice():
            return {"ok": True, "message": "Whiteboard backend running. Build frontend in web/ with `npm run build`."}

    return app


app = create_app()
