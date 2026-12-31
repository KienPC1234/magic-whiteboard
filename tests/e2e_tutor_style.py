"""Verify the tutor language setting and title feedback through Chromium."""

import json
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


class StyleProvider(MockLLMState):
    def custom_response(self, payload, user_text):
        if "Dạy mình về phân tích đa thức" not in user_text:
            return None
        messages = payload["messages"]
        assert "Output language for new replies, titles, explanations and exercises: English." in messages[0]["content"]
        assert "Cut promotional promises" in messages[0]["content"]
        results = {message["tool_call_id"]: message["content"] for message in messages if message.get("role") == "tool"}
        if "clear_title" in results:
            usage = {"choices": [], "usage": {"prompt_tokens": 400, "prompt_cache_hit_tokens": 150, "prompt_cache_miss_tokens": 250}}
            return text_sse("Group terms that have a common factor.").replace(
                b"data: [DONE]", f"data: {json.dumps(usage)}\n\ndata: [DONE]".encode(),
            )
        if "lecture" in results:
            rejected = results.get("promotional_title")
            if rejected:
                assert "Rewrite title" in rejected
            name, call_id = "add_lecture_step", ("clear_title" if rejected else "promotional_title")
            arguments = {
                "lectureId": json.loads(results["lecture"])["lectureId"],
                "title": "Grouping terms with a common factor" if rejected else "Xếp theo nhóm cho nhớ ngay",
                "narration": "Group terms that have a common factor.",
            }
        elif "skill_reference" in results:
            reference = json.loads(results["skill_reference"])
            assert reference["ok"] and reference["content"]
            name, call_id = "create_lecture", "lecture"
            arguments = {"title": "Factoring polynomials"}
        else:
            name, call_id = "read_skill", "skill_reference"
            arguments = {"name": "stop-slop", "path": "references/phrases.md"}
        return tool_call_sse([{"id": call_id, "name": name, "arguments": arguments}])


def main() -> None:
    provider_port, app_port = find_free_port(), find_free_port()
    base = f"http://127.0.0.1:{app_port}"
    provider = start_mock_llm_server(provider_port, StyleProvider())
    try:
        with TemporaryDirectory(prefix="whiteboard-tutor-style-") as temp:
            server, thread = start_whiteboard_server(Path(temp), app_port, provider_port)
            try:
                wait_for_server(base)
                session, board_page = create_session(base, "Bảng thử ngôn ngữ")
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(f"{base}/?session_id={session}&page_id={board_page}", wait_until="networkidle")
                    page.get_by_role("button", name="Tùy chọn bảng").click()
                    page.get_by_role("button", name="Cài đặt AI", exact=True).click()
                    settings = page.get_by_role("dialog", name="Cài đặt AI")
                    settings.get_by_role("combobox", name="Ngôn ngữ trả lời").click()
                    page.get_by_role("option", name="English", exact=True).click()
                    settings.get_by_role("button", name="Lưu cấu hình").click()
                    expect(settings).not_to_be_visible()
                    assert http_json("GET", f"{base}/api/classroom/llm-config")["config"]["responseLanguage"] == "en"

                    page.get_by_role("button", name="Mở Hỏi AI", exact=True).click()
                    chat = page.locator("textarea").filter(visible=True).last
                    chat.fill("Dạy mình về phân tích đa thức")
                    chat.press("Enter")
                    expect(page.get_by_text("Group terms that have a common factor.", exact=True)).to_be_visible(timeout=12000)
                    status_url = f"{base}/api/classroom/status?session_id={session}"
                    page.wait_for_function(
                        "async (url) => (await (await fetch(url)).json()).agent.lastRunMetrics?.cachedInputTokens === 150",
                        arg=status_url,
                    )
                    page.locator(".studio-panel-nav").get_by_role("button", name="Bài giảng").click()
                    expect(page.get_by_role("heading", name="Grouping terms with a common factor")).to_be_visible()
                    expect(page.get_by_text("Xếp theo nhóm cho nhớ ngay", exact=True)).to_have_count(0)
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        provider.shutdown()
    print("Language settings, Markdown tool read, title retry and provider cache metrics verified.")


if __name__ == "__main__":
    main()
