"""Standalone live-server Playwright E2E suite for AI Classroom (Scenarios C, E, F, G).

Exercises:
- Scenario C: WebSocket disconnect, REST mutations while offline, automatic reconnect & reconciliation.
- Scenario E: Document import (PNG + PDF via pymupdf), selection, agent annotation, reload persistence.
- Scenario F: Interactive simulation mount (iframe), param update, undo/redo, reload persistence, DOM cleanup on delete.
- Scenario G: Streaming cancellation, ask_student cancellation, session switching & cross-session isolation.

Runs strictly against a temporary SQLite DB, temporary LLM config, ephemeral ports,
and a local deterministic mock OpenAI-compatible SSE server.
Does not touch real `data/whiteboard.db` or `data/llm_config.json`.
"""

from __future__ import annotations

import json
import logging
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
logger = logging.getLogger(__name__)

# Scenario C constants
C_INIT_TEXT = "WS-INIT-ELEMENT"
C_UPDATED_TEXT = "WS-INIT-UPDATED"
C_OFFLINE_TEXT = "WS-OFFLINE-ADDED"
C_REPLY_BEFORE = "C_OK_BEFORE"
C_REPLY_AFTER = "C_OK_AFTER"

# Scenario E constants
E_PDF_MARKER = "Quadratic Formula: ax^2 + bx + c = 0"
E_ANNOT_TEXT = "ANNOT_NOTE: He so a != 0"
E_REPLY_TEXT = "Da chu thich tai lieu thanh cong."

# Scenario F constants
F_SIM_ID = "projectile-motion"
F_SIM_URL = "/simulations/projectile-motion.html"
F_SIM_TITLE = "Chuyển động Ném xiên (RK4 có lực cản)"

