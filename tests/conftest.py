"""Isolate modules that instantiate the default application at import time."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

_workspace = TemporaryDirectory(prefix="magic-whiteboard-tests-")
_root = Path(_workspace.name)
os.environ["WHITEBOARD_DATA_DIR"] = str(_root / "data")
os.environ["WHITEBOARD_DB_PATH"] = str(_root / "data" / "whiteboard.db")
os.environ["WHITEBOARD_MEMORY_DIR"] = str(_root / "memory")
os.environ["WHITEBOARD_ENV_FILE"] = str(_root / ".env")
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:1/v1"
for _name in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "LLM_API_KEY"):
    os.environ.pop(_name, None)
