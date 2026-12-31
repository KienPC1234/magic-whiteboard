"""Shared runtime paths, application dependencies, and boundary checks for whiteboard routers."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from .agent_manager import AgentSessionManager
from .config import ALLOWED_HOSTS
from .db import WORKSPACE_ROOT, WhiteboardDB
from .realtime import (
    BOARD_MUTATION_EVENTS,
    CANONICAL_ACK_STATUSES,
    DEFAULT_EXPECTED_ACK_STATUSES,
    MAX_STORED_ACKS,
    TERMINAL_ACK_STATUSES,
    ConnectionHub,
    RenderExpectation,
)

__all__ = [
    "BOARD_MUTATION_EVENTS",
    "CANONICAL_ACK_STATUSES",
    "DEFAULT_EXPECTED_ACK_STATUSES",
    "MAX_STORED_ACKS",
    "TERMINAL_ACK_STATUSES",
    "AppContext",
    "ConnectionHub",
    "RenderExpectation",
]

SIMULATIONS_DIR = WORKSPACE_ROOT / "simulations"
LESSONS_DIR = WORKSPACE_ROOT / "lessons"
ENGINE_DIR = WORKSPACE_ROOT / "visualization-engine"
MEMORY_DIR = Path(os.environ.get("WHITEBOARD_MEMORY_DIR") or WORKSPACE_ROOT / "memory").resolve()
WEB_DIST_DIR = WORKSPACE_ROOT / "web" / "dist"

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


@dataclass
class AppContext:
    db: WhiteboardDB
    hub: ConnectionHub
    agent_mgr: AgentSessionManager
