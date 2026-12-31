"""Verify text authoring, removable selections and tutor drawing in Chromium."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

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


class DrawingProvider(MockLLMState):
    target_id = ""

    def custom_response(self, payload, user_text):
        if "Đổi màu và đổi kích thước khối Đầu ra" in user_text:
            if self.has_tool_result(payload, "resize"):
                result = next(json.loads(message["content"]) for message in payload["messages"]
                              if message.get("tool_call_id") == "resize")
                assert result["ok"] and result["changed"] and result["rendered"]
                return text_sse("Đã đổi màu và kích thước khối.")
            return tool_call_sse([{"id": "resize", "name": "update_element", "arguments": {
                "elementId": self.target_id, "x": 555, "y": 415, "width": 185, "height": 90, "strokeColor": "#15803d",
            }}])
        if "Mermaid" in user_text:
            if self.has_tool_result(payload, "mermaid"):
                return text_sse("Sơ đồ trao đổi đã dựng xong.")
            assert "add_mermaid_diagram" in {tool["function"]["name"] for tool in payload["tools"]}
            return tool_call_sse([{
                "id": "mermaid", "name": "add_mermaid_diagram", "arguments": {
                    "title": "Trao đổi giữa hai bên",
                    "source": "sequenceDiagram\nparticipant A as Người học\nparticipant B as Gia sư\nA->>B: Nhờ giải thích",
                },
            }])
        if "Vẽ giúp mình mũi tên" not in user_text:
            return None
        if self.has_tool_result(payload, "arrow"):
            return text_sse("Mũi tên và hai khối đã hiện trên bảng.")
        assert {"add_arrow", "add_shape"} <= {tool["function"]["name"] for tool in payload["tools"]}
        if self.has_tool_result(payload, "target"):
            ids = {
                message["tool_call_id"]: json.loads(message["content"])["elementId"]
                for message in payload["messages"]
                if message.get("role") == "tool" and message["tool_call_id"] in {"source", "target"}
            }
            self.target_id = ids["target"]
            return tool_call_sse([{"id": "arrow", "name": "add_arrow",
                                   "arguments": {"fromElementId": ids["source"], "toElementId": ids["target"]}}])
        return tool_call_sse([
            {"id": "source", "name": "add_shape", "arguments": {
                "shapeType": "rect", "x": 255, "y": 370, "width": 150, "height": 70, "content": "Đầu vào",
            }},
            {"id": "target", "name": "add_shape", "arguments": {
                "shapeType": "rect", "x": 500, "y": 370, "width": 150, "height": 70, "content": "Đầu ra",
            }},
        ])


def main() -> None:
    provider_port, app_port = find_free_port(), find_free_port()
    base = f"http://127.0.0.1:{app_port}"
    provider = start_mock_llm_server(provider_port, DrawingProvider())
    try:
        with TemporaryDirectory(prefix="whiteboard-text-tools-") as temp:
            server, thread = start_whiteboard_server(Path(temp), app_port, provider_port)
            try:
                wait_for_server(base)
                http_json("POST", f"{base}/api/classroom/llm-config", {"adaptiveTools": True})
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    page = browser.new_page(viewport={"width": 1366, "height": 768})
                    page.goto(base, wait_until="networkidle")
                    canvas = page.locator("[data-board-canvas]")
                    tool = page.get_by_role("button", name="Văn bản", exact=True)
                    tool.click()
                    box = canvas.bounding_box()
                    assert box
                    canvas.click(position={"x": box["width"] - 14, "y": box["height"] - 14})
                    editor = page.get_by_role("textbox", name="Nội dung trên bảng")
                    expect(editor).to_be_focused()
                    editor.fill("Ghi chú do mình viết")
                    editor.dispatch_event("keydown", {"key": "Enter", "isComposing": True})
                    expect(editor).to_be_visible()
                    page.get_by_role("form", name="Thêm văn bản").get_by_role("button", name="Thêm", exact=True).click()
                    expect(editor).not_to_be_visible()
                    assert "session_id=" in page.url
                    box = canvas.bounding_box()
                    assert box
                    canvas.click(position={"x": 260, "y": 165})
                    editor.fill("Văn bản ở giữa bảng")
                    editor.press("Enter")
                    note = canvas.get_by_text("Văn bản ở giữa bảng", exact=True)
                    expect(note).to_be_visible()
                    page.get_by_role("button", name="Chọn", exact=True).click()
                    note.click()
                    page.get_by_role("button", name="Xóa khối này").click()
                    expect(note).to_have_count(0)
                    page.get_by_role("button", name="Hoàn tác", exact=True).click()
                    expect(note).to_be_visible()

                    page.get_by_role("button", name="Mở Hỏi AI", exact=True).click()
                    chat = page.locator("textarea").filter(visible=True).last
                    chat.fill("Vẽ giúp mình mũi tên nối hai khối minh họa")
                    chat.press("Enter")
                    expect(canvas.get_by_text("Đầu vào", exact=True)).to_be_visible()
                    expect(canvas.get_by_text("Đầu ra", exact=True)).to_be_visible()
                    expect(canvas.locator('[data-el-type="arrow"]')).to_have_count(1)
                    expect(page.get_by_text("Mũi tên và hai khối đã hiện trên bảng.", exact=True)).to_be_visible()
                    ids = parse_qs(urlsplit(page.url).query)
                    sid, pid = ids["session_id"][0], ids["page_id"][0]
                    state = http_json("GET", f"{base}/api/state?session_id={sid}&page_id={pid}")
                    target = next(el for el in state["elements"] if el["content"] == "Đầu ra")
                    connector = canvas.locator('[data-el-type="arrow"] polyline')
                    old_points = connector.get_attribute("points")
                    chat.fill("Đổi màu và đổi kích thước khối Đầu ra")
                    chat.press("Enter")
                    shape = canvas.locator(f'[data-el-id="{target["id"]}"] rect')
                    expect(shape).to_have_attribute("width", "185")
                    expect(shape).to_have_attribute("stroke", "#15803d")
                    expect(page.get_by_text("Đã đổi màu và kích thước khối.", exact=True)).to_be_visible()
                    expect(connector).not_to_have_attribute("points", old_points)
                    http_json("POST", f"{base}/api/batch", {
                        "sessionId": sid, "pageId": pid, "actions": [{"op": "delete", "id": target["id"]}],
                    })
                    expect(canvas.get_by_text("Đầu ra", exact=True)).to_have_count(0)
                    expect(connector).to_have_count(0)
                    http_json("POST", f"{base}/api/undo?session_id={sid}&page_id={pid}&author=agent")
                    expect(canvas.get_by_text("Đầu ra", exact=True)).to_be_visible()
                    expect(connector).to_have_count(1)
                    chat.fill("Vẽ bằng Mermaid sơ đồ trao đổi")
                    chat.press("Enter")
                    expect(canvas.locator(".studio-mermaid-fit svg").get_by_text("Nhờ giải thích", exact=True)).to_be_visible()
                    shots = Path.cwd() / "outputs" / "wave5-text-tools"
                    shots.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=shots / "board-drawing.png")
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        provider.shutdown()
    print("Text from home and an existing board, IME, delete, undo, AI drawing, and Mermaid sequence verified.")


if __name__ == "__main__":
    main()
