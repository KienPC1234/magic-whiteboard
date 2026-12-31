"""End-to-end acceptance tests for the Real-Time Collaborative AI Whiteboard.

Runs cleanly under both ``uv run pytest tests/test_whiteboard_e2e.py`` and
``uv run python tests/test_whiteboard_e2e.py`` using an isolated temporary
SQLite database and an ephemeral localhost port (never touches production DB
or port 8765).
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pymupdf
import websockets

ROOT = Path(__file__).resolve().parent.parent

_SERVER_BOOTSTRAP = r"""
import os
import sys
from pathlib import Path

repo_root = Path(sys.argv[1]).resolve()
data_dir = Path(sys.argv[2]).resolve()
db_path = Path(sys.argv[3]).resolve()
port = int(sys.argv[4])

if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

import whiteboard.db as wb_db

wb_db.DATA_DIR = data_dir
wb_db.DB_PATH = db_path
wb_db.UPLOADS_DIR = data_dir / "uploads"
wb_db.SCREENSHOTS_DIR = data_dir / "screenshots"
wb_db.EXPORTS_DIR = data_dir / "exports"
wb_db.ensure_data_dirs()

default_prod_db = (repo_root / "data" / "whiteboard.db").resolve()
orig_init = wb_db.WhiteboardDB.__init__

def _isolated_init(self, path: Path = db_path) -> None:
    target = Path(path).resolve()
    orig_init(self, db_path if target == default_prod_db else path)

wb_db.WhiteboardDB.__init__ = _isolated_init

import uvicorn
import whiteboard.server as wb_server

