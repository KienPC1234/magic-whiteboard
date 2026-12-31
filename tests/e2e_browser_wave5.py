"""Wave 5 browser journeys and comparable before/after UI captures.

Run with `uv run python tests/e2e_browser_wave5.py` after building web/dist.
To capture a Wave 4 bundle instead, pass `--baseline /path/to/dist`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from e2e_browser_scenarios import (
    WORKSPACE_ROOT,
    MockLLMState,
    create_session,
    find_free_port,
    generate_sample_pdf,
    http_json,
    send_chat,
    start_mock_llm_server,
    start_whiteboard_server,
    text_sse,
    tool_call_sse,
    wait_for_server,
)
from playwright.sync_api import Browser, Page, expect, sync_playwright

START_PROMPT = "Dạy mình về phương trình bậc hai."
QUICK_PROMPT = "Số nguyên tố là gì?"
WHY_PROMPT = "Tại sao chỗ này lại đổi dấu?"
DEEPER_PROMPT = "Giải thích kỹ hơn."
SIMPLER_PROMPT = "Mình vẫn chưa hiểu."
PRACTICE_PROMPT = "Cho mình một bài tập."
PLOT_PROMPT = "Vẽ đồ thị y = x²."
PLOT_TITLE = "Parabol y = x²"
PDF_PROMPT = "Giải thích công thức trong vùng tài liệu này giúp mình."
PDF_NOTE = "Hệ số a phải khác 0 để số mũ cao nhất của ẩn là 2."
QUICK_REPLY = "Số nguyên tố có đúng hai ước dương: 1 và chính nó. Ví dụ: 2, 3 và 5."
RESEARCH_PROMPT = "Tra cứu nguồn chính thức về tiêu chí IELTS Writing Task 1."
RESEARCH_REPLY = "Mình tìm thấy tài liệu tiêu chí IELTS."
WHY_REPLY = "Trừ 3 ở cả hai vế giữ nguyên đẳng thức. Vế phải lúc này là 5 − 3."
DEEPER_REPLY = "Ta có (x + 3) − 3 = 5 − 3. Hai số 3 ở vế trái triệt tiêu, nên còn x = 2."
SIMPLER_REPLY = "Hãy tưởng tượng hai đĩa cân. Bỏ ba quả cân ở mỗi đĩa thì cân vẫn thăng bằng."
START_REPLY = "Mình đã đặt dạng tổng quát của phương trình bậc hai trên bảng."
PRACTICE_REPLY = "Mình đã thêm một bài để bạn làm trên giấy."
PLOT_REPLY = "Bạn có thể xem các điểm (−1, 1), (0, 0) và (1, 1) trên đồ thị."
PDF_REPLY = "Mình đã thêm chú thích cạnh trang tài liệu."
PREVIOUS_STEP = "Bắt đầu từ đẳng thức"
LINKED_STEP = "Trừ cùng một số ở hai vế"
VISIBLE_WIDTHS = [(1440, 900), (1366, 768), (1280, 720), (1024, 768), (768, 1024), (390, 844)]


class Wave5Mock(MockLLMState):
    lesson_folder_id: str | None = None

    @staticmethod
    def current_prompt(user_text: str) -> str:
        marker = "[QUESTION]\n" if "[QUESTION]\n" in user_text else "[CÂU HỎI]\n"
        return user_text.rsplit(marker, 1)[-1].strip()

    def tool_result(self, payload: dict[str, Any], call_id: str) -> dict[str, Any]:
        return next((
            json.loads(msg["content"])
            for msg in payload.get("messages", [])
            if msg.get("role") == "tool" and msg.get("tool_call_id") == call_id
        ), {})

    def custom_response(self, payload: dict[str, Any], user_text: str) -> bytes | None:
        prompt = self.current_prompt(user_text)
        if prompt == QUICK_PROMPT:
            return text_sse(QUICK_REPLY)
        if prompt == RESEARCH_PROMPT:
            if result := self.tool_result(payload, "wb5_research"):
                assert result["results"][0]["url"] == "https://ielts.org/sample"
                return text_sse(RESEARCH_REPLY)
            return tool_call_sse([{
                "id": "wb5_research", "name": "search_web", "arguments": {"query": "IELTS Writing Task 1"},
            }])
        if prompt == WHY_PROMPT:
            return text_sse(WHY_REPLY)
        if prompt == DEEPER_PROMPT:
            return text_sse(DEEPER_REPLY)
        if prompt == SIMPLER_PROMPT:
            return text_sse(SIMPLER_REPLY)
        if prompt == PLOT_PROMPT:
            if self.has_tool_result(payload, "wb5_plot"):
                return text_sse(PLOT_REPLY)
            return tool_call_sse([{
                "id": "wb5_plot", "name": "add_plot", "arguments": {
                    "title": PLOT_TITLE, "x": [-2, -1, 0, 1, 2],
                    "series": [{"label": "y = x²", "values": [4, 1, 0, 1, 4]}],
                },
            }])
        if prompt == PDF_PROMPT:
            if self.has_tool_result(payload, "wb5_pdf_note"):
                return text_sse(PDF_REPLY)
            return tool_call_sse([{
                "id": "wb5_pdf_note", "name": "annotate_selection", "arguments": {"noteText": PDF_NOTE, "drawArrow": False},
            }])
        if prompt == PRACTICE_PROMPT:
            if self.has_tool_result(payload, "wb5_exercise"):
                return text_sse(PRACTICE_REPLY)
            return tool_call_sse([{
                "id": "wb5_exercise", "name": "create_exercise", "arguments": {
                    "topic": "Phương trình bậc hai", "promptMd": "Giải phương trình $x^2 - 5x + 6 = 0$.",
                    "expectedSolution": "{2, 3}", "hints": ["Tìm hai số có tổng 5 và tích 6."],
                },
            }])
        if prompt == START_PROMPT:
            lecture_id = self.tool_result(payload, "wb5_lecture").get("lectureId")
            step_id = self.tool_result(payload, "wb5_step").get("stepId")
            if not lecture_id:
                return tool_call_sse([{
                    "id": "wb5_lecture", "name": "create_lecture",
                    "arguments": {"title": "Phương trình bậc hai", "subject": "Đại số",
                                  **({"folderId": self.lesson_folder_id} if self.lesson_folder_id else {})},
                }])
            if not step_id:
                return tool_call_sse([{
                    "id": "wb5_step", "name": "add_lecture_step", "arguments": {
                        "lectureId": lecture_id, "title": "Khi nào phương trình có bậc hai?",
                        "narration": "Số mũ cao nhất của ẩn là 2 vì hệ số a khác 0.",
                        "formulas": ["ax^2 + bx + c = 0"],
                    },
                }])
            if not self.has_tool_result(payload, "wb5_formula"):
                return tool_call_sse([
                    {"id": "wb5_formula", "name": "add_formula", "arguments": {
                        "latex": "ax^2 + bx + c = 0", "lectureStepId": step_id, "x": 1000, "y": 800,
                    }},
                    {"id": "wb5_example", "name": "add_text", "arguments": {
                        "text": "Ví dụ: x² − 5x + 6 = 0", "lectureStepId": step_id, "x": 2800, "y": 2100,
                    }},
                ])
            return text_sse(START_REPLY)
        return None


def seed_linked_lesson(base_url: str, sid: str, pid: str) -> str:
    """The earlier step uses a similar formula. The selected ID belongs to the later step."""
    element = http_json(
        "POST", f"{base_url}/api/elements?session_id={sid}",
        {"pageId": pid, "type": "formula", "content": "x=5-3", "mathSource": "x=5-3", "x": 230, "y": 190},
    )
    lecture = http_json(
        "POST", f"{base_url}/api/lectures",
        {"sessionId": sid, "pageId": pid, "title": "Biến đổi đẳng thức"},
    )["lecture"]
    step_url = f"{base_url}/api/lectures/{lecture['id']}/steps"
    http_json("POST", step_url, {"title": PREVIOUS_STEP, "narration": "Ta có x + 3 = 5.", "formulas": ["x=5-3=2"]})
    http_json("POST", step_url, {
        "title": LINKED_STEP, "narration": "Trừ 3 ở cả hai vế, ta được x = 5 − 3.",
        "elementIds": [element["id"]], "formulas": ["x=5-3"],
    })
    http_json("POST", f"{base_url}/api/learning/exercises", {
        "sessionId": sid, "promptMd": "Giải phương trình $x^2 - 5x + 6 = 0$.",
        "expectedSolution": "{2, 3}", "hints": ["Tìm hai số có tổng 5 và tích 6."],
    })
    return str(element["id"])


def capture_layouts(browser: Browser, base_url: str, shots: Path) -> None:
    measurements = []
    for width, height in VISIBLE_WIDTHS:
        page = browser.new_page(viewport={"width": width, "height": height}, has_touch=width <= 768)
        try:
            page.goto(base_url, wait_until="networkidle")
            canvas = page.locator("[data-board-canvas]")
            expect(canvas).to_be_visible()
            page.screenshot(path=shots / f"launch-{width}x{height}.png")
            measurements.append({"width": width, "height": height, "board": canvas.bounding_box()})
        finally:
            page.close()
    (shots / "layout.json").write_text(json.dumps(measurements, indent=2), encoding="utf-8")


def open_create_modal(page: Page) -> None:
    direct = page.get_by_role("button", name=re.compile(r"^(Tạo bài học|Tạo bảng mới)$"))
    if not direct.is_visible():
        page.get_by_role("button", name="Tùy chọn bảng").click()
    direct.click()


def open_sidebar(page: Page, tab: str) -> None:
    toggle = page.locator("#classroom-sidebar-toggle")
    if toggle.get_attribute("aria-expanded") == "false":
        toggle.click()
    page.locator(".studio-panel-nav").get_by_role("button", name=tab).click()


def check_board_journeys(page: Page, base_url: str, shots: Path, baseline: bool, mock: Wave5Mock) -> dict[str, int]:
    timings: dict[str, int] = {}
    page.goto(base_url, wait_until="networkidle")
    if baseline:
        open_create_modal(page)
    else:
        expect(page.locator('[data-board-ready="empty"]')).to_be_visible()
        assert http_json("GET", f"{base_url}/api/health")["activeSessionId"] is None
        collection = http_json("POST", f"{base_url}/api/folders", {"name": "Sổ học của mình"})
        folder = http_json("POST", f"{base_url}/api/folders", {"name": "Đại số", "parentId": collection["id"]})
        mock.lesson_folder_id = folder["id"]
        page.get_by_role("button", name="Tạo bài học", exact=True).click()
    heading = "Tạo bài học mới" if baseline else "Tạo bảng mới"
    expect(page.get_by_role("heading", name=heading)).to_be_visible()
    page.screenshot(path=shots / "new-board.png")
    if baseline:
        page.keyboard.press("Escape")
    else:
        prompt = page.get_by_role("dialog").get_by_label("Hôm nay bạn muốn tìm hiểu điều gì?")
        expect(page.get_by_role("button", name="Tạo bảng trống", exact=True)).to_be_visible()
        prompt.fill(START_PROMPT)
        start = time.perf_counter()
        page.get_by_role("button", name="Bắt đầu học", exact=True).click()
        expect(page.get_by_text(START_REPLY, exact=True)).to_be_visible(timeout=20000)
        timings["new_lesson_ms"] = round((time.perf_counter() - start) * 1000)
        sid = parse_qs(urlsplit(page.url).query)["session_id"][0]
        active = http_json("GET", f"{base_url}/api/lectures/active?session_id={sid}")
        assert active["lecture"]["title"] == "Phương trình bậc hai"
        assert len(active["steps"]) == 1 and active["steps"][0]["elementIds"]
        assert active["steps"][0]["highlightIds"] == active["steps"][0]["elementIds"]
        board_state = http_json("GET", f"{base_url}/api/state?session_id={sid}")
        blocks = sorted(board_state["elements"], key=lambda element: element["x"])
        assert len(blocks) == 2 and blocks[0]["y"] == blocks[1]["y"]
        assert 0 < blocks[1]["x"] - blocks[0]["x"] - blocks[0]["width"] <= 32
        saved_board = board_state["session"]
        assert saved_board["folderId"] == mock.lesson_folder_id
        assert saved_board["subject"] == "Đại số"
        expect(page.locator("[data-board-canvas] .katex")).to_be_visible()
        assert http_json("GET", f"{base_url}/api/learning/exercises?session_id={sid}")["exercises"] == []
        outgoing = [mock.last_user_text(call) for call in mock.calls if START_PROMPT in mock.last_user_text(call)]
        assert outgoing and all("3-4 bước" not in prompt and "đúng 2 bài tập" not in prompt for prompt in outgoing)
        assert "Sổ học của mình / Đại số" in outgoing[0]
        assert any(
            "Start from a question, familiar situation, or concrete example" in message["content"]
            for message in mock.calls[0]["messages"] if message["role"] == "system"
        )
        page.screenshot(path=shots / "start-lesson.png")
        pid = board_state["activePageId"]
        student = http_json("POST", f"{base_url}/api/elements?session_id={sid}", {
            "pageId": pid, "type": "text", "author": "student", "content": "Ghi chú của mình",
            "x": 100, "y": 100, "width": 200, "height": 68,
        })
        expect(page.get_by_text("Ghi chú của mình", exact=True)).to_be_attached()
        with page.expect_response(lambda response: response.request.method == "POST" and response.url.endswith("/reflow")) as arrange:
            page.get_by_role("button", name="Sắp xếp lại bảng").click()
        assert arrange.value.ok and arrange.value.json()["changed"] == 2
        expect(page.get_by_text("Đã sắp xếp phần AI trên trang")).to_be_visible()
        current = http_json("GET", f"{base_url}/api/state?session_id={sid}")["elements"]
        protected = next(element for element in current if element["id"] == student["id"])
        assert (protected["x"], protected["y"], protected["revision"]) == (100, 100, student["revision"])
        aligned = [element for element in current if element["author"] == "agent"]
        assert aligned[0]["y"] == aligned[1]["y"] and aligned[0]["y"] >= 196
        with page.expect_response(lambda response: "/api/undo?" in response.url) as undo:
            page.get_by_text("Hoàn tác", exact=True).click()
        assert undo.value.ok
        restored = http_json("GET", f"{base_url}/api/state?session_id={sid}")["elements"]
        assert {el["id"]: (el["x"], el["y"]) for el in restored if el["author"] == "agent"} == {
            el["id"]: (el["x"], el["y"]) for el in blocks
        }
        page.goto(base_url, wait_until="networkidle")
        expect(page.locator('[data-board-ready="empty"]')).to_be_visible()
        expect(page.get_by_role("button", name="Tạo bài học", exact=True)).to_be_visible()
        assert "session_id=" not in page.url
        assert http_json("GET", f"{base_url}/api/health")["activeSessionId"] == sid
        page.screenshot(path=shots / "home-with-saved-lesson.png")
        page.goto(f"{base_url}/?session_id={sid}", wait_until="networkidle")

    if baseline:
        sid, pid = create_session(base_url, "Bảng trống để tìm hiểu")
        blank_url = f"{base_url}/?session_id={sid}&page_id={pid}"
        page.goto(blank_url, wait_until="networkidle")
    else:
        before_blank = len(mock.calls)
        open_create_modal(page)
        page.get_by_role("button", name="Tạo bảng trống", exact=True).click()
        expect(page.get_by_role("dialog", name="Tạo bảng mới")).to_have_count(0)
        toggle = page.locator("#classroom-sidebar-toggle")
        if toggle.get_attribute("aria-expanded") == "true":
            toggle.click()
        expect(page.locator("#board-first-prompt")).to_be_visible()
        assert len(mock.calls) == before_blank
        blank_url = page.url
        destination = parse_qs(urlsplit(blank_url).query)
        sid, pid = destination["session_id"][0], destination["page_id"][0]
    page.screenshot(path=shots / "blank-board.png")
    start = time.perf_counter()
    if baseline:
        send_chat(page, QUICK_PROMPT)
    else:
        board_prompt = page.locator("#board-first-prompt")
        board_prompt.fill(QUICK_PROMPT)
        board_prompt.press("Enter")
    expect(page.get_by_text(QUICK_REPLY, exact=True)).to_be_visible(timeout=12000)
    timings["quick_question_ms"] = round((time.perf_counter() - start) * 1000)
    page.screenshot(path=shots / "quick-question.png")
    assert http_json("GET", f"{base_url}/api/lectures?session_id={sid}")["lectures"] == []
    assert http_json("GET", f"{base_url}/api/learning/exercises?session_id={sid}")["exercises"] == []
    if not baseline:
        send_chat(page, RESEARCH_PROMPT)
        status = page.get_by_role("status").filter(has_text="search_web")
        expect(status).to_contain_text("Đang tìm nguồn trên web")
        page.screenshot(path=shots / "web-research-in-progress.png")
        expect(page.get_by_text(RESEARCH_REPLY, exact=True)).to_be_visible(timeout=12000)
        expect(status).to_have_count(0)

    eid = seed_linked_lesson(base_url, sid, pid)
    page.goto(blank_url, wait_until="networkidle")
    open_sidebar(page, "Bài giảng")
    expect(page.get_by_text(LINKED_STEP, exact=True)).to_be_visible()
    page.screenshot(path=shots / "lecture.png")
    open_sidebar(page, "Hỏi AI")
    selected = page.locator(f'[data-el-id="{eid}"]')
    original_position = selected.bounding_box()
    selected.click()
    page.screenshot(path=shots / "selection.png")
    if not baseline:
        expect(page.locator('.studio-lecture-step[data-current="true"]')).to_contain_text(LINKED_STEP)
        expect(page.get_by_role("region", name="Hỏi AI tại vùng chọn")).to_have_count(0)
        page.screenshot(path=shots / "linked-explanation.png")
        page.get_by_role("button", name="Quay lại", exact=True).click()
        expect(page.get_by_label("Câu hỏi của bạn")).to_be_visible()
        assert selected.bounding_box() == original_position
        assert original_position is not None
        middle_x = original_position["x"] + original_position["width"] / 2
        middle_y = original_position["y"] + original_position["height"] / 2
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url.endswith("/api/batch"),
        ) as move:
            page.mouse.move(middle_x, middle_y)
            page.mouse.down()
            page.mouse.move(middle_x + 65, middle_y + 24, steps=6)
            page.mouse.up()
        assert move.value.ok
        (edit,) = move.value.json()["results"]
        assert edit["id"] == eid and edit["element"]["x"] > 270
        expect(page.get_by_label("Câu hỏi của bạn")).to_be_visible()
        page.wait_for_function(
            "([id, x]) => document.querySelector(`[data-el-id=\"${id}\"]`)?.getBoundingClientRect().x > x",
            arg=[eid, original_position["x"] + 40],
        )

    start = time.perf_counter()
    context_panel = page.get_by_role("region", name="Hỏi AI tại vùng chọn")
    if not context_panel.is_visible():
        selected.click()
        if not baseline:
            page.get_by_role("button", name="Hỏi AI về khối này").click()
    context_panel.get_by_label("Câu hỏi về vùng chọn", exact=True).fill(WHY_PROMPT)
    context_panel.get_by_role("button", name="Gửi câu hỏi về vùng chọn").click()
    expect(context_panel.get_by_text(WHY_REPLY, exact=True)).to_be_visible(timeout=15000)
    timings["contextual_why_ms"] = round((time.perf_counter() - start) * 1000)
    payload = next(call for call in reversed(mock.calls) if WHY_PROMPT in mock.last_user_text(call))
    context = mock.last_user_text(payload)
    assert eid in context and "x=5-3" in context
    if not baseline:
        assert PREVIOUS_STEP in context or "x + 3 = 5" in context
    assert len(http_json("GET", f"{base_url}/api/lectures?session_id={sid}")["lectures"]) == 1
    page.screenshot(path=shots / "contextual-why.png")
    if not baseline:
        for prompt, reply in [(DEEPER_PROMPT, DEEPER_REPLY), (SIMPLER_PROMPT, SIMPLER_REPLY)]:
            context_panel.get_by_label("Hỏi tiếp về vùng này", exact=True).fill(prompt)
            context_panel.get_by_role("button", name="Gửi câu hỏi về vùng chọn").click()
            expect(context_panel.get_by_text(reply, exact=True)).to_be_visible(timeout=15000)
            payload = next(call for call in reversed(mock.calls) if prompt in mock.last_user_text(call))
            assert eid in mock.last_user_text(payload)
            assert any(message.get("content") == WHY_REPLY for message in payload["messages"])
        visible = http_json("GET", f"{base_url}/api/elements?session_id={sid}&page_id={pid}")["elements"]
        assert len(visible) == 1 and visible[0]["id"] == eid and visible[0]["content"] == "x=5-3"
        expect(page.get_by_text(SIMPLER_REPLY, exact=True)).to_have_count(1)
        with page.expect_response(lambda response: response.url.endswith("/explanations")) as saved:
            context_panel.get_by_role("button", name="Lưu vào bài giảng", exact=True).click()
        updated_step = saved.value.json()
        assert updated_step["title"] == LINKED_STEP
        assert any(block["content"] == SIMPLER_REPLY for block in updated_step["explanations"])
        expect(context_panel.get_by_role("button", name="Đã lưu vào bài giảng", exact=True)).to_be_disabled()
        page.screenshot(path=shots / "contextual-followup.png")
        context_panel.get_by_role("button", name="Đóng câu hỏi trên bảng").click()

    open_sidebar(page, "Luyện tập")
    expect(page.get_by_label("Đáp án", exact=True)).to_be_visible()
    page.screenshot(path=shots / "practice.png")
    if not baseline:
        exercises = http_json("GET", f"{base_url}/api/learning/exercises?session_id={sid}")["exercises"]
        exercise_id = exercises[0]["id"]
        answer = page.get_by_label("Đáp án", exact=True)
        method = page.get_by_label("Cách làm ngắn gọn", exact=True)
        expect(method).to_be_hidden()
        answer.fill("2; 3")
        start = time.perf_counter()
        with page.expect_response(lambda response: response.url.endswith(f"/{exercise_id}/submit")) as submission:
            answer.press("Enter")
        updated = submission.value.json()["exercise"]
        assert updated["verdict"] == "correct", updated
        expect(page.get_by_text(updated["feedback"], exact=True)).to_be_visible()
        timings["check_answer_ms"] = round((time.perf_counter() - start) * 1000)
        page.screenshot(path=shots / "practice-feedback.png")
        page.get_by_text("Thêm cách làm ngắn gọn", exact=True).click()
        method.fill("Phân tích thành nhân tử.")
        with page.expect_response(lambda response: response.url.endswith(f"/{exercise_id}/submit")) as submission:
            answer.press("Enter")
        assert submission.value.json()["exercise"]["studentMethod"] == "Phân tích thành nhân tử."
        page.reload(wait_until="networkidle")
        active_lecture = http_json("GET", f"{base_url}/api/lectures/active?session_id={sid}&page_id={pid}")
        linked = next(step for step in active_lecture["steps"] if step["title"] == LINKED_STEP)
        assert any(block["content"] == SIMPLER_REPLY for block in linked["explanations"])
        open_sidebar(page, "Luyện tập")
        expect(page.get_by_text(updated["feedback"], exact=True)).to_be_visible()
        page.get_by_text("Thêm cách làm ngắn gọn", exact=True).click()
        expect(method).to_have_value("Phân tích thành nhân tử.")
        send_chat(page, PRACTICE_PROMPT)
        expect(page.get_by_text(PRACTICE_REPLY, exact=True)).to_be_visible(timeout=15000)
        assert len(http_json("GET", f"{base_url}/api/learning/exercises?session_id={sid}")["exercises"]) == 2
    return timings


def record_mock_measurements(shots: Path, mock: Wave5Mock, timings: dict[str, int]) -> None:
    metrics = {}
    scenarios = [
        (QUICK_PROMPT, "quick_question"), (WHY_PROMPT, "contextual_why"), (START_PROMPT, "new_lesson"),
        (DEEPER_PROMPT, "lesson_followup"), (PRACTICE_PROMPT, "create_exercise"),
        (PLOT_PROMPT, "create_graph"), (PDF_PROMPT, "pdf_region"),
    ]
    for prompt, label in scenarios:
        calls = [call for call in mock.calls if prompt == mock.current_prompt(mock.last_user_text(call))]
        if calls:
            counts = {"quick_question": 1, "contextual_why": 1, "new_lesson": 4}
            if label in counts:
                assert len(calls) == counts[label], (label, len(calls))
            metrics[label] = {
                "provider_calls": len(calls),
                "first_request_bytes_utf8": len(json.dumps(calls[0], ensure_ascii=False).encode()),
                "first_messages_bytes_utf8": len(json.dumps(calls[0]["messages"], ensure_ascii=False).encode()),
            }
    if "check_answer_ms" in timings:
        metrics["check_answer"] = {"provider_calls": 0}
    (shots / "mock-performance.json").write_text(
        json.dumps({"provider": "local deterministic mock", "journey_timings": timings, "requests": metrics}, indent=2),
        encoding="utf-8",
    )


def check_graph_and_pdf(page: Page, base_url: str, shots: Path, tmp_dir: Path) -> dict[str, int]:
    sid, pid = create_session(base_url, "Khám phá đồ thị")
    frames: list[dict[str, Any]] = []

    def record_frame(frame: str | bytes) -> None:
        if frame:
            frames.append(json.loads(frame))

    page.on("websocket", lambda connection: connection.on("framesent", record_frame))
    page.goto(f"{base_url}/?session_id={sid}&page_id={pid}", wait_until="networkidle")
    start = time.perf_counter()
    send_chat(page, PLOT_PROMPT)
    expect(page.get_by_text(PLOT_REPLY, exact=True)).to_be_visible(timeout=15000)
    graph = page.locator(".studio-node").filter(has_text=PLOT_TITLE)
    expect(graph.locator(".recharts-surface").first).to_be_visible(timeout=15000)
    graph_ms = round((time.perf_counter() - start) * 1000)
    graph_id = graph.get_attribute("data-el-id")
    assert any(
        frame.get("type") == "element_ack" and frame.get("elementId") == graph_id
        and frame.get("status") == "rendered" and frame.get("eventId")
        and frame.get("sessionId") == sid and frame.get("pageId") == pid
        for frame in frames
    ), [frame for frame in frames if frame.get("type") == "element_ack"]
    page.screenshot(path=shots / "rendered-graph.png")

    sid, pid = create_session(base_url, "Tài liệu trên bảng")
    page.goto(f"{base_url}/?session_id={sid}&page_id={pid}", wait_until="networkidle")
    pdf = tmp_dir / "worksheet.pdf"
    generate_sample_pdf(pdf)
    with page.expect_response(lambda response: "/api/documents/import" in response.url) as imported:
        page.locator("input[type='file']").first.set_input_files(pdf)
    pdf_page_id = imported.value.json()["pages"][0]["id"]
    expect(page).to_have_url(re.compile(f"page_id={pdf_page_id}(&|$)"))
    document = page.locator("[data-board-canvas] img[src*='/files/uploads/']")
    expect(document).to_be_visible()
    bounds = document.bounding_box()
    assert bounds is not None
    page.keyboard.press("q")
    page.mouse.move(bounds["x"] + 135, bounds["y"] + 135)
    page.mouse.down()
    page.mouse.move(bounds["x"] + 405, bounds["y"] + 185, steps=8)
    page.mouse.up()
    context_panel = page.get_by_role("region", name="Hỏi AI tại vùng chọn")
    context_panel.get_by_label("Câu hỏi về vùng chọn", exact=True).fill(PDF_PROMPT)
    start = time.perf_counter()
    context_panel.get_by_role("button", name="Gửi câu hỏi về vùng chọn").click()
    expect(context_panel.get_by_text(PDF_REPLY, exact=True)).to_be_visible(timeout=15000)
    pdf_ms = round((time.perf_counter() - start) * 1000)
    page.reload(wait_until="networkidle")
    expect(document).to_be_visible()
    expect(page.get_by_text(PDF_NOTE, exact=True)).to_be_visible()
    elements = http_json("GET", f"{base_url}/api/elements?session_id={sid}&page_id={pdf_page_id}")["elements"]
    background = next(element for element in elements if element["type"] == "pdf_page")
    annotation = next(element for element in elements if element["content"] == PDF_NOTE)
    assert (
        annotation["x"] >= background["x"] + background["width"]
        or annotation["x"] + annotation["width"] <= background["x"]
        or annotation["y"] >= background["y"] + background["height"]
        or annotation["y"] + annotation["height"] <= background["y"]
    ), {"annotation": annotation, "background": background}
    page.screenshot(path=shots / "document.png")
    return {"create_graph_ms": graph_ms, "pdf_region_ms": pdf_ms}


def start_mock_search() -> ThreadingHTTPServer:
    class SearchHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            query = parse_qs(urlsplit(self.path).query)
            assert query.get("format") == ["json"]
            time.sleep(1)
            data = json.dumps({"results": [{"url": "https://ielts.org/sample", "title": "Writing criteria"}]})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data.encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), SearchHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    builds = parser.add_mutually_exclusive_group()
    builds.add_argument("--baseline", type=Path, help="Capture an unmodified Wave 4 frontend.")
    builds.add_argument("--bundle", type=Path, help="Run Wave 5 journeys against an alternate Vite build.")
    parser.add_argument("--artifact-dir", type=Path, help="Output directory for screenshots and measurements.")
    parser.add_argument("--journey", choices=("all", "board", "media"), default="all")
    args = parser.parse_args()
    baseline = args.baseline is not None
    dist_dir = args.baseline or args.bundle
    shots = args.artifact_dir or WORKSPACE_ROOT / "outputs" / ("wave5-before" if baseline else "wave5-after")
    shots.mkdir(parents=True, exist_ok=True)
    mock_port, app_port = find_free_port(), find_free_port()
    base_url = f"http://127.0.0.1:{app_port}"
    state = Wave5Mock()
    mock = start_mock_llm_server(mock_port, state)
    search = start_mock_search()
    os.environ["SEARXNG_URL"] = f"http://127.0.0.1:{search.server_port}"
    try:
        with tempfile.TemporaryDirectory(prefix="wb_wave5_") as dirname:
            server, thread = start_whiteboard_server(
                Path(dirname), app_port, mock_port, dist_dir=dist_dir and dist_dir.resolve(),
            )
            try:
                wait_for_server(base_url)
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    if args.journey != "media":
                        capture_layouts(browser, base_url, shots)
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    errors: list[str] = []
                    timings: dict[str, int] = {}
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    if args.journey != "media":
                        timings.update(check_board_journeys(page, base_url, shots, baseline, state))
                    if not baseline and args.journey != "board":
                        timings.update(check_graph_and_pdf(page, base_url, shots, Path(dirname)))
                    record_mock_measurements(shots, state, timings)
                    assert not errors, errors
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        mock.shutdown()
        mock.server_close()
        search.shutdown()
        search.server_close()
    print(json.dumps({"ok": True, "mock_calls": len(state.calls), "screenshots": str(shots)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
