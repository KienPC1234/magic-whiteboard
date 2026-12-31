"""Create a lesson with an attached PDF against the built browser application."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf
from e2e_browser_scenarios import (
    MockLLMState,
    find_free_port,
    http_json,
    start_mock_llm_server,
    start_whiteboard_server,
    text_sse,
    tool_call_sse,
    wait_for_server,
)
from playwright.sync_api import expect, sync_playwright


class PdfTutor(MockLLMState):
    def custom_response(self, payload, user_text):
        if self.has_tool_result(payload, "lecture_step"):
            return text_sse("Đã lưu ví dụ tính tích phân trên bảng giảng.")
        if self.has_tool_result(payload, "lecture"):
            result = next(json.loads(message["content"]) for message in payload["messages"]
                          if message.get("tool_call_id") == "lecture")
            return tool_call_sse([{
                "id": "lecture_step", "name": "add_lecture_step", "arguments": {
                    "lectureId": result["lectureId"], "title": "Ví dụ tính tích phân",
                    "narration": "Tìm nguyên hàm, thay hai cận rồi kiểm tra dấu.",
                },
            }])
        assert "PDF page 1 (indexed excerpt)" in user_text
        return tool_call_sse([{
            "id": "lecture", "name": "create_lecture", "arguments": {"title": "Tích phân từ ví dụ"},
        }])


def main() -> None:
    mock_port, app_port = find_free_port(), find_free_port()
    base = f"http://127.0.0.1:{app_port}"
    provider = start_mock_llm_server(mock_port, PdfTutor())
    try:
        with TemporaryDirectory(prefix="whiteboard-pdf-lesson-") as temp:
            path = Path(temp)
            source = path / "a-long-textbook-file-name-for-testing-page-labels.pdf"
            with pymupdf.open() as pdf:
                for text in ("Integration reverses differentiation.", "Integration over an interval."):
                    pdf.new_page().insert_text((30, 60), text)
                pdf.save(source)
            server, thread = start_whiteboard_server(path, app_port, mock_port)
            try:
                wait_for_server(base)
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(base, wait_until="networkidle")
                    page.get_by_role("button", name="Tạo bảng mới", exact=True).click()
                    dialog = page.get_by_role("dialog", name="Tạo bảng mới")
                    dialog.get_by_label("Hôm nay bạn muốn tìm hiểu điều gì?").fill("Dạy mình về Integration")
                    dialog.locator("input[type=file]").set_input_files(source)
                    dialog.get_by_text("Tùy chọn bảng", exact=True).click()
                    dialog.get_by_label("Tên bảng").fill("Integration")
                    dialog.get_by_role("button", name="Bắt đầu học").click()
                    expect(page.get_by_text("Đã lưu ví dụ tính tích phân trên bảng giảng.", exact=True)).to_be_visible(timeout=25_000)
                    state = http_json("GET", f"{base}/api/state")
                    intro, first_pdf, second_pdf = state["pages"]
                    assert state["activePageId"] == intro["id"]
                    assert first_pdf["title"] == "PDF · Trang 1" and second_pdf["title"] == "PDF · Trang 2"
                    lecture = http_json("GET", f"{base}/api/lectures/active?session_id={state['session']['id']}")
                    assert lecture["lecture"]["pageId"] == intro["id"]
                    assert lecture["steps"][0]["title"] == "Ví dụ tính tích phân"
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        provider.shutdown()
        provider.server_close()
    print("PDF kept as reference pages, excerpts supplied, and the opening saved on the teaching board.")


if __name__ == "__main__":
    main()
