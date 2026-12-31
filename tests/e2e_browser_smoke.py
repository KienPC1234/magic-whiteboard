"""Standalone live-server Playwright E2E smoke test for AI Classroom.

Exercises:
- Scenario A: Interactive lesson, deterministic ask_student pause, queued tool blocking.
- Scenario D: Browser reload restoration of StudentPromptBanner.
- Scenario A (cont.): Resuming once via StudentPromptBanner and verifying AI reply.
- Scenario B: Undo/Redo branch invalidation via REST API on the same live server.
- Health: Captures pageerror, severe console.error, and HTTP 5xx responses.

Runs strictly against a temporary SQLite DB and a local mock OpenAI-compatible SSE server.
Does not touch real `data/whiteboard.db` or `data/llm_config.json`.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
SCREENSHOT_DIR = WORKSPACE_ROOT / "outputs" / "e2e_screenshots"

FORMULA_LATEX = "ax^2 + bx + c = 0"
ASK_QUESTION = "Hệ số a cần điều kiện gì để đây là phương trình bậc hai?"
ASK_HINT = "Nếu a = 0 thì bậc của phương trình là bao nhiêu?"
FORBIDDEN_TEXT = "KHÔNG ĐƯỢC XUẤT HIỆN"
STUDENT_ANSWER = "a khác 0"
EVAL_REPLY = "Chính xác! Điều kiện là a ≠ 0."


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def make_sse_bytes(chunks: list[dict[str, Any]]) -> bytes:
    lines = [f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n" for chunk in chunks]
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode("utf-8")


def tool_call_sse(tool_calls: list[dict[str, Any]], content: str = "") -> bytes:
    chunks: list[dict[str, Any]] = []
    if content:
        chunks.append({"choices": [{"delta": {"content": content}, "finish_reason": None}]})
    delta_tcs = [
        {
            "index": idx,
            "id": tc["id"],
            "function": {
                "name": tc["name"],
                "arguments": json.dumps(tc["arguments"], ensure_ascii=False),
            },
        }
        for idx, tc in enumerate(tool_calls)
    ]
    chunks.append({"choices": [{"delta": {"tool_calls": delta_tcs}, "finish_reason": None}]})
    chunks.append({"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
    return make_sse_bytes(chunks)


def text_sse(text: str) -> bytes:
    return make_sse_bytes(
        [
            {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        ]
    )


class MockLLMState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.calls: list[dict[str, Any]] = []

    def next_response(self, payload: dict[str, Any]) -> bytes:
        with self.lock:
            self.calls.append(payload)
            messages = payload.get("messages", [])
            has_formula_result = any(
                m.get("role") == "tool" and m.get("tool_call_id") == "call_formula_1"
                for m in messages
            )
            has_ask_result = any(
                m.get("role") == "tool" and m.get("tool_call_id") == "call_ask_1"
                for m in messages
            )
            has_student_answer = any(
                m.get("role") == "user" and STUDENT_ANSWER in str(m.get("content", ""))
                for m in messages
            )
            has_assistant_prompt = any(
                m.get("role") == "assistant"
                and any(
                    (tc.get("function") or {}).get("name") == "ask_student"
                    for tc in (m.get("tool_calls") or [])
                )
                for m in messages
            )

            if not has_formula_result and not has_assistant_prompt and not has_student_answer:
                return tool_call_sse(
                    [
                        {
                            "id": "call_formula_1",
                            "name": "add_formula",
                            "arguments": {"latex": FORMULA_LATEX},
                        }
                    ],
                    content="Ta bắt đầu với dạng tổng quát phương trình bậc hai.",
                )

            if has_formula_result and not has_ask_result and not has_assistant_prompt and not has_student_answer:
                return tool_call_sse(
                    [
                        {
                            "id": "call_ask_1",
                            "name": "ask_student",
                            "arguments": {"question": ASK_QUESTION, "hint": ASK_HINT},
                        },
                        {
                            "id": "call_forbidden_1",
                            "name": "add_text",
                            "arguments": {"text": FORBIDDEN_TEXT},
                        },
                    ],
                    content="Mình có một câu hỏi nhỏ cho bạn.",
                )

            return text_sse(EVAL_REPLY)


def start_mock_llm_server(port: int, state: MockLLMState) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self.send_response(404)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                payload = {}

            body = state.next_response(payload)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def http_json(method: str, url: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=headers, method=method)
    with urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait_for_server(base_url: str, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            http_json("GET", f"{base_url}/api/sessions")
            return
        except (URLError, OSError, json.JSONDecodeError) as exc:
            last_err = exc
            time.sleep(0.2)
    raise RuntimeError(f"Server at {base_url} did not become ready in {timeout_s}s: {last_err}")


def start_whiteboard_server(tmp_dir: Path, port: int, mock_llm_port: int) -> tuple[Any, threading.Thread]:
    os.environ["LLM_PROVIDER"] = "openai_compat"
    os.environ["LLM_BASE_URL"] = f"http://127.0.0.1:{mock_llm_port}/v1"
    os.environ["LLM_MODEL"] = "mock-tutor"
    os.environ["OPENAI_API_KEY"] = "sk-test-e2e-only"
    os.environ["LLM_THINKING"] = "0"

    if str(WORKSPACE_ROOT) not in sys.path:
        sys.path.insert(0, str(WORKSPACE_ROOT))

    import whiteboard.db as wb_db
    import whiteboard.llm_config as wb_llm

    temp_db_path = tmp_dir / "e2e_whiteboard.db"
    temp_llm_cfg_path = tmp_dir / "e2e_llm_config.json"
    temp_llm_cfg_path.write_text(
        json.dumps(
            {
                "provider": "openai_compat",
                "baseUrl": f"http://127.0.0.1:{mock_llm_port}/v1",
                "apiKey": "sk-test-e2e-only",
                "model": "mock-tutor",
                "thinkingEnabled": False,
                "supportsVision": False,
                "temperature": 0.0,
                "maxSteps": 6,
                "adaptiveTools": False,
            }
        ),
        encoding="utf-8",
    )

    wb_db.DB_PATH = temp_db_path
    wb_llm.LLM_CONFIG_PATH = temp_llm_cfg_path

    # Bind WhiteboardDB default parameter before importing whiteboard.server,
    # because whiteboard.server calls create_app() at module import time.
    orig_init = wb_db.WhiteboardDB.__init__

    def patched_init(self: Any, db_path: Path = temp_db_path) -> None:
        orig_init(self, db_path if db_path != (WORKSPACE_ROOT / "data" / "whiteboard.db") else temp_db_path)

    wb_db.WhiteboardDB.__init__ = patched_init  # type: ignore[method-assign]

    import uvicorn

    import whiteboard.server as wb_server

    app = wb_server.create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    return server, thread


def ensure_chat_tab_open(page: Any) -> None:
    chat_input = page.get_by_label("Câu hỏi của bạn")
    if chat_input.is_visible():
        return
    toggle = page.locator("#classroom-sidebar-toggle")
    if toggle.count() > 0 and toggle.get_attribute("aria-expanded") == "false":
        toggle.click()
        page.wait_for_timeout(250)
    if chat_input.is_visible():
        return
    nav_btns = page.locator(".studio-panel-nav button")
    for i in range(nav_btns.count()):
        txt = (nav_btns.nth(i).inner_text() or "").lower()
        if "hỏi ai" in txt or "chat" in txt or "trò chuyện" in txt:
            nav_btns.nth(i).click()
            page.wait_for_timeout(250)
            if chat_input.is_visible():
                return


def run_e2e() -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    shot_01 = SCREENSHOT_DIR / "01_waiting_for_student.png"
    shot_02 = SCREENSHOT_DIR / "02_after_refresh.png"
    shot_03 = SCREENSHOT_DIR / "03_after_resume.png"

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_5xx: list[str] = []
    assertions: list[dict[str, Any]] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        assertions.append({"name": name, "passed": bool(condition), "detail": detail})
        if not condition:
            raise AssertionError(f"{name} FAILED: {detail}")

    mock_port = find_free_port()
    app_port = find_free_port()
    base_url = f"http://127.0.0.1:{app_port}"
    mock_state = MockLLMState()
    mock_server = start_mock_llm_server(mock_port, mock_state)
    wb_server = None
    wb_thread = None

    try:
        with tempfile.TemporaryDirectory(prefix="wb_e2e_") as tmp_str:
            tmp_dir = Path(tmp_str)
            wb_server, wb_thread = start_whiteboard_server(tmp_dir, app_port, mock_port)
            try:
                wait_for_server(base_url)
                board = http_json("POST", f"{base_url}/api/sessions", {"title": "Bảng thử nghiệm"})

                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context(viewport={"width": 1440, "height": 900})
                    page = context.new_page()

                    page.on("pageerror", lambda err: page_errors.append(str(err)))
                    page.on(
                        "console",
                        lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
                    )
                    page.on(
                        "response",
                        lambda resp: http_5xx.append(f"{resp.status} {resp.url}") if resp.status >= 500 else None,
                    )

                    page.goto(f"{base_url}/?session_id={board['session']['id']}", wait_until="networkidle")
                    page.wait_for_timeout(500)

                    # --- Scenario A: Interactive lesson & deterministic pause ---
                    ensure_chat_tab_open(page)
                    chat_input = page.get_by_label("Câu hỏi của bạn")
                    check("chat_input_visible", chat_input.is_visible(), "Chat textarea should be visible")
                    chat_input.fill("Dạy mình về phương trình bậc hai nhé")
                    send_btn = page.locator("form button[type='submit']").first
                    send_btn.click()

                    banner = page.get_by_role("region", name="Câu hỏi từ giáo viên AI")
                    banner.wait_for(state="visible", timeout=20000)
                    page.wait_for_timeout(400)

                    banner_text = banner.inner_text()
                    check(
                        "scenario_a_banner_question",
                        ASK_QUESTION in banner_text,
                        f"Expected question in banner, got: {banner_text!r}",
                    )

                    # Verify formula rendered on board via API and DOM
                    elements_data = http_json("GET", f"{base_url}/api/elements")
                    board_elements = elements_data.get("elements", [])
                    has_formula_api = any(
                        el.get("type") == "formula" and FORMULA_LATEX in str(el.get("content", "") or el.get("mathSource", ""))
                        for el in board_elements
                    )
                    check(
                        "scenario_a_formula_persisted",
                        has_formula_api,
                        f"Board elements: {[{'type': e.get('type'), 'content': e.get('content'), 'mathSource': e.get('mathSource')} for e in board_elements]}",
                    )

                    has_katex_dom = page.locator(".katex").count() > 0
                    check("scenario_a_formula_rendered_dom", has_katex_dom, "Expected at least one .katex element on page")

                    # Verify queued add_text after ask_student was blocked
                    forbidden_in_api = any(FORBIDDEN_TEXT in json.dumps(el, ensure_ascii=False) for el in board_elements)
                    forbidden_in_dom = FORBIDDEN_TEXT in page.content()
                    check(
                        "scenario_a_forbidden_absent_api",
                        not forbidden_in_api,
                        "Forbidden queued add_text appeared in board API elements",
                    )
                    check(
                        "scenario_a_forbidden_absent_dom",
                        not forbidden_in_dom,
                        "Forbidden queued add_text appeared in DOM",
                    )

                    page.screenshot(path=str(shot_01), full_page=False)

                    # --- Scenario D: Refresh restoration ---
                    page.reload(wait_until="networkidle")
                    banner = page.get_by_role("region", name="Câu hỏi từ giáo viên AI")
                    banner.wait_for(state="visible", timeout=15000)
                    page.wait_for_timeout(400)
                    banner_text_after = banner.inner_text()
                    check(
                        "scenario_d_banner_restored",
                        ASK_QUESTION in banner_text_after,
                        f"Expected same question after reload, got: {banner_text_after!r}",
                    )
                    page.screenshot(path=str(shot_02), full_page=False)

                    # --- Scenario A cont.: Resume once ---
                    answer_box = banner.get_by_label("Câu trả lời của bạn")
                    answer_box.fill(STUDENT_ANSWER)
                    banner.get_by_role("button", name="Gửi trả lời").click()

                    banner.wait_for(state="hidden", timeout=15000)
                    ensure_chat_tab_open(page)
                    page.wait_for_function(
                        "(needle) => document.body.innerText.includes(needle)",
                        arg=EVAL_REPLY,
                        timeout=20000,
                    )
                    page.wait_for_timeout(300)

                    elements_after = http_json("GET", f"{base_url}/api/elements").get("elements", [])
                    check(
                        "scenario_a_resume_forbidden_still_absent",
                        not any(FORBIDDEN_TEXT in json.dumps(el, ensure_ascii=False) for el in elements_after),
                        "Forbidden text appeared after resume",
                    )
                    page.screenshot(path=str(shot_03), full_page=False)

                    # --- Scenario B: Undo/Redo branch invalidation via API ---
                    sessions_data = http_json("GET", f"{base_url}/api/sessions")
                    first_session = sessions_data[0] if isinstance(sessions_data, list) else sessions_data["sessions"][0]
                    sess_id = first_session["id"]
                    page_id = first_session["activePageId"]

                    el_a = http_json(
                        "POST",
                        f"{base_url}/api/elements?session_id={sess_id}",
                        {
                            "pageId": page_id,
                            "type": "text",
                            "x": 120,
                            "y": 400,
                            "w": 200,
                            "h": 48,
                            "content": "A",
                            "author": "student",
                        },
                    )
                    el_id = el_a["id"]
                    http_json(
                        "PATCH",
                        f"{base_url}/api/elements/{el_id}?author=student",
                        {"content": "B"},
                    )
                    undo_res = http_json("POST", f"{base_url}/api/undo?session_id={sess_id}&page_id={page_id}")
                    check("scenario_b_undo_ok", bool(undo_res.get("ok")), f"Undo failed: {undo_res}")
                    after_undo = http_json("GET", f"{base_url}/api/elements?session_id={sess_id}&page_id={page_id}")["elements"]
                    val_after_undo = next((e["content"] for e in after_undo if e["id"] == el_id), None)
                    check("scenario_b_content_after_undo", val_after_undo == "A", f"Expected 'A', got {val_after_undo!r}")

                    http_json(
                        "PATCH",
                        f"{base_url}/api/elements/{el_id}?author=student",
                        {"content": "C"},
                    )
                    redo_res = http_json("POST", f"{base_url}/api/redo?session_id={sess_id}&page_id={page_id}")
                    after_redo = http_json("GET", f"{base_url}/api/elements?session_id={sess_id}&page_id={page_id}")["elements"]
                    val_after_redo = next((e["content"] for e in after_redo if e["id"] == el_id), None)
                    check(
                        "scenario_b_redo_branch_invalidated",
                        val_after_redo == "C" and not redo_res.get("ok"),
                        f"Expected 'C' and redo ok=False, got content={val_after_redo!r}, redo_res={redo_res}",
                    )

                    browser.close()
            finally:
                if wb_server is not None:
                    wb_server.should_exit = True
                if wb_thread is not None:
                    wb_thread.join(timeout=5)
                wb_server = None
                wb_thread = None
    finally:
        if wb_server is not None:
            wb_server.should_exit = True
        if wb_thread is not None:
            wb_thread.join(timeout=5)
        mock_server.shutdown()
        mock_server.server_close()

    return {
        "ok": True,
        "assertions": assertions,
        "mock_llm_calls": len(mock_state.calls),
        "screenshots": [str(shot_01), str(shot_02), str(shot_03)],
        "page_errors": page_errors,
        "console_errors": console_errors,
        "http_5xx": http_5xx,
    }


def main() -> int:
    from playwright.sync_api import Error as PlaywrightError

    try:
        report = run_e2e()
    except (AssertionError, OSError, RuntimeError, ValueError, PlaywrightError) as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
