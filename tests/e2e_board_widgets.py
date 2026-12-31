"""Check Mermaid authoring and the foundational widget catalog in Chromium."""

from pathlib import Path
from tempfile import TemporaryDirectory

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


class FigureProvider(MockLLMState):
    def custom_response(self, payload, user_text):
        if "bản đồ nhiệt" not in user_text.lower():
            return None
        if self.has_tool_result(payload, "python_figure"):
            return text_sse("Hình khoa học đã có trên bảng.")
        return tool_call_sse([{
            "id": "python_figure",
            "name": "add_python_figure",
            "arguments": {
                "kind": "heatmap", "title": "Phân bố nhiệt",
                "description": "Nhiệt độ tăng từ góc trái sang góc phải.",
                "values": [[10, 15, 22], [15, 20, 26], [17, 25, 30]], "valueLabel": "°C",
            },
        }])


def main() -> int:
    provider_port, app_port = find_free_port(), find_free_port()
    base = f"http://127.0.0.1:{app_port}"
    mock = FigureProvider()
    provider = start_mock_llm_server(provider_port, mock)
    try:
        with TemporaryDirectory(prefix="whiteboard-widgets-") as temp:
            server, thread = start_whiteboard_server(Path(temp), app_port, provider_port)
            try:
                wait_for_server(base)
                session_id, page_id = create_session(base, "Widget trên bảng")
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(f"{base}/?session_id={session_id}&page_id={page_id}", wait_until="networkidle")
                    page.get_by_role("button", name="Chèn sơ đồ Mermaid", exact=True).click()
                    dialog = page.get_by_role("dialog", name="Sơ đồ Mermaid")
                    expect(dialog.get_by_role("button", name="Chèn lên bảng")).to_be_disabled()
                    dialog.get_by_label("Mã Mermaid").fill("flowchart LR\nA[Đầu vào] --> B{Đủ dữ kiện?}\nB --> C[Tiến hành]")
                    dialog.get_by_label("Tên sơ đồ").fill("Quy trình thử")
                    dialog.get_by_role("button", name="Xem trước").click()
                    expect(dialog.locator("svg").get_by_text("Đầu vào", exact=True)).to_be_visible()
                    dialog.get_by_role("button", name="Chèn lên bảng").click()
                    svg = page.locator(".studio-node .studio-mermaid-surface svg")
                    expect(svg.get_by_text("Tiến hành", exact=True)).to_be_visible()
                    graph = http_json("GET", f"{base}/api/elements?session_id={session_id}&page_id={page_id}")["elements"]
                    assert any(element.get("meta", {}).get("title") == "Quy trình thử" for element in graph)

                    page.get_by_role("button", name="Mở thư viện mô phỏng").click()
                    expect(page.get_by_role("button", name="Chèn lên bảng: Trình diễn theo bước")).to_be_visible()
                    expect(page.get_by_role("button", name="Chèn lên bảng: Flashcard Từ vựng & Phát âm (Audio)")).to_have_count(0)
                    page.get_by_role("button", name="Kho cũ", exact=True).click()
                    expect(page.get_by_role("button", name="Chèn lên bảng: Flashcard Từ vựng & Phát âm (Audio)")).to_be_visible()
                    page.get_by_role("button", name="Nền tảng", exact=True).click()
                    page.get_by_role("button", name="Chèn lên bảng: Trình diễn theo bước").click()
                    sequence = page.locator(".studio-sequence")
                    expect(sequence.get_by_role("heading", name="Đọc đầu vào")).to_be_visible()
                    sequence.get_by_role("button", name="Bước tiếp").click()
                    expect(sequence.get_by_role("heading", name="Thực hiện")).to_be_visible()
                    assert not mock.calls
                    elements = http_json("GET", f"{base}/api/elements?session_id={session_id}&page_id={page_id}")["elements"]
                    chart = next(element for element in elements if element.get("meta", {}).get("mermaid"))
                    steps = next(element for element in elements if element.get("meta", {}).get("simKey") == "step-sequence")
                    assert steps["y"] >= chart["y"] + chart["height"]
                    screenshots = Path.cwd() / "outputs" / "wave5-webgpu"
                    screenshots.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=screenshots / "mermaid-and-sequence.png")
                    page.get_by_role("button", name="Hỏi AI", exact=True).click()
                    chat = page.locator("textarea").filter(visible=True).last
                    chat.fill("Vẽ bản đồ nhiệt bằng Python")
                    chat.press("Enter")
                    figure = page.get_by_alt_text("Nhiệt độ tăng từ góc trái sang góc phải.")
                    expect(figure).to_have_js_property("naturalWidth", 1152, timeout=20000)
                    expect(page.get_by_text("Hình khoa học đã có trên bảng.", exact=True)).to_be_visible()
                    page.reload(wait_until="networkidle")
                    expect(figure).to_have_js_property("naturalWidth", 1152)
                    page.get_by_title("Vừa nội dung").click()
                    figure.screenshot(path=screenshots / "python-figure.png")
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        provider.shutdown()
    print("Mermaid, legacy catalog, sequence navigation, collision-free placement, and Python PNG persistence verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
