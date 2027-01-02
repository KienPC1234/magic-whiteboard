"""CLI Bridge for the Real-Time Collaborative AI Whiteboard.

Allows Antigravity CLI agents (and the user) to start, stop, inspect,
read selections/questions, capture screenshots, apply transactional batch
actions, undo agent actions, and export PDF/JSON directly from the terminal.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any

import httpx

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from whiteboard.config import DATA_DIR, DEFAULT_BASE_URL, DEFAULT_HOST, DEFAULT_PORT

DEFAULT_URL = DEFAULT_BASE_URL
PID_FILE = DATA_DIR / "server.pid"


def _client() -> httpx.Client:
    return httpx.Client(base_url=DEFAULT_URL, timeout=20.0)


def _print_json(data: Any) -> None:
    output = json.dumps(data, ensure_ascii=False, indent=2)
    try:
        output.encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:
        output = json.dumps(data, ensure_ascii=True, indent=2)
    print(output)


def cmd_start(args: argparse.Namespace) -> int:
    # Check if already running
    try:
        with _client() as c:
            r = c.get("/api/health", timeout=2.0)
            if r.status_code == 200:
                print(f"Whiteboard server is already running at {DEFAULT_URL}")
                if args.open:
                    webbrowser.open(DEFAULT_URL)
                return 0
    except httpx.HTTPError:
        pass

    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    log_path = DATA_DIR / "server.log"
    creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    with log_path.open("ab") as log_file:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "whiteboard.server:app",
                "--host",
                args.host,
                "--port",
                str(args.port),
            ],
            cwd=str(WORKSPACE_ROOT),
            stdout=log_file,
            stderr=log_file,
            creationflags=creationflags,
        )
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")

    url = f"http://{args.host}:{args.port}"
    for _ in range(30):
        time.sleep(0.25)
        try:
            with httpx.Client(base_url=url, timeout=1.5) as c:
                if c.get("/api/health").status_code == 200:
                    print(f"Whiteboard started at {url} (PID {proc.pid})")
                    if args.open:
                        webbrowser.open(url)
                    return 0
        except httpx.HTTPError:
            continue
    print(f"Server started (PID {proc.pid}) but health check timed out. Check {log_path}", file=sys.stderr)
    return 1


def cmd_stop(_: argparse.Namespace) -> int:
    if not PID_FILE.exists():
        print("No server.pid found.")
        return 0
    pid = int(PID_FILE.read_text(encoding="utf-8").strip())
    if sys.platform == "win32":
        result = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False)
        if result.returncode:
            detail = result.stderr.decode(errors="replace").strip()
            print(f"Could not stop whiteboard server (PID {pid}). {detail}", file=sys.stderr)
            return 1
    else:
        import signal
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    PID_FILE.unlink(missing_ok=True)
    print(f"Stopped whiteboard server (PID {pid}).")
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    with _client() as c:
        _print_json(c.get("/api/health").json())
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    with _client() as c:
        params = {}
        if args.session_id:
            params["session_id"] = args.session_id
        if args.page_id:
            params["page_id"] = args.page_id
        c.post("/api/agent/heartbeat?status=idle")
        _print_json(c.get("/api/state", params=params).json())
    return 0


def cmd_selection(args: argparse.Namespace) -> int:
    with _client() as c:
        params = {"session_id": args.session_id} if args.session_id else {}
        c.post("/api/agent/heartbeat?status=processing")
        _print_json(c.get("/api/selection", params=params).json())
    return 0


def cmd_changes(args: argparse.Namespace) -> int:
    with _client() as c:
        params: dict[str, Any] = {"limit": args.limit}
        if args.session_id:
            params["session_id"] = args.session_id
        if args.since:
            params["since_id"] = args.since
        _print_json(c.get("/api/changes", params=params).json())
    return 0


def cmd_questions(args: argparse.Namespace) -> int:
    with _client() as c:
        params: dict[str, Any] = {}
        if args.session_id:
            params["session_id"] = args.session_id
        if args.status:
            params["status"] = args.status
        c.post("/api/agent/heartbeat?status=idle")
        _print_json(c.get("/api/questions", params=params).json())
    return 0


def cmd_screenshot(args: argparse.Namespace) -> int:
    with _client() as c:
        payload: dict[str, Any] = {}
        if args.session_id:
            payload["sessionId"] = args.session_id
        if args.page_id:
            payload["pageId"] = args.page_id
        _print_json(c.post("/api/screenshot", json=payload).json())
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    if args.file:
        body = json.loads(Path(args.file).read_text(encoding="utf-8"))
    elif args.json:
        body = json.loads(args.json)
    else:
        body = json.loads(sys.stdin.read())
    if isinstance(body, list):
        body = {"author": "agent", "label": "Agent CLI batch", "actions": body}
    body.setdefault("author", "agent")
    with _client() as c:
        r = c.post("/api/batch", json=body)
        r.raise_for_status()
        _print_json(r.json())
    return 0


def cmd_undo_agent(args: argparse.Namespace) -> int:
    with _client() as c:
        params: dict[str, Any] = {"author": "agent"}
        if args.session_id:
            params["session_id"] = args.session_id
        _print_json(c.post("/api/undo", params=params).json())
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    with _client() as c:
        if args.pdf:
            mode = "all" if args.all else "current"
            _print_json(c.post("/api/export/pdf", json={"mode": mode, "sessionId": args.session_id}).json())
        else:
            params = {"session_id": args.session_id} if args.session_id else {}
            _print_json(c.get("/api/export/json", params=params).json())
    return 0


def cmd_lecture(args: argparse.Namespace) -> int:
    with _client() as c:
        act = args.action
        if act == "state":
            _print_json(c.get("/api/lectures/active").json())
        elif act == "create":
            _print_json(c.post("/api/lectures", json={"title": args.title, "subject": args.subject, "summary": args.summary}).json())
        elif act == "add-step":
            data = json.loads(Path(args.file).read_text(encoding="utf-8")) if args.file else json.loads(args.json)
            _print_json(c.post(f"/api/lectures/{args.lecture_id}/steps", json=data).json())
        elif act == "explain":
            payload = {"level": args.level, "title": args.title or "", "content": args.content, "author": "agent"}
            _print_json(c.post(f"/api/lectures/{args.lecture_id}/steps/{args.step_id}/explanations", json=payload).json())
        elif act == "confusing":
            _print_json(c.get(f"/api/lectures/{args.lecture_id}/confusing").json())
        elif act == "export":
            _print_json(c.post(f"/api/lectures/{args.lecture_id}/export", json={"format": args.format}).json())
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="CLI bridge for AI Learning Whiteboard")
    sub = parser.add_subparsers(dest="command", required=True)

    p_start = sub.add_parser("start", help="Start the whiteboard server in background")
    p_start.add_argument("--host", default=DEFAULT_HOST)
    p_start.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_start.add_argument("--open", action="store_true", help="Open browser after start")
    p_start.set_defaults(func=cmd_start)

    p_stop = sub.add_parser("stop", help="Stop the whiteboard server")
    p_stop.set_defaults(func=cmd_stop)

    p_status = sub.add_parser("status", help="Show server & agent bridge status")
    p_status.set_defaults(func=cmd_status)

    p_insp = sub.add_parser("inspect", help="Read full active board state")
    p_insp.add_argument("--session-id")
    p_insp.add_argument("--page-id")
    p_insp.set_defaults(func=cmd_inspect)

    p_sel = sub.add_parser("selection", help="Read current student selection and free space")
    p_sel.add_argument("--session-id")
    p_sel.set_defaults(func=cmd_selection)

    p_chg = sub.add_parser("changes", help="Read recent board events")
    p_chg.add_argument("--session-id")
    p_chg.add_argument("--limit", type=int, default=30)
    p_chg.add_argument("--since", type=int, default=0)
    p_chg.set_defaults(func=cmd_changes)

    p_q = sub.add_parser("questions", help="Read Ask AI question queue")
    p_q.add_argument("--session-id")
    p_q.add_argument("--status", default=None)
    p_q.set_defaults(func=cmd_questions)

    p_shot = sub.add_parser("screenshot", help="Capture a PNG screenshot of the board")
    p_shot.add_argument("--session-id")
    p_shot.add_argument("--page-id")
    p_shot.set_defaults(func=cmd_screenshot)

    p_apply = sub.add_parser("apply", help="Apply transactional batch actions (JSON file or string)")
    p_apply.add_argument("--file")
    p_apply.add_argument("--json")
    p_apply.set_defaults(func=cmd_apply)

    p_undo = sub.add_parser("undo-agent", help="Undo last agent action group")
    p_undo.add_argument("--session-id")
    p_undo.set_defaults(func=cmd_undo_agent)

    p_exp = sub.add_parser("export", help="Export board to PDF or JSON")
    p_exp.add_argument("--pdf", action="store_true")
    p_exp.add_argument("--all", action="store_true")
    p_exp.add_argument("--session-id")
    p_exp.set_defaults(func=cmd_export)

    p_lec = sub.add_parser("lecture", help="Manage synchronized Lecture Script")
    p_lec.add_argument("action", choices=["state", "create", "add-step", "explain", "confusing", "export"])
    p_lec.add_argument("--lecture-id")
    p_lec.add_argument("--step-id")
    p_lec.add_argument("--title", default="")
    p_lec.add_argument("--subject", default="Toán học")
    p_lec.add_argument("--summary", default="")
    p_lec.add_argument("--level", default="detailed")
    p_lec.add_argument("--content", default="")
    p_lec.add_argument("--format", default="pdf")
    p_lec.add_argument("--file")
    p_lec.add_argument("--json")
    p_lec.set_defaults(func=cmd_lecture)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
