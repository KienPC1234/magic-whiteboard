"""Exercise human and tutor page management against the real app."""

from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from e2e_browser_scenarios import (
    MockLLMState,
    create_session,
    find_free_port,
    http_json,
    start_mock_llm_server,
    start_whiteboard_server,
    text_sse,
    tool_call_sse,
    wait_for_server,
)
from playwright.sync_api import expect, sync_playwright


class PageProvider(MockLLMState):
    page_id = ""

    def custom_response(self, payload, user_text):
        if "đổi tên trang" in user_text.lower():
            if self.has_tool_result(payload, "rename_page"):
                return text_sse("Đã đổi tên trang.")
            return tool_call_sse([{
                "id": "rename_page", "name": "update_page",
                "arguments": {"pageId": self.page_id, "title": "Ví dụ đã sửa", "background": "ruled"},
            }])
        if "xóa trang" in user_text.lower():
            if self.has_tool_result(payload, "delete_page"):
                return text_sse("Bạn có thể xác nhận xóa.")
            return tool_call_sse([{
                "id": "delete_page", "name": "request_page_deletion", "arguments": {"pageId": self.page_id},
            }])
        if "thêm trang" in user_text.lower():
            if self.has_tool_result(payload, "page_text"):
                return text_sse("Đã thêm nội dung vào trang mới.")
            if self.has_tool_result(payload, "new_page"):
                return tool_call_sse([{
                    "id": "page_text", "name": "add_text", "arguments": {"text": "Nội dung của trang mới"},
                }])
            return tool_call_sse([{
                "id": "new_page", "name": "create_page", "arguments": {"title": "Ví dụ tiếp theo", "background": "dotted"},
            }])
        return None


def main() -> None:
    provider_port, app_port = find_free_port(), find_free_port()
    base = f"http://127.0.0.1:{app_port}"
    mock = PageProvider()
    provider = start_mock_llm_server(provider_port, mock)
    try:
        with TemporaryDirectory(prefix="whiteboard-pages-") as temp:
            server, thread = start_whiteboard_server(Path(temp), app_port, provider_port)
            try:
                wait_for_server(base)
                session, first_page = create_session(base, "Kiểm thử quản lý trang")
                state_url = f"{base}/api/state?session_id={session}"
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(f"{base}/?session_id={session}&page_id={first_page}", wait_until="networkidle")
                    menu = page.get_by_role("button", name="Chuyển trang trong bài học")
                    menu.click()
                    expect(page.get_by_role("button", name="Xóa trang này")).to_be_disabled()
                    page.get_by_role("button", name="Thêm trang mới").click()
                    expect(menu).to_contain_text("2/2")
                    menu.click()
                    page.get_by_role("button", name="Đổi tên trang này").click()
                    page.get_by_role("textbox", name="Tên trang").fill("Nháp")
                    page.get_by_role("button", name="Lưu tên").click()
                    expect(menu).to_contain_text("Nháp")
                    menu.click()
                    page.get_by_role("button", name="Xóa trang này").click()
                    page.get_by_role("button", name="Hủy", exact=True).click()
                    expect(menu).to_contain_text("2/2")
                    menu.click()
                    page.get_by_role("button", name="Xóa trang này").click()
                    page.get_by_role("button", name="Xóa trang", exact=True).click()
                    expect(menu).to_contain_text("1/1")
                    assert f"page_id={first_page}" in page.url

                    page.get_by_role("button", name="Mở Hỏi AI", exact=True).click()
                    chat = page.locator("textarea").filter(visible=True).last
                    chat.fill("Thêm trang rồi viết ví dụ vào trang mới")
                    chat.press("Enter")
                    expect(menu).to_contain_text("Ví dụ tiếp theo")
                    expect(page.get_by_text("Nội dung của trang mới", exact=True)).to_be_visible()
                    expect(page.get_by_text("Đã thêm nội dung vào trang mới.", exact=True)).to_be_visible()
                    state = http_json("GET", state_url)
                    mock.page_id = state["activePageId"]
                    assert mock.page_id != first_page and state["pages"][1]["background"] == "dotted"
                    assert state["elements"][0]["pageId"] == mock.page_id

                    chat.fill("Đổi tên trang thành Ví dụ đã sửa và dùng nền dòng kẻ")
                    chat.press("Enter")
                    expect(menu).to_contain_text("Ví dụ đã sửa")
                    expect(page.get_by_text("Đã đổi tên trang.", exact=True)).to_be_visible()
                    assert http_json("GET", state_url)["pages"][1]["background"] == "ruled"
                    chat.fill("Xóa trang Ví dụ đã sửa")
                    chat.press("Enter")
                    dialog = page.get_by_role("dialog", name="Xóa trang?")
                    expect(dialog.get_by_text("Ví dụ đã sửa", exact=True)).to_be_visible()
                    assert len(http_json("GET", state_url)["pages"]) == 2
                    expect(page.get_by_text("Bạn có thể xác nhận xóa.", exact=True)).to_be_visible()
                    screenshots = Path.cwd() / "outputs" / "wave5-page-check"
                    screenshots.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=screenshots / "page-delete-confirmation.png")
                    dialog.get_by_role("button", name="Xóa trang", exact=True).click()
                    expect(menu).to_contain_text("1/1")
                    page.reload(wait_until="networkidle")
                    expect(menu).to_contain_text("1/1")
                    assert http_json("GET", state_url)["activePageId"] == first_page
                    try:
                        http_json("DELETE", f"{base}/api/sessions/{session}/pages/{first_page}")
                    except HTTPError as error:
                        assert error.code == 409
                    else:
                        raise AssertionError("Deleting the sole page should return 409.")
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        provider.shutdown()
    print("Page creation, renaming, cancelled and confirmed deletion, tutor tools and refresh verified.")


if __name__ == "__main__":
    main()