# Scenario G constants
G_PARTIAL_TEXT = "G1_PARTIAL_START"
G_LEAK_TEXT = "G1_LEAK_AFTER_CANCEL"
G_ASK_QUESTION = "G1_QUESTION_TO_CANCEL: Ban da san sang tiep tuc chua?"
G_S2_BOARD_TEXT = "G2_BOARD_NOTE"
G_S2_REPLY = "G2_REPLY_OK"


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def make_sse_chunk(delta: dict[str, Any], finish_reason: str | None = None) -> bytes:
    payload = {"choices": [{"delta": delta, "finish_reason": finish_reason}]}
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()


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
        self.g_stream_started = threading.Event()
        self.g_stream_release = threading.Event()

    def last_user_text(self, payload: dict[str, Any]) -> str:
        messages = payload.get("messages", [])
        for msg in reversed(messages):
            if msg.get("role") == "user":
                return str(msg.get("content", ""))
        return ""

    def has_tool_result(self, payload: dict[str, Any], tool_call_id: str) -> bool:
        return any(
            m.get("role") == "tool" and m.get("tool_call_id") == tool_call_id
            for m in payload.get("messages", [])
        )

    def custom_response(self, payload: dict[str, Any], user_text: str) -> bytes | None:
        return None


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

            with state.lock:
                state.calls.append(payload)

            user_text = state.last_user_text(payload)

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            try:
                custom = state.custom_response(payload, user_text)
                if custom is not None:
                    self.wfile.write(custom)
                    self.wfile.flush()
                    return

                # Scenario G: streaming pause
                if "G_STREAM_PAUSE" in user_text:
                    self.wfile.write(make_sse_chunk({"content": G_PARTIAL_TEXT}))
                    self.wfile.flush()
                    state.g_stream_started.set()
                    state.g_stream_release.wait(timeout=12.0)
                    self.wfile.write(make_sse_chunk({"content": f" {G_LEAK_TEXT}"}))
                    self.wfile.write(make_sse_chunk({}, finish_reason="stop"))
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    return

                # Scenario G: ask_student then cancel
                if "G_ASK_CANCEL" in user_text:
                    if not state.has_tool_result(payload, "call_g_ask_1"):
                        body = tool_call_sse(
                            [
                                {
                                    "id": "call_g_ask_1",
                                    "name": "ask_student",
                                    "arguments": {
                                        "question": G_ASK_QUESTION,
                                        "hint": "Ban co the nhan Huy.",
                                    },
                                }
                            ],
                            content="Minh hoi nhanh mot cau.",
                        )
                    else:
                        body = text_sse("Da nhan phan hoi G1.")
                    self.wfile.write(body)
                    self.wfile.flush()
                    return

                # Scenario G: session 2 isolated reply + board note
                if "G_SESSION_2_HELLO" in user_text:
                    if not state.has_tool_result(payload, "call_g2_note_1"):
                        body = tool_call_sse(
                            [
                                {
                                    "id": "call_g2_note_1",
                                    "name": "add_text",
                                    "arguments": {"text": G_S2_BOARD_TEXT},
                                }
                            ],
                            content="Dang ghi chu tren phien 2.",
                        )
                    else:
                        body = text_sse(G_S2_REPLY)
                    self.wfile.write(body)
                    self.wfile.flush()
                    return

                # Scenario E: annotate document
                if "E_ANNOTATE_DOC" in user_text:
                    if not state.has_tool_result(payload, "call_e_annot_1"):
                        body = tool_call_sse(
                            [
                                {
                                    "id": "call_e_annot_1",
                                    "name": "add_text",
                                    "arguments": {"text": E_ANNOT_TEXT},
                                }
                            ],
                            content="Mình sẽ chú thích trực tiếp bên cạnh tài liệu.",
                        )
                    else:
                        body = text_sse(E_REPLY_TEXT)
                    self.wfile.write(body)
                    self.wfile.flush()
                    return

                # Scenario C: before/after reconnect
                if "C_BEFORE_DISCONNECT" in user_text:
                    self.wfile.write(text_sse(C_REPLY_BEFORE))
                    self.wfile.flush()
                    return

                if "C_AFTER_RECONNECT" in user_text:
                    self.wfile.write(text_sse(C_REPLY_AFTER))
                    self.wfile.flush()
                    return

                self.wfile.write(text_sse("MOCK_DEFAULT_REPLY"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def http_json(method: str, url: str, payload: dict[str, Any] | None = None) -> Any:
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


def start_whiteboard_server(
    tmp_dir: Path, port: int, mock_llm_port: int, *, dist_dir: Path | None = None,
) -> tuple[Any, threading.Thread]:
    os.environ["LLM_PROVIDER"] = "openai_compat"
    os.environ["LLM_BASE_URL"] = f"http://127.0.0.1:{mock_llm_port}/v1"
    os.environ["LLM_MODEL"] = "mock-tutor"
    os.environ["OPENAI_API_KEY"] = "sk-test-e2e-only"
    os.environ["LLM_THINKING"] = "0"

    if str(WORKSPACE_ROOT) not in sys.path:
        sys.path.insert(0, str(WORKSPACE_ROOT))

    import whiteboard.context as wb_context
    import whiteboard.db as wb_db
    import whiteboard.learning_sync as wb_learning_sync
    import whiteboard.llm_config as wb_llm

    temp_db_path = tmp_dir / "e2e_scenarios.db"
    temp_llm_cfg_path = tmp_dir / "e2e_scenarios_llm_config.json"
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
    wb_db.DATA_DIR = tmp_dir
    wb_db.UPLOADS_DIR = tmp_dir / "uploads"
    wb_db.SCREENSHOTS_DIR = tmp_dir / "screenshots"
    wb_db.EXPORTS_DIR = tmp_dir / "exports"
    wb_context.MEMORY_DIR = tmp_dir / "memory"
    wb_learning_sync.MEMORY_DIR = wb_context.MEMORY_DIR
    wb_llm.LLM_CONFIG_PATH = temp_llm_cfg_path

    orig_init = wb_db.WhiteboardDB.__init__

    def patched_init(self: Any, db_path: Path = temp_db_path) -> None:
        orig_init(self, db_path if db_path != (WORKSPACE_ROOT / "data" / "whiteboard.db") else temp_db_path)

    wb_db.WhiteboardDB.__init__ = patched_init  # type: ignore[method-assign]

    import uvicorn

    import whiteboard.server as wb_server

    if dist_dir is not None:
        wb_server.WEB_DIST_DIR = dist_dir
    app = wb_server.create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    return server, thread


def generate_sample_png(path: Path) -> None:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (420, 240), color=(245, 248, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(16, 16), (404, 224)], outline=(37, 99, 235), width=4)
    draw.line([(40, 200), (380, 40)], fill=(220, 38, 38), width=4)
    draw.ellipse([(170, 90), (250, 170)], outline=(22, 163, 74), width=4)
    img.save(path, format="PNG")


def generate_sample_pdf(path: Path) -> None:
    import fitz  # pymupdf

    doc = fitz.open()
    page = doc.new_page(width=595, height=420)
    page.insert_text((48, 72), "E2E Sample Worksheet", fontsize=22, color=(0.06, 0.09, 0.16))
    page.insert_text((48, 130), E_PDF_MARKER, fontsize=16, color=(0.15, 0.39, 0.92))
    page.insert_text((48, 180), "Condition: a != 0", fontsize=14, color=(0.2, 0.2, 0.2))
    doc.save(str(path))
    doc.close()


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


def send_chat(page: Any, text: str) -> None:
    ensure_chat_tab_open(page)
    chat_input = page.get_by_label("Câu hỏi của bạn")
    chat_input.fill(text)
    page.locator("form button[type='submit']").first.click()


def create_session(base_url: str, title: str, subject: str = "Toán học") -> tuple[str, str]:
    res = http_json("POST", f"{base_url}/api/sessions", {"title": title, "subject": subject})
    sess = res["session"]
    page_id = sess["activePageId"] or res["pages"][0]["id"]
    return sess["id"], page_id


def count_text_occurrences(haystack: str, needle: str) -> int:
    return haystack.count(needle)


def run_scenarios() -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    shot_c = SCREENSHOT_DIR / "c_reconnect.png"
    shot_e = SCREENSHOT_DIR / "e_document.png"
    shot_f = SCREENSHOT_DIR / "f_simulation.png"
    shot_g = SCREENSHOT_DIR / "g_cancel_switch.png"

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_5xx: list[str] = []
    assertions: list[dict[str, Any]] = []

    def check(scenario: str, name: str, condition: bool, detail: str = "") -> None:
        assertions.append({"scenario": scenario, "name": name, "passed": bool(condition), "detail": detail})

    def scenario_failed(scenario: str) -> bool:
        return any(a["scenario"] == scenario and not a["passed"] for a in assertions)

    mock_port = find_free_port()
    app_port = find_free_port()
    base_url = f"http://127.0.0.1:{app_port}"
    mock_state = MockLLMState()
    mock_server = start_mock_llm_server(mock_port, mock_state)
    wb_server = None
    wb_thread = None

    try:
        with tempfile.TemporaryDirectory(prefix="wb_e2e_scen_") as tmp_str:
            tmp_dir = Path(tmp_str)
            png_path = tmp_dir / "sample_diagram.png"
            pdf_path = tmp_dir / "sample_worksheet.pdf"
            generate_sample_png(png_path)
            generate_sample_pdf(pdf_path)

            wb_server, wb_thread = start_whiteboard_server(tmp_dir, app_port, mock_port)
            try:
                wait_for_server(base_url)

                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context(viewport={"width": 1440, "height": 900})
                    # Track & allow deterministic WS disconnect/block for Scenario C
                    context.add_init_script(
                        """
                        (() => {
                          const OrigWS = window.WebSocket;
                          window.__wsSockets = [];
                          window.__blockWs = false;
                          window.__wsOpenCount = 0;
                          class WrappedWS extends OrigWS {
                            constructor(url, protocols) {
                              if (window.__blockWs) {
                                // Create a dummy target that closes immediately on next tick
                                super(url, protocols);
                                setTimeout(() => { try { this.close(4000, 'e2e_blocked'); } catch {} }, 10);
                              } else {
                                super(url, protocols);
                              }
                              window.__wsSockets.push(this);
                              this.addEventListener('open', () => {
                                if (window.__blockWs) {
                                  try { this.close(4000, 'e2e_blocked'); } catch {}
                                  return;
                                }
                                window.__wsOpenCount += 1;
                              });
                            }
                          }
                          window.WebSocket = WrappedWS;
                          window.__dropAllWs = () => {
                            for (const s of window.__wsSockets) {
                              try {
                                if (s.readyState === OrigWS.OPEN || s.readyState === OrigWS.CONNECTING) {
                                  s.close(4001, 'e2e_disconnect');
                                }
                              } catch {}
                            }
                          };
                        })();
                        """
                    )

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

                    # ==========================================================
                    # SCENARIO C: WebSocket reconnect & reconciliation
                    # ==========================================================
                    try:
                        c_sid, c_pid = create_session(base_url, "Scenario C - Reconnect")
                        c_el = http_json(
                            "POST",
                            f"{base_url}/api/elements?session_id={c_sid}",
                            {
                                "pageId": c_pid,
                                "type": "text",
                                "x": 140,
                                "y": 140,
                                "width": 260,
                                "height": 50,
                                "content": C_INIT_TEXT,
                                "author": "student",
                            },
                        )
                        c_el_id = c_el["id"]

                        page.goto(f"{base_url}/?session_id={c_sid}&page_id={c_pid}", wait_until="networkidle")
                        page.wait_for_function("() => window.__wsOpenCount >= 1", timeout=10000)
                        page.wait_for_function(
                            "(needle) => document.body.innerText.includes(needle)",
                            arg=C_INIT_TEXT,
                            timeout=10000,
                        )

                        # Confirm agent works before disconnect
                        send_chat(page, "C_BEFORE_DISCONNECT")
                        page.wait_for_function(
                            "(needle) => document.body.innerText.includes(needle)",
                            arg=C_REPLY_BEFORE,
                            timeout=15000,
                        )

                        open_count_before = int(page.evaluate("() => window.__wsOpenCount"))

                        # Block and close WS
                        page.evaluate("() => { window.__blockWs = true; window.__dropAllWs(); }")
                        page.wait_for_timeout(400)

                        # Mutate board state via REST while disconnected
                        http_json(
                            "PATCH",
                            f"{base_url}/api/elements/{c_el_id}?author=student",
                            {"content": C_UPDATED_TEXT},
                        )
                        http_json(
                            "POST",
                            f"{base_url}/api/elements?session_id={c_sid}",
                            {
                                "pageId": c_pid,
                                "type": "text",
                                "x": 140,
                                "y": 240,
                                "width": 260,
                                "height": 50,
                                "content": C_OFFLINE_TEXT,
                                "author": "student",
                            },
                        )

                        # Verify disconnected state actually held briefly before unblocking
                        page.wait_for_timeout(500)
                        # Restore WS connections
                        page.evaluate("() => { window.__blockWs = false; }")
                        page.wait_for_function(
                            "(prev) => window.__wsOpenCount > prev",
                            arg=open_count_before,
                            timeout=15000,
                        )

                        # Wait for loadState reconciliation
                        page.wait_for_function(
                            "([u, o]) => document.body.innerText.includes(u) && document.body.innerText.includes(o)",
                            arg=[C_UPDATED_TEXT, C_OFFLINE_TEXT],
                            timeout=15000,
                        )
                        page.wait_for_timeout(300)

                        api_c_elements = http_json(
                            "GET", f"{base_url}/api/elements?session_id={c_sid}&page_id={c_pid}"
                        )["elements"]
                        api_updated_count = sum(1 for e in api_c_elements if e.get("content") == C_UPDATED_TEXT)
                        api_offline_count = sum(1 for e in api_c_elements if e.get("content") == C_OFFLINE_TEXT)
                        dom_c_text = page.locator("body").inner_text()
                        dom_updated_count = count_text_occurrences(dom_c_text, C_UPDATED_TEXT)
                        dom_offline_count = count_text_occurrences(dom_c_text, C_OFFLINE_TEXT)

                        check(
                            "C",
                            "reconciled_updated_element_no_dup",
                            api_updated_count == 1 and dom_updated_count == 1,
                            f"api={api_updated_count}, dom={dom_updated_count}",
                        )
                        check(
                            "C",
                            "reconciled_offline_element_no_dup",
                            api_offline_count == 1 and dom_offline_count == 1,
                            f"api={api_offline_count}, dom={dom_offline_count}",
                        )
                        check(
                            "C",
                            "no_stale_prompt_banner",
                            page.get_by_role("region", name="Câu hỏi từ giáo viên AI").count() == 0,
                            "StudentPromptBanner should not be visible",
                        )

                        # Confirm agent still usable after reconnect
                        send_chat(page, "C_AFTER_RECONNECT")
                        page.wait_for_function(
                            "(needle) => document.body.innerText.includes(needle)",
                            arg=C_REPLY_AFTER,
                            timeout=15000,
                        )
                        check(
                            "C",
                            "agent_usable_after_reconnect",
                            C_REPLY_AFTER in page.locator("body").inner_text(),
                            f"Expected {C_REPLY_AFTER!r} in DOM",
                        )
                        page.screenshot(path=str(shot_c), full_page=False)
                    except Exception as exc:
                        logger.exception("WebSocket reconnect journey failed")
                        check("C", "scenario_c_exception", False, f"{type(exc).__name__}: {exc}")

                    # ==========================================================
                    # SCENARIO E: Document interaction (PNG + PDF + Annotation)
                    # ==========================================================
                    try:
                        e_sid, e_pid = create_session(base_url, "Scenario E - Documents")
                        page.goto(f"{base_url}/?session_id={e_sid}&page_id={e_pid}", wait_until="networkidle")
                        page.wait_for_timeout(400)

                        # Upload PNG via real UI file input
                        file_input = page.locator("input[type='file']").first
                        file_input.set_input_files(str(png_path))
                        page.wait_for_function(
                            "() => document.querySelectorAll(\"img[src*='/files/uploads/']\").length >= 1",
                            timeout=15000,
                        )
                        e_els_after_png = http_json(
                            "GET", f"{base_url}/api/elements?session_id={e_sid}&page_id={e_pid}"
                        )["elements"]
                        has_png_el = any(el.get("type") == "image" and "/files/uploads/" in str(el.get("content", "")) for el in e_els_after_png)
                        check("E", "png_uploaded_and_rendered", has_png_el, f"elements={len(e_els_after_png)}")

                        # Upload PDF via real UI file input (creates dedicated pdf_page & activates it)
                        with page.expect_response(lambda response: "/api/documents/import?" in response.url, timeout=20_000) as upload:
                            file_input.set_input_files(str(pdf_path))
                        imported = upload.value
                        assert imported.ok, imported.text()
                        imported_page = imported.json()["pages"][0]["id"]
                        page.locator(f'[data-board-ready="{imported_page}"]').wait_for(timeout=15_000)

                        e_state = http_json("GET", f"{base_url}/api/state?session_id={e_sid}")
                        e_active_pid = e_state["activePageId"]
                        e_pdf_els = [el for el in e_state["elements"] if el.get("type") == "pdf_page"]
                        check(
                            "E",
                            "pdf_imported_to_board",
                            len(e_pdf_els) >= 1,
                            f"activePageId={e_active_pid}, pdf_page_count={len(e_pdf_els)}",
                        )
                        page.wait_for_function(
                            "() => document.querySelectorAll(\"img[src*='/files/uploads/']\").length >= 1",
                            timeout=15000,
                        )
                        pdf_el = e_pdf_els[0]
                        pdf_el_id = pdf_el["id"]

                        # Select a region on the PDF page
                        http_json(
                            "PATCH",
                            f"{base_url}/api/sessions/{e_sid}",
                            {
                                "selectionIds": [pdf_el_id],
                                "selectionBox": {
                                    "x": pdf_el["x"] + 40,
                                    "y": pdf_el["y"] + 80,
                                    "width": 320,
                                    "height": 90,
                                },
                            },
                        )

                        # Trigger agent annotation
                        send_chat(page, "E_ANNOTATE_DOC: Chú thích giúp mình công thức trên tài liệu")
                        page.wait_for_function(
                            "(needle) => document.body.innerText.includes(needle)",
                            arg=E_ANNOT_TEXT,
                            timeout=20000,
                        )

                        e_els_after_annot = http_json(
                            "GET", f"{base_url}/api/elements?session_id={e_sid}&page_id={e_active_pid}"
                        )["elements"]
                        still_has_pdf = any(el["id"] == pdf_el_id and el["type"] == "pdf_page" for el in e_els_after_annot)
                        has_annot = any(E_ANNOT_TEXT in str(el.get("content", "")) for el in e_els_after_annot)
                        check(
                            "E",
                            "annotation_coexists_with_intact_pdf",
                            still_has_pdf and has_annot,
                            f"still_has_pdf={still_has_pdf}, has_annot={has_annot}",
                        )

                        # Reload browser at session URL & confirm active PDF page + annotation persist
                        page.goto(f"{base_url}/?session_id={e_sid}", wait_until="networkidle")
                        page.wait_for_function(
                            "(needle) => document.body.innerText.includes(needle)",
                            arg=E_ANNOT_TEXT,
                            timeout=15000,
                        )
                        img_reload_count = page.locator("img[src*='/files/uploads/']").count()
                        has_pdf_img_reload = img_reload_count >= 1
                        check(
                            "E",
                            "document_and_annotation_persist_after_reload",
                            has_pdf_img_reload and E_ANNOT_TEXT in page.locator("body").inner_text(),
                            f"img_count={img_reload_count}",
                        )
                        page.screenshot(path=str(shot_e), full_page=False)
                    except Exception as exc:
                        logger.exception("Document journey failed")
                        check("E", "scenario_e_exception", False, f"{type(exc).__name__}: {exc}")

                    # ==========================================================
                    # SCENARIO F: Interactive simulation lifecycle
                    # ==========================================================
                    try:
                        registry = http_json("GET", f"{base_url}/engine/core/registry.json")
                        sim_entries = [c for c in registry.get("components", []) if c.get("id") == F_SIM_ID]
                        check(
                            "F",
                            "simulation_catalog_entry_exists",
                            len(sim_entries) == 1,
                            f"found={len(sim_entries)}",
                        )

                        f_sid, f_pid = create_session(base_url, "Scenario F - Simulation")
                        page.goto(f"{base_url}/?session_id={f_sid}&page_id={f_pid}", wait_until="networkidle")
                        page.wait_for_timeout(400)

                        # Insert simulation element
                        sim_el = http_json(
                            "POST",
                            f"{base_url}/api/elements?session_id={f_sid}",
                            {
                                "pageId": f_pid,
                                "type": "simulation",
                                "author": "student",
                                "x": 100,
                                "y": 80,
                                "width": 720,
                                "height": 460,
                                "content": F_SIM_URL,
                                "meta": {
                                    "simKey": F_SIM_ID,
                                    "title": F_SIM_TITLE,
                                    "state": {"v0": 20, "angleDeg": 45},
                                },
                            },
                        )
                        sim_el_id = sim_el["id"]

                        iframe_loc = page.locator(f"iframe[data-sim-id='{sim_el_id}']")
                        iframe_loc.wait_for(state="visible", timeout=15000)
                        iframe_src = iframe_loc.get_attribute("src") or ""
                        check(
                            "F",
                            "simulation_iframe_mounted",
                            F_SIM_URL in iframe_src,
                            f"src={iframe_src!r}",
                        )

                        # Update simulation params
                        http_json(
                            "PATCH",
                            f"{base_url}/api/elements/{sim_el_id}?author=student",
                            {
                                "meta": {
                                    "simKey": F_SIM_ID,
                                    "title": F_SIM_TITLE,
                                    "state": {"v0": 25, "angleDeg": 60},
                                }
                            },
                        )
                        f_els_upd = http_json("GET", f"{base_url}/api/elements?session_id={f_sid}&page_id={f_pid}")["elements"]
                        upd_angle = next((e["meta"]["state"]["angleDeg"] for e in f_els_upd if e["id"] == sim_el_id), None)
                        check("F", "simulation_params_updated", upd_angle == 60, f"angleDeg={upd_angle}")

                        # Undo -> expect angleDeg == 45
                        undo_res = http_json("POST", f"{base_url}/api/undo?session_id={f_sid}&page_id={f_pid}")
                        f_els_undo = http_json("GET", f"{base_url}/api/elements?session_id={f_sid}&page_id={f_pid}")["elements"]
                        undo_angle = next((e["meta"]["state"]["angleDeg"] for e in f_els_undo if e["id"] == sim_el_id), None)
                        check(
                            "F",
                            "simulation_undo_restores_params",
                            bool(undo_res.get("ok")) and undo_angle == 45,
                            f"undo_ok={undo_res.get('ok')}, angleDeg={undo_angle}",
                        )

                        # Redo -> expect angleDeg == 60
                        redo_res = http_json("POST", f"{base_url}/api/redo?session_id={f_sid}&page_id={f_pid}")
                        f_els_redo = http_json("GET", f"{base_url}/api/elements?session_id={f_sid}&page_id={f_pid}")["elements"]
                        redo_angle = next((e["meta"]["state"]["angleDeg"] for e in f_els_redo if e["id"] == sim_el_id), None)
                        check(
                            "F",
                            "simulation_redo_restores_params",
                            bool(redo_res.get("ok")) and redo_angle == 60,
                            f"redo_ok={redo_res.get('ok')}, angleDeg={redo_angle}",
                        )

                        # Reload browser and confirm persisted params + remounted iframe
                        page.reload(wait_until="networkidle")
                        iframe_loc = page.locator(f"iframe[data-sim-id='{sim_el_id}']")
                        iframe_loc.wait_for(state="visible", timeout=15000)
                        f_els_reload = http_json("GET", f"{base_url}/api/elements?session_id={f_sid}&page_id={f_pid}")["elements"]
                        reload_angle = next((e["meta"]["state"]["angleDeg"] for e in f_els_reload if e["id"] == sim_el_id), None)
                        check(
                            "F",
                            "simulation_persisted_after_reload",
                            reload_angle == 60,
                            f"angleDeg={reload_angle}",
                        )
                        page.wait_for_timeout(500)
                        page.screenshot(path=str(shot_f), full_page=False)

                        # Remove simulation and verify DOM cleanup
                        http_json("DELETE", f"{base_url}/api/elements/{sim_el_id}?author=student")
                        iframe_loc.wait_for(state="detached", timeout=10000)
                        f_els_del = http_json("GET", f"{base_url}/api/elements?session_id={f_sid}&page_id={f_pid}")["elements"]
                        check(
                            "F",
                            "simulation_dom_cleanup_on_delete",
                            iframe_loc.count() == 0 and not any(e["id"] == sim_el_id for e in f_els_del),
                            f"dom_count={iframe_loc.count()}, api_exists={any(e['id'] == sim_el_id for e in f_els_del)}",
                        )
                    except Exception as exc:
                        logger.exception("Simulation journey failed")
                        check("F", "scenario_f_exception", False, f"{type(exc).__name__}: {exc}")

                    # ==========================================================
                    # SCENARIO G: Cancellation, prompt cancel, session switching
                    # ==========================================================
                    try:
                        g1_sid, g1_pid = create_session(base_url, "Scenario G1 - Cancel")
                        g2_sid, g2_pid = create_session(base_url, "Scenario G2 - Isolated")
                        formula = http_json("POST", f"{base_url}/api/elements?session_id={g1_sid}", {
                            "pageId": g1_pid, "type": "formula", "content": "2x=4", "mathSource": "2x=4", "x": 210, "y": 170,
                        })
                        page.goto(f"{base_url}/?session_id={g1_sid}&page_id={g1_pid}", wait_until="networkidle")
                        page.wait_for_timeout(400)

                        # 1) Start streaming response that pauses mid-stream, then cancel
                        send_chat(page, "G_STREAM_PAUSE")
                        started = mock_state.g_stream_started.wait(timeout=10.0)
                        check("G", "stream_paused_mid_generation", started, f"started={started}")
                        page.wait_for_function(
                            "(needle) => document.body.innerText.includes(needle)",
                            arg=G_PARTIAL_TEXT,
                            timeout=10000,
                        )
                        page.locator(f'[data-el-id="{formula["id"]}"]').click()
                        page.get_by_role("button", name="Hỏi AI về khối này").click()
                        inline = page.get_by_role("region", name="Hỏi AI tại vùng chọn")
                        inline_question = "Vì sao phương trình này có nghiệm?"
                        inline.get_by_role("textbox", name="Câu hỏi về vùng chọn").fill(inline_question)
                        inline.get_by_role("button", name="Gửi câu hỏi về vùng chọn").click()
                        status_url = f"{base_url}/api/classroom/status?session_id={g1_sid}"
                        page.wait_for_function("async (url) => (await (await fetch(url)).json()).agent.queueLength === 1", arg=status_url)
                        active_id = http_json("GET", status_url)["agent"]["activeRequestId"]
                        inline.get_by_role("button", name="Dừng", exact=True).click()
                        inline.get_by_text("Đã dừng phản hồi", exact=True).wait_for()
                        agent = http_json("GET", status_url)["agent"]
                        check(
                            "G", "cancel_inline_queued_preserves_active",
                            bool(active_id) and agent["activeRequestId"] == active_id and agent["queueLength"] == 0,
                            f"active={bool(active_id)}, queue={agent['queueLength']}",
                        )
                        inline.get_by_role("button", name="Đóng câu hỏi trên bảng").click()

                        # Cancel via Stop button if visible, else fallback API
                        stop_btn = page.locator("button[aria-label*='Dừng'], button:has-text('Dừng')")
                        if stop_btn.count() > 0 and stop_btn.first.is_visible():
                            stop_btn.first.click()
                        else:
                            http_json("POST", f"{base_url}/api/classroom/cancel", {"sessionId": g1_sid})

                        page.wait_for_timeout(500)
                        mock_state.g_stream_release.set()
                        page.wait_for_timeout(600)

                        g1_msgs_after_cancel = http_json(
                            "GET", f"{base_url}/api/classroom/messages?session_id={g1_sid}"
                        )["messages"]
                        leaked_in_g1 = any(G_LEAK_TEXT in json.dumps(m, ensure_ascii=False) for m in g1_msgs_after_cancel)
                        check(
                            "G",
                            "cancel_stopped_streaming_leak",
                            not leaked_in_g1,
                            f"leaked_in_g1={leaked_in_g1}",
                        )

                        # 2) Cancel during pending ask_student prompt
                        send_chat(page, "G_ASK_CANCEL")
                        banner = page.get_by_role("region", name="Câu hỏi từ giáo viên AI")
                        banner.wait_for(state="visible", timeout=15000)
                        check(
                            "G",
                            "ask_student_banner_visible",
                            G_ASK_QUESTION in banner.inner_text(),
                            f"banner={banner.inner_text()!r}",
                        )
                        banner.get_by_role("button", name="Hủy", exact=True).click()
                        banner.wait_for(state="hidden", timeout=10000)
                        prompts_after_cancel = http_json(
                            "GET", f"{base_url}/api/classroom/prompts?session_id={g1_sid}"
                        )
                        check(
                            "G",
                            "ask_student_cancelled_cleanly",
                            prompts_after_cancel.get("activePrompt") is None,
                            f"activePrompt={prompts_after_cancel.get('activePrompt')}",
                        )

                        # 3) Switch session to G2 & verify zero cross-session leakage
                        page.goto(f"{base_url}/?session_id={g2_sid}&page_id={g2_pid}", wait_until="networkidle")
                        page.wait_for_timeout(400)
                        send_chat(page, "G_SESSION_2_HELLO")
                        page.wait_for_function(
                            "(needle) => document.body.innerText.includes(needle)",
                            arg=G_S2_REPLY,
                            timeout=15000,
                        )
                        page.wait_for_timeout(300)

                        g2_body = page.locator("body").inner_text()
                        check(
                            "G",
                            "session_g2_has_own_reply_and_no_g1_leak",
                            G_S2_REPLY in g2_body
                            and G_S2_BOARD_TEXT in g2_body
                            and G_PARTIAL_TEXT not in g2_body
                            and G_LEAK_TEXT not in g2_body
                            and G_ASK_QUESTION not in g2_body,
                            "Verified G2 isolated from G1 outputs",
                        )

                        g1_els = http_json("GET", f"{base_url}/api/elements?session_id={g1_sid}&page_id={g1_pid}")["elements"]
                        g2_els = http_json("GET", f"{base_url}/api/elements?session_id={g2_sid}&page_id={g2_pid}")["elements"]
                        g1_msgs = http_json("GET", f"{base_url}/api/classroom/messages?session_id={g1_sid}")["messages"]
                        g2_note_count = sum(1 for e in g2_els if e.get("content") == G_S2_BOARD_TEXT)
                        check(
                            "G",
                            "no_cross_session_board_leak_or_dup",
                            g2_note_count == 1
                            and not any(e.get("content") == G_S2_BOARD_TEXT for e in g1_els)
                            and not any(G_S2_REPLY in json.dumps(m, ensure_ascii=False) for m in g1_msgs),
                            f"g2_note_count={g2_note_count}, g1_els={len(g1_els)}",
                        )
                        page.screenshot(path=str(shot_g), full_page=False)
                    except Exception as exc:
                        logger.exception("Cancellation journey failed")
                        check("G", "scenario_g_exception", False, f"{type(exc).__name__}: {exc}")

                    browser.close()
            finally:
                if wb_server is not None:
                    wb_server.should_exit = True
                if wb_thread is not None:
                    wb_thread.join(timeout=5)
                wb_server = None
                wb_thread = None
    finally:
        mock_state.g_stream_release.set()
        if wb_server is not None:
            wb_server.should_exit = True
        if wb_thread is not None:
            wb_thread.join(timeout=5)
        mock_server.shutdown()
        mock_server.server_close()

    passed_count = sum(1 for a in assertions if a["passed"])
    failed_count = len(assertions) - passed_count
    all_ok = (
        failed_count == 0
        and len(page_errors) == 0
        and len(http_5xx) == 0
    )

    return {
        "ok": all_ok,
        "summary": {
            "total": len(assertions),
            "passed": passed_count,
            "failed": failed_count,
            "scenario_status": {
                s: ("FAIL" if scenario_failed(s) else "PASS") for s in ("C", "E", "F", "G")
            },
        },
        "assertions": assertions,
        "mock_llm_calls": len(mock_state.calls),
        "screenshots": [str(shot_c), str(shot_e), str(shot_f), str(shot_g)],
        "page_errors": page_errors,
        "console_errors": console_errors,
        "http_5xx": http_5xx,
    }


def main() -> int:
    try:
        report = run_scenarios()
    except Exception as exc:
        logger.exception("Browser scenario harness failed")
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
