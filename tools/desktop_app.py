"""Desktop launcher for AI Classroom using pywebview (with browser fallback)."""

from __future__ import annotations

import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx
import uvicorn

from whiteboard.config import DEFAULT_BASE_URL, DEFAULT_HOST, DEFAULT_PORT

HOST = DEFAULT_HOST
PORT = DEFAULT_PORT
URL = DEFAULT_BASE_URL
ICON_PATH = ROOT / "assets" / "app_icon.ico"


def is_server_ready(timeout: float = 0.8) -> bool:
    try:
        r = httpx.get(f"{URL}/api/health", timeout=timeout)
        return r.status_code == 200 and bool(r.json().get("ok"))
    except (httpx.HTTPError, ValueError):
        return False


def start_backend_thread() -> uvicorn.Server:
    config = uvicorn.Config(
        "whiteboard.server:app",
        host=HOST,
        port=PORT,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    return server


def main() -> None:
    server: uvicorn.Server | None = None
    if not is_server_ready():
        server = start_backend_thread()
        deadline = time.time() + 20.0
        ready = False
        while time.time() < deadline:
            if is_server_ready(timeout=0.5):
                ready = True
                break
            time.sleep(0.25)
        if not ready:
            server.should_exit = True
            print(f"Backend không khởi động được tại {URL} sau 20 giây.", file=sys.stderr)
            raise SystemExit(1)

    try:
        import webview  # type: ignore[import-untyped]
    except ImportError:
        webbrowser.open(URL)
        print(f"Chưa cài pywebview; đã mở trình duyệt tại {URL}. Cài đặt: uv add pywebview")
        if server is not None:
            try:
                while True:
                    time.sleep(1.0)
            except KeyboardInterrupt:
                server.should_exit = True
        return

    window_kwargs: dict[str, object] = {
        "title": "AI Classroom",
        "url": URL,
        "width": 1380,
        "height": 860,
        "min_size": (980, 640),
        "text_select": True,
    }
    webview.create_window(**window_kwargs)
    try:
        webview.start(icon=str(ICON_PATH) if ICON_PATH.exists() else None)
    except TypeError:
        # Older pywebview versions do not accept icon= in start()
        webview.start()
    finally:
        if server is not None:
            server.should_exit = True


if __name__ == "__main__":
    main()