uvicorn.run(wb_server.app, host="127.0.0.1", port=port, log_level="warning")
"""


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(base_url: str, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    last_err: Exception | None = None
    with httpx.Client(base_url=base_url, timeout=1.5) as client:
        while time.monotonic() < deadline:
            try:
                resp = client.get("/api/health")
                if resp.status_code == 200:
                    return
            except httpx.HTTPError as exc:
                last_err = exc
            time.sleep(0.15)
    raise RuntimeError(f"Isolated server at {base_url} did not become ready within {timeout_s}s: {last_err}")


@contextmanager
def _isolated_server(data_dir: Path, db_path: Path, port: int | None = None) -> Iterator[tuple[str, str]]:
    """Spawn an isolated uvicorn process bound to an ephemeral port and temp DB."""
    chosen_port = port if port is not None else _find_free_port()
    base_url = f"http://127.0.0.1:{chosen_port}"
    ws_url = f"ws://127.0.0.1:{chosen_port}/ws"

    env = os.environ.copy()
    env["WHITEBOARD_HOST"] = "127.0.0.1"
    env["WHITEBOARD_PORT"] = str(chosen_port)
    env["WHITEBOARD_URL"] = base_url
    env["WHITEBOARD_DB_PATH"] = str(db_path)

    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            _SERVER_BOOTSTRAP,
            str(ROOT),
            str(data_dir),
            str(db_path),
            str(chosen_port),
        ],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        try:
            _wait_for_health(base_url)
        except Exception as exc:
            stderr_out = ""
            if proc.poll() is not None and proc.stderr is not None:
                stderr_out = proc.stderr.read()
            raise RuntimeError(f"{exc}\nServer stderr:\n{stderr_out}") from exc
        yield base_url, ws_url
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()


def run_cli(base_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["WHITEBOARD_URL"] = base_url
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "board.py"), *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )


async def _run_ws_and_flows(base_url: str, ws_url: str) -> tuple[str, str]:
    async with websockets.connect(ws_url) as ws:
        hello = json.loads(await ws.recv())
        assert hello["type"] == "connected", f"Unexpected hello: {hello}"
        print("[PASS] WebSocket connected:", hello)

        async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as client:
            # 0. Create an isolated test session
            r = await client.post("/api/sessions", json={"title": "E2E Test Session", "subject": "Toán học"})
            assert r.status_code == 200
            sess_id = r.json()["session"]["id"]
            page_id = r.json()["pages"][0]["id"]
            await ws.recv()  # session_created

            # Test 1: Agent writes f(x) = x^2 and f'(x) = 2x via transactional batch
            batch = {
                "sessionId": sess_id,
                "pageId": page_id,
                "author": "agent",
                "label": "initial_formulas",
                "actions": [
                    {
                        "op": "add",
                        "element": {
                            "type": "formula",
                            "x": 140,
                            "y": 120,
                            "content": "f(x) = x^2",
                            "mathSource": "f(x) = x^2",
                            "style": {"strokeColor": "#0f172a", "fontSize": 22},
                        },
                    },
                    {
                        "op": "add",
                        "element": {
                            "type": "formula",
                            "x": 140,
                            "y": 210,
                            "content": "f'(x) = 2x",
                            "mathSource": "f'(x) = 2x",
                            "style": {"strokeColor": "#0f172a", "fontSize": 22},
                        },
                    },
                ],
            }
            r = await client.post("/api/batch", json=batch)
            assert r.status_code == 200 and r.json()["ok"]
            ev1 = json.loads(await ws.recv())
            ev2 = json.loads(await ws.recv())
            assert ev1["type"] == "element_added" and ev2["type"] == "element_added"
            f2_id = r.json()["results"][1]["id"]
            print("[PASS] Test 1 (Agent writes + live WS sync)")

            # Test 2: Student draws a circle around f'(x) = 2x and selects region
            stroke = {
                "type": "stroke",
                "pageId": page_id,
                "author": "student",
                "points": [[130, 200], [320, 200], [320, 270], [130, 270], [130, 200]],
                "style": {"strokeColor": "#ea580c", "strokeWidth": 3.0},
            }
            r = await client.post(f"/api/elements?session_id={sess_id}", json=stroke)
            assert r.status_code == 200
            student_stroke_id = r.json()["id"]
            await ws.recv()  # element_added

            sel_box = {"x": 130, "y": 200, "width": 190, "height": 70}
            await client.patch(f"/api/sessions/{sess_id}", json={"selectionIds": [f2_id], "selectionBox": sel_box})
            await ws.recv()  # session_updated
            sel = (await client.get(f"/api/selection?session_id={sess_id}")).json()
            assert f2_id in [e["id"] for e in sel["selectedElements"]]
            assert sel["freeSpotRight"][0] > sel_box["x"] + sel_box["width"]
            print("[PASS] Test 2 (Student draws + spatial selection + free spot)")

            # Test 3: Student asks "Tại sao lại là 2x?"
            r = await client.post(
                f"/api/questions?session_id={sess_id}",
                json={
                    "prompt": "Tại sao lại là 2x?",
                    "actionType": "why",
                    "pageId": page_id,
                    "elementIds": [f2_id],
                    "bbox": sel_box,
                },
            )
            assert r.status_code == 200
            qid = r.json()["id"]
            assert "2x" in r.json()["contextText"]
            assert "f'(x) = 2x" in r.json()["mathSources"]
            await ws.recv()  # question_created
            print("[PASS] Test 3 (Ask AI queue captures context & mathSource)")

            # Test 4: Agent responds via real CLI bridge (tools/board.py apply)
            actions_payload = {
                "sessionId": sess_id,
                "pageId": page_id,
                "author": "agent",
                "label": "explain_power_rule",
                "actions": [
                    {
                        "op": "add",
                        "autoPlaceNear": sel_box,
                        "element": {
                            "type": "formula",
                            "content": "\\frac{d}{dx}(x^n) = n x^{n-1} \\Rightarrow \\frac{d}{dx}(x^2) = 2x",
                            "mathSource": "\\frac{d}{dx}(x^n) = n x^{n-1} \\Rightarrow \\frac{d}{dx}(x^2) = 2x",
                            "style": {"strokeColor": "#2563eb", "fontSize": 18},
                        },
                    },
                    {
                        "op": "add",
                        "element": {
                            "type": "arrow",
                            "points": [[325, 235], [375, 235]],
                            "style": {"strokeColor": "#2563eb", "strokeWidth": 2.4},
                        },
                    },
                    {
                        "op": "highlight",
                        "x": 136,
                        "y": 206,
                        "width": 175,
                        "height": 58,
                    },
                    {
                        "op": "answer_question",
                        "questionId": qid,
                        "response": "Áp dụng quy tắc lũy thừa với n = 2: d/dx(x²) = 2·x¹ = 2x.",
                    },
                ],
            }
            with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
                json.dump(actions_payload, tf, ensure_ascii=False)
                tf_path = Path(tf.name)
            try:
                cli_res = json.loads(run_cli(base_url, "apply", "--file", str(tf_path)).stdout)
                assert cli_res["ok"] and len(cli_res["results"]) == 4
            finally:
                tf_path.unlink(missing_ok=True)
            print("[PASS] Test 4 (Agent responds via real CLI bridge)")

            # Test 5: Concurrent write preserves student data
            elements_now = (await client.get(f"/api/elements?session_id={sess_id}&page_id={page_id}")).json()["elements"]
            ids_now = {e["id"] for e in elements_now}
            assert student_stroke_id in ids_now, "Student stroke must be preserved"
            print("[PASS] Test 5 (Student work preserved alongside agent additions)")

            # Test 6: Author-scoped Undo removes agent explanation group WITHOUT deleting student stroke
            undo_res = (await client.post(f"/api/undo?session_id={sess_id}&author=agent&page_id={page_id}")).json()
            assert undo_res["ok"]
            elements_after = (await client.get(f"/api/elements?session_id={sess_id}&page_id={page_id}")).json()["elements"]
            ids_after = {e["id"] for e in elements_after}
            assert student_stroke_id in ids_after, "Student stroke was deleted by agent undo!"
            print("[PASS] Test 6 (Author-scoped Agent Undo keeps student stroke intact)")

            # Test 7: Screenshot fallback works
            shot = (await client.post("/api/screenshot", json={"sessionId": sess_id, "pageId": page_id})).json()
            assert shot["ok"] and Path(shot["path"]).exists()
            print(f"[PASS] Test 7 (Screenshot via {shot['engine']}): {shot['path']}")

            # Test 8: PDF import + annotated PDF export
            doc = pymupdf.open()
            pg = doc.new_page(width=400, height=300)
            pg.insert_text((40, 60), "Cau 1: Tinh dao ham cua f(x) = x^3")
            pdf_bytes = doc.tobytes()
            doc.close()

            imp = await client.post(
                f"/api/documents/import?session_id={sess_id}",
                files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
            )
            assert imp.status_code == 200 and imp.json()["pageCount"] == 1
            pdf_page_id = imp.json()["pages"][0]["id"]
            await client.post(
                f"/api/elements?session_id={sess_id}",
                json={
                    "pageId": pdf_page_id,
                    "type": "text",
                    "author": "agent",
                    "x": 60,
                    "y": 140,
                    "content": "Loi giai: f'(x) = 3x^2",
                    "style": {"strokeColor": "#2563eb", "fontSize": 16},
                },
            )
            exp = (await client.post("/api/export/pdf", json={"sessionId": sess_id, "pageId": pdf_page_id, "mode": "current"})).json()
            assert exp["ok"] and Path(exp["path"]).exists() and Path(exp["path"]).stat().st_size > 100
            print(f"[PASS] Test 8 (PDF import + annotated export): {exp['filename']}")

            # Test 9: Security check rejects foreign Host and Origin
            r_bad_host = await client.get("/api/health", headers={"Host": "evil.example.com"})
            assert r_bad_host.status_code == 403
            r_bad_origin = await client.post(
                "/api/sessions",
                headers={"Origin": "https://evil.example.com"},
                json={"title": "x"},
            )
            assert r_bad_origin.status_code == 403
            print("[PASS] Test 9 (Security Host/Origin middleware returned 403)")

            return sess_id, student_stroke_id


def test_ws_and_flows(tmp_path: Path) -> None:
    data_dir = tmp_path / "wb_data"
    db_path = data_dir / "whiteboard.db"

    with _isolated_server(data_dir, db_path) as (base_url, ws_url):
        sess_id, _stroke_id = asyncio.run(_run_ws_and_flows(base_url, ws_url))

    # Test 11: Persistence across full server restart using the same temp DB
    with (
        _isolated_server(data_dir, db_path) as (base_url, _ws_url),
        httpx.Client(base_url=base_url, timeout=10.0) as client,
    ):
        st = client.get(f"/api/state?session_id={sess_id}").json()
        assert st["session"]["id"] == sess_id
        print("[PASS] Test 11 (Session persisted across stop/restart)")

        # Test 12: Check built React SPA is served at /
        root_html = client.get("/")
        assert root_html.status_code == 200
        assert "AI Classroom" in root_html.text and 'id="root"' in root_html.text
        print(f"[PASS] Test 12 (Built React SPA served at {base_url}/)")


def test_mcp_import() -> None:
    res = subprocess.run(
        [
            sys.executable,
            "-c",
            "import asyncio; from whiteboard.mcp_server import mcp; tools = asyncio.run(mcp.list_tools()); print('MCP tools:', len(tools))",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    print("[PASS] Test 10 (MCP server):", res.stdout.strip())


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="wb_e2e_cli_") as tmp_dir:
        test_ws_and_flows(Path(tmp_dir))
    test_mcp_import()
    print("ALL 12 ACCEPTANCE TESTS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
