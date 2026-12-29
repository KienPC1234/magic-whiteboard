"""Console entry point for `uv run whiteboard`."""

from __future__ import annotations

import argparse
import os
import threading
import time
import webbrowser

import uvicorn

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("WHITEBOARD_PORT", "8765"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the AI Learning Whiteboard server.")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Host to bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port to bind (default: 8765)")
    parser.add_argument("--no-open", action="store_true", help="Do not open browser automatically")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    if not args.no_open:
        def _open() -> None:
            time.sleep(1.1)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run("whiteboard.server:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
