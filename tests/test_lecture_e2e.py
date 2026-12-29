"""Seed a complete Derivative lecture and run E2E verification for Lecture Script."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = "http://127.0.0.1:8765"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / "board.py"), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )


def main() -> int:
    run_cli("start")
    try:
        with httpx.AsyncClient if False else httpx.Client(base_url=BASE_URL, timeout=20.0) as client:
            # 1. Create a fresh dedicated session for the complete Derivative Lecture
            r = client.post("/api/sessions", json={"title": "Bài giảng: Đạo hàm & Tiếp tuyến", "subject": "Toán học"})
            assert r.status_code == 200
            sess_id = r.json()["session"]["id"]
            page_id = r.json()["pages"][0]["id"]

            # 2. Agent writes formulas & embeds interactive derivative simulation on the Whiteboard
            batch = {
                "sessionId": sess_id,
                "pageId": page_id,
                "author": "agent",
                "label": "seed_derivative_board",
                "actions": [
                    {
                        "op": "add",
                        "element": {
                            "id": "el_fx_sq",
                            "type": "formula",
                            "x": 80,
                            "y": 60,
                            "width": 220,
                            "height": 60,
                            "content": "f(x) = x^2",
                            "mathSource": "f(x) = x^2",
                            "style": {"strokeColor": "#0f172a", "fontSize": 24},
                        },
                    },
                    {
                        "op": "add",
                        "element": {
                            "id": "el_dfx_def",
                            "type": "formula",
                            "x": 340,
                            "y": 60,
                            "width": 360,
                            "height": 74,
                            "content": "f'(x) = \\lim_{h \\to 0} \\frac{f(x+h) - f(x)}{h}",
                            "mathSource": "f'(x) = \\lim_{h \\to 0} \\frac{f(x+h) - f(x)}{h}",
                            "style": {"strokeColor": "#7c3aed", "fontSize": 20},
                        },
                    },
                    {
                        "op": "add",
                        "element": {
                            "id": "el_dfx_res",
                            "type": "formula",
                            "x": 80,
                            "y": 150,
                            "width": 240,
                            "height": 60,
                            "content": "f'(x) = 2x",
                            "mathSource": "f'(x) = 2x",
                            "style": {"strokeColor": "#16a34a", "fontSize": 24},
                        },
                    },
                    {
                        "op": "add",
                        "element": {
                            "id": "el_sim_deriv",
                            "type": "simulation",
                            "x": 80,
                            "y": 240,
                            "width": 740,
                            "height": 470,
                            "content": "/simulations/derivative-tangent.html",
                            "meta": {"title": "Mô phỏng Đạo hàm & Tiếp tuyến", "simKey": "derivative"},
                        },
                    },
                ],
            }
            br = client.post("/api/batch", json=batch)
            assert br.status_code == 200 and br.json()["ok"]
            print("[PASS] 1-2. Whiteboard formulas and interactive derivative simulation created")

            # 3. Create Lecture Script synchronized with those exact elements
            lec_res = client.post(
                "/api/lectures",
                json={
                    "sessionId": sess_id,
                    "pageId": page_id,
                    "title": "Đạo hàm là gì? Từ cát tuyến đến tiếp tuyến",
                    "subject": "Toán học",
                    "summary": "Bài giảng đồng bộ giữa đồ thị tương tác trên bảng và lời giảng đọc từng bước.",
                },
            )
            assert lec_res.status_code == 200
            lec_id = lec_res.json()["lecture"]["id"]

            steps_payload = [
                {
                    "stepId": "step-01",
                    "title": "Bức tranh trực quan: Độ dốc tại một điểm",
                    "narration": (
                        "Hãy nhìn vào đường cong f(x) = x² và đồ thị mô phỏng bên dưới. Khi bạn đi bộ từ trái sang phải "
                        "trên một ngọn đồi cong, độ dốc dưới chân bạn thay đổi liên tục.\n\n"
                        "Đạo hàm giúp chúng ta trả lời một câu hỏi rất đời thường: ngay tại đúng một điểm x, "
                        "đường cong đang dốc lên hay dốc xuống, và dốc mạnh đến mức nào?"
                    ),
                    "formulas": ["f(x) = x^2"],
                    "elementIds": ["el_fx_sq", "el_sim_deriv"],
                    "highlightIds": ["el_fx_sq"],
                    "focusBBox": {"x": 60, "y": 40, "width": 780, "height": 400},
                    "simulationActions": [
                        {"label": "Đặt x₀ = 1.0", "target": "derivative", "params": {"funcKey": "quadratic", "x0": 1.0, "h": 1.2}},
                        {"label": "Đặt x₀ = 2.0", "target": "derivative", "params": {"funcKey": "quadratic", "x0": 2.0, "h": 1.0}},
                    ],
                },
                {
                    "stepId": "step-02",
                    "title": "Cát tuyến tiến về tiếp tuyến khi h → 0",
                    "narration": (
                        "Để đo độ dốc tại một điểm P(x, f(x)), ban đầu ta lấy thêm một điểm Q cách đó một đoạn nhỏ h. "
                        "Đường thẳng nối P và Q gọi là cát tuyến, có độ dốc bằng tỉ số (f(x+h) − f(x)) / h.\n\n"
                        "Khi ta cho h co nhỏ dần về 0, điểm Q trượt lại sát P, và đường cát tuyến màu cam xoay dần "
                        "về đúng đường tiếp tuyến màu xanh lá. Giới hạn của độ dốc ấy chính là đạo hàm f'(x)."
                    ),
                    "formulas": ["f'(x) = \\lim_{h \\to 0} \\frac{f(x+h) - f(x)}{h}"],
                    "elementIds": ["el_dfx_def", "el_sim_deriv"],
                    "highlightIds": ["el_dfx_def"],
                    "focusBBox": {"x": 80, "y": 40, "width": 760, "height": 500},
                    "simulationActions": [
                        {"label": "Cho h → 0", "target": "derivative", "params": {"mode": "shrinkH", "h": 1.5}},
                        {"label": "Đặt lại góc nhìn", "target": "derivative", "params": {"mode": "idle", "x0": 1.0, "h": 1.5}},
                    ],
                    "thinkingQuestion": "Tại sao ta không thể thay thẳng h = 0 vào phân số (f(x+h) − f(x)) / h?",
                },
                {
                    "stepId": "step-03",
                    "title": "Kết quả cho f(x) = x²: Vì sao lại là 2x?",
                    "narration": (
                        "Áp dụng định nghĩa vào f(x) = x², ta khai triển (x + h)² = x² + 2xh + h². "
                        "Sau khi trừ đi x², phần còn lại là 2xh + h². Chia cho h (khi h ≠ 0), ta còn lại 2x + h.\n\n"
                        "Cuối cùng, khi h → 0 thì số hạng h biến mất, chỉ còn đúng 2x. "
                        "Nghĩa là ở x = 2, độ dốc bằng 4; ở x = 3, độ dốc bằng 6."
                    ),
                    "formulas": ["\\frac{(x+h)^2 - x^2}{h} = 2x + h \\xrightarrow{h \\to 0} 2x"],
                    "elementIds": ["el_fx_sq", "el_dfx_res"],
                    "highlightIds": ["el_dfx_res"],
                    "focusBBox": {"x": 60, "y": 50, "width": 320, "height": 180},
                    "explanations": [
                        {
                            "level": "basic",
                            "title": "Quy tắc tổng quát",
                            "content": "Với mọi hàm lũy thừa x^n, ta có (x^n)' = n · x^(n-1). Khi n = 2, ta thu được 2x.",
                            "author": "agent",
                        }
                    ],
                },
            ]
            for st in steps_payload:
                sr = client.post(f"/api/lectures/{lec_id}/steps", json=st)
                assert sr.status_code == 200
            print("[PASS] 3-4. Lecture Script created with 3 synchronized Teaching Steps")

            # 4. Student navigates to step-02 and saves scroll position
            psr = client.patch(f"/api/lectures/{lec_id}/state", json={"currentStepId": "step-02", "scrollY": 240.0})
            assert psr.status_code == 200
            assert psr.json()["currentStepId"] == "step-02"
            assert psr.json()["scrollY"] == 240.0
            print("[PASS] 5-6. Reading step & scroll position persisted")

            # 5. Student marks step-02 confusing and selects a text passage to ask AI
            client.patch(f"/api/lectures/{lec_id}/steps/step-02", json={"status": "confusing"})
            sel_res = client.post(
                f"/api/lectures/{lec_id}/selection",
                json={
                    "stepId": "step-02",
                    "text": "đường cát tuyến màu cam xoay dần về đúng đường tiếp tuyến màu xanh lá",
                    "actionType": "simpler",
                    "enqueue": True,
                },
            )
            assert sel_res.status_code == 200 and sel_res.json()["question"]["status"] == "pending"
            print("[PASS] 7-8. Interactive reading selection enqueued into Ask AI queue")

            # 6. Agent reads confusing sections & appends progressive explanation WITHOUT overwriting narration
            conf = client.get(f"/api/lectures/{lec_id}/confusing").json()
            assert any(item["stepId"] == "step-02" for item in conf["items"])
            orig_narration = client.get(f"/api/lectures/{lec_id}").json()["steps"][1]["narration"]

            exp_res = client.post(
                f"/api/lectures/{lec_id}/steps/step-02/explanations",
                json={
                    "level": "intuition",
                    "title": "Hình ảnh thực tế dễ nhớ",
                    "content": "Hãy tưởng tượng bạn đi từ km 0 đến km 2 trong 2 phút: tốc độ trung bình là cát tuyến. Còn kim đồng hồ tốc độ ngay lúc bấm giờ là tiếp tuyến.",
                    "author": "agent",
                },
            )
            assert exp_res.status_code == 200
            updated_step = exp_res.json()
            assert updated_step["narration"] == orig_narration, "Original narration must remain intact!"
            assert len(updated_step["explanations"]) == 1
            print("[PASS] 9. Agent appended intuition explanation without overwriting narration")

            # 7. Export Markdown, HTML, and PDF
            for fmt in ("markdown", "html", "pdf"):
                ex = client.post(f"/api/lectures/{lec_id}/export", json={"format": fmt}).json()
                assert ex["ok"] and Path(ex["path"]).exists() and Path(ex["path"]).stat().st_size > 100
                print(f"[PASS] 10. Exported lecture ({fmt}): {ex['filename']}")

            # 8. Verify MCP server exposes all 27 tools (15 whiteboard + 12 lecture)
            mcp_check = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import asyncio; from whiteboard.mcp_server import mcp; t = asyncio.run(mcp.list_tools()); print(len(t))",
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            count = int(mcp_check.stdout.strip())
            assert count >= 27, f"Expected >= 27 MCP tools, got {count}"
            print(f"[PASS] MCP Server exposes {count} tools")

    finally:
        run_cli("stop")

    # 9. Verify persistence across full restart
    run_cli("start")
    try:
        with httpx.Client(base_url=BASE_URL, timeout=15.0) as client:
            restored = client.get(f"/api/lectures/{lec_id}").json()
            assert restored["lecture"]["currentStepId"] == "step-02"
            assert restored["lecture"]["scrollY"] == 240.0
            assert len(restored["steps"]) == 3
            assert len(restored["steps"][1]["explanations"]) == 1
            print("[PASS] 11. Full lecture state & scroll position persisted across server restart")
    finally:
        run_cli("stop")

    print("ALL LECTURE SCRIPT E2E TESTS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
