"""Shared runtime host/port/URL defaults for the Whiteboard server and clients."""

from __future__ import annotations

import os
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("WHITEBOARD_DATA_DIR") or WORKSPACE_ROOT / "data").resolve()
DB_PATH = Path(os.environ.get("WHITEBOARD_DB_PATH") or DATA_DIR / "whiteboard.db").resolve()
DEFAULT_HOST: str = os.environ.get("WHITEBOARD_HOST", "127.0.0.1")
DEFAULT_PORT: int = int(os.environ.get("WHITEBOARD_PORT", "8765"))
DEFAULT_BASE_URL: str = os.environ.get("WHITEBOARD_URL", f"http://{DEFAULT_HOST}:{DEFAULT_PORT}")
ALLOWED_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
