"""Single-command launcher & diagnostics for the Persistent AI Classroom."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlencode

import httpx

from .config import DEFAULT_BASE_URL

BASE_URL = DEFAULT_BASE_URL
ROOT = Path(__file__).resolve().parent.parent
BOARD_SCRIPT = ROOT / "tools" / "board.py"


def _run_board(*args: str) -> int:
    return subprocess.call([sys.executable, str(BOARD_SCRIPT), *args], cwd=str(ROOT))


def _ensure_server_and_agent(open_browser: bool = False) -> int:
    rc = _run_board("start", *(["--open"] if open_browser else []))
    if rc != 0:
        return rc
    try:
        with httpx.Client(base_url=BASE_URL, timeout=15.0) as c:
            res = c.post("/api/classroom/start", json={"resume": True})
            res.raise_for_status()
            data = res.json()
            agent = data.get("agent") or {}
            print(
                f"Classroom ready at {BASE_URL} | "
                f"Agent status={agent.get('status')} | "
                f"PID={agent.get('pid')} | "
                f"Conversation={agent.get('conversationId') or 'will initialize on first message'}"
            )
            return 0
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Failed to start classroom agent: {exc}", file=sys.stderr)
        return 1


def cmd_start(args: argparse.Namespace) -> int:
    if getattr(args, "desktop", False):
        return subprocess.call([sys.executable, str(ROOT / "tools" / "desktop_app.py")], cwd=str(ROOT))
    return _ensure_server_and_agent(open_browser=args.open)


def cmd_resume(_: argparse.Namespace) -> int:
    rc = _ensure_server_and_agent()
    if rc != 0:
        return rc
    with httpx.Client(base_url=BASE_URL, timeout=5.0) as client:
        health = client.get("/api/health").json()
    if session_id := health.get("activeSessionId"):
        params = {"session_id": session_id}
        if page_id := health.get("activePageId"):
            params["page_id"] = page_id
        webbrowser.open(f"{BASE_URL}/?{urlencode(params)}")
    else:
        webbrowser.open(BASE_URL)
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    try:
        with httpx.Client(base_url=BASE_URL, timeout=5.0) as c:
            health = c.get("/api/health").json()
            agent = c.get("/api/classroom/status").json()
            print(json.dumps({"health": health, "classroom": agent}, ensure_ascii=False, indent=2))
            return 0
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Classroom server not reachable at {BASE_URL}: {exc}")
        return 1


def cmd_stop(_: argparse.Namespace) -> int:
    try:
        with httpx.Client(base_url=BASE_URL, timeout=5.0) as c:
            c.post("/api/classroom/stop", json={})
    except httpx.HTTPError:
        pass
    return _run_board("stop")


def cmd_doctor(_: argparse.Namespace) -> int:
    from .llm_config import load_llm_config, resolve_api_key
    from .registry import load_simulation_registry

    cfg = load_llm_config()
    reg = load_simulation_registry()
    checks = {
        "python": sys.executable,
        "agy_path": shutil.which("agy") or shutil.which("agy.exe"),
        "uv_path": shutil.which("uv"),
        "llm_provider": cfg.get("provider"),
        "llm_model": cfg.get("model"),
        "llm_api_key_configured": bool(resolve_api_key(cfg)),
        "llm_supports_vision": bool(cfg.get("supportsVision")),
        "registry_simulations": len(reg.get("components") or []),
        "web_dist_exists": (ROOT / "web" / "dist" / "index.html").exists(),
        "db_exists": (ROOT / "data" / "whiteboard.db").exists(),
    }
    try:
        with httpx.Client(base_url=BASE_URL, timeout=2.0) as c:
            checks["server_running"] = c.get("/api/health").status_code == 200
    except httpx.HTTPError:
        checks["server_running"] = False

    if checks["agy_path"]:
        v = subprocess.run([str(checks["agy_path"]), "--version"], capture_output=True, text=True, check=False)
        checks["agy_version"] = v.stdout.strip()
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Persistent AI Classroom launcher")
    parser.add_argument("command", nargs="?", default="start", choices=["start", "resume", "status", "stop", "doctor"])
    parser.add_argument("--no-open", action="store_true", help="Do not open browser automatically")
    parser.add_argument("--desktop", action="store_true", help="Launch as native desktop window (pywebview)")
    args = parser.parse_args()
    args.open = not args.no_open

    if args.command == "start":
        sys.exit(cmd_start(args))
    elif args.command == "resume":
        sys.exit(cmd_resume(args))
    elif args.command == "status":
        sys.exit(cmd_status(args))
    elif args.command == "stop":
        sys.exit(cmd_stop(args))
    elif args.command == "doctor":
        sys.exit(cmd_doctor(args))


if __name__ == "__main__":
    main()
