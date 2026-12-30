"""Shared runtime context, security helpers, and WebSocket hub for whiteboard routers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from fastapi import WebSocket

from .agent_manager import AgentSessionManager
from .db import WORKSPACE_ROOT, WhiteboardDB
from .models import utc_now_iso

SIMULATIONS_DIR = WORKSPACE_ROOT / "simulations"
LESSONS_DIR = WORKSPACE_ROOT / "lessons"
ENGINE_DIR = WORKSPACE_ROOT / "visualization-engine"
MEMORY_DIR = WORKSPACE_ROOT / "memory"
WEB_DIST_DIR = WORKSPACE_ROOT / "web" / "dist"

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1"}

MEMORY_FILES: tuple[tuple[str, str], ...] = (
    ("learner-profile.md", "Hồ sơ người học"),
    ("learning-progress.md", "Tiến độ học tập"),
    ("knowledge-gaps.md", "Lỗ hổng kiến thức"),
    ("mistakes.md", "Lỗi sai thường gặp"),
    ("review-schedule.md", "Lịch ôn tập ngắt quãng"),
)


def is_local_host_header(host: str | None) -> bool:
    if not host:
        return True
    parsed = urlparse(f"http://{host.strip()}")
    if not parsed.hostname:
        return False
    return parsed.hostname.lower() in ALLOWED_HOSTS


def is_local_origin(origin: str | None) -> bool:
    if not origin:
        # Allow non-browser local clients (CLI / MCP / httpx)
        return True
    parsed = urlparse(origin.strip())
    if parsed.scheme not in ("http", "https"):
        return False
    return bool(parsed.hostname and parsed.hostname.lower() in ALLOWED_HOSTS)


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

    def mark_agent_seen(self, status: str | None = None) -> None:
        self.agent_bridge_seen_at = utc_now_iso()
        if status:
            self.agent_status = status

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


@dataclass
class AppContext:
    db: WhiteboardDB
    hub: ConnectionHub
    agent_mgr: AgentSessionManager
