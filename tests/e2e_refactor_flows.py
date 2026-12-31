"""Run against an isolated local server with `uv run python tests/e2e_refactor_flows.py`."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from e2e_browser_scenarios import (
    create_session,
    find_free_port,
    http_json,
    start_whiteboard_server,
    wait_for_server,
)
from playwright.sync_api import expect, sync_playwright


def main() -> None:
    app_port = find_free_port()
    base = f"http://127.0.0.1:{app_port}"
    with TemporaryDirectory(prefix="whiteboard-regression-") as directory:
        server, thread = start_whiteboard_server(Path(directory), app_port, find_free_port())
        try:
            wait_for_server(base)
            session, first = create_session(base, "Kiểm thử đồng bộ")
            second = http_json("POST", f"{base}/api/sessions/{session}/pages", {
                "title": "Trang thứ hai", "activate": False,
            })["id"]
            state_url = f"{base}/api/state?session_id={session}&page_id={first}"
            endpoint = f"{base}/api/elements?session_id={session}"
            for index, x in enumerate((220, 500), start=1):
                http_json("POST", endpoint, {
                    "id": f"text_{index}", "pageId": first, "type": "text", "author": "student",
                    "x": x, "y": 220, "width": 140, "height": 50, "content": f"Nội dung {index}",
                })

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"{base}/?session_id={session}&page_id={first}", wait_until="networkidle")
                expect(page.locator(f'[data-board-ready="{first}"]')).to_be_visible()
                expect(page.locator('[data-online="true"]')).to_be_visible()
                requests = []
                page.on("request", lambda request: requests.append((request.method, urlsplit(request.url).path)))

                def change_page(name: str, destination: str) -> None:
                    page.get_by_role("button", name="Chuyển trang trong bài học").click()
                    page.locator(".studio-page-list").get_by_role("button", name=name).click()
                    expect(page.locator(f'[data-board-ready="{destination}"]')).to_be_visible()

                change_page("Trang thứ hai", second)
                navigation_requests = [request for request in requests if request[1].startswith("/api/")]
                assert navigation_requests == [("GET", "/api/state"), ("PATCH", f"/api/sessions/{session}")], navigation_requests

                def add_during_snapshot(route):
                    received = route.fetch()
                    http_json("POST", endpoint, {"id": "between_snapshot_and_commit", "type": "text",
                                                "pageId": first, "x": 100, "y": 450, "content": "Đến qua WebSocket"})
                    route.fulfill(response=received)

                page.route(lambda url: urlsplit(url).path == "/api/state" and
                           parse_qs(urlsplit(url).query).get("page_id") == [first], add_during_snapshot, times=1)
                change_page("Trang 1", first)
                expect(page.get_by_text("Đến qua WebSocket", exact=True)).to_be_visible()

                first_text = page.locator('[data-el-id="text_1"]')
                second_text = page.locator('[data-el-id="text_2"]')
                a, b = first_text.bounding_box(), second_text.bounding_box()
                assert a is not None and b is not None
                page.keyboard.press("v")
                page.mouse.move(a["x"] - 16, a["y"] - 16)
                page.mouse.down()
                page.mouse.move(b["x"] + b["width"] + 16, b["y"] + b["height"] + 16, steps=12)
                page.mouse.up()
                page.mouse.move(a["x"] + 5, a["y"] + 5)
                with page.expect_response(lambda response: urlsplit(response.url).path == "/api/batch") as move:
                    page.mouse.down()
                    page.mouse.move(a["x"] + 65, a["y"] + 35, steps=12)
                    page.mouse.up()
                assert move.value.ok
                assert {item["id"] for item in move.value.json()["results"]} == {"text_1", "text_2"}

                def board_x():
                    return {element["id"]: element["x"] for element in http_json("GET", state_url)["elements"]}

                moved = board_x()
                assert moved["text_1"] == 280 and moved["text_2"] == 560
                with page.expect_response(lambda response: urlsplit(response.url).path == "/api/undo"):
                    page.get_by_role("button", name="Hoàn tác", exact=True).click()
                assert board_x()["text_1"] == 220 and board_x()["text_2"] == 500
                with page.expect_response(lambda response: urlsplit(response.url).path == "/api/redo"):
                    page.get_by_role("button", name="Làm lại", exact=True).click()
                assert board_x() == moved

                page.get_by_role("button", name="Tùy chọn bảng").click()
                page.get_by_role("button", name="Xem lại bài giảng").click()
                slider = page.get_by_role("slider", name="Vị trí phát lại")
                expect(slider).to_be_visible()
                slider.focus()
                slider.press("Home")
                expect(second_text).to_have_count(0)
                slider.press("End")
                expect(second_text).to_be_visible()
                change_page("Trang thứ hai", second)
                expect(slider).to_have_count(0)
                assert not errors, errors
                browser.close()
                print(json.dumps({"ok": True, "requestsPerPageSwitch": len(navigation_requests),
                                  "checks": ["live snapshot", "atomic drag", "undo", "redo", "replay seek", "replay close"]}))
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
