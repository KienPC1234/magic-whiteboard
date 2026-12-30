"""End-to-end acceptance tests for the Real-Time Collaborative AI Whiteboard."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
import pymupdf
import websockets

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = "http://127.0.0.1:8765"
WS_URL = "ws://127.0.0.1:8765/ws"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "board.py"), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )


async def test_ws_and_flows() -> None:
    async with websockets.connect(WS_URL) as ws:
        hello = json.loads(await ws.recv())
        assert hello["type"] == "connected", f"Unexpected hello: {hello}"
        print("[PASS] WebSocket connected:", hello)

        async with httpx.AsyncClient(base_url=BASE_URL, timeout=15.0) as client:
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
                cli_res = json.loads(run_cli("apply", "--file", str(tf_path)).stdout)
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

            # Return test session id for restart persistence check
            return sess_id, student_stroke_id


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
    run_cli("start")
    try:
        sess_id, _stroke_id = asyncio.run(test_ws_and_flows())
        test_mcp_import()
    finally:
        run_cli("stop")

    # Test 11: Persistence across full server restart
    run_cli("start")
    try:
        with httpx.Client(base_url=BASE_URL, timeout=10.0) as client:
            st = client.get(f"/api/state?session_id={sess_id}").json()
            assert st["session"]["id"] == sess_id
            print("[PASS] Test 11 (Session persisted across stop/restart)")
            # Check frontend HTML is served at /
            root_html = client.get("/")
            assert root_html.status_code == 200 and "AI Learning Whiteboard" in root_html.text
            print("[PASS] Test 12 (Built React SPA served at http://127.0.0.1:8765/)")
    finally:
        run_cli("stop")

    print("ALL 12 ACCEPTANCE TESTS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
