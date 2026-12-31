"""Live browser check for renderer acknowledgements and derivative simulation state."""

from pathlib import Path
from tempfile import TemporaryDirectory

from e2e_browser_scenarios import (
    create_session,
    find_free_port,
    http_json,
    start_whiteboard_server,
    wait_for_server,
)
from playwright.sync_api import sync_playwright


def main() -> None:
    port = find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    with TemporaryDirectory(prefix="magicboard-render-") as tmp:
        server, thread = start_whiteboard_server(Path(tmp), port, find_free_port())
        try:
            wait_for_server(base_url)
            session, page_id = create_session(base_url, "Đồ thị và tiếp tuyến")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.add_init_script("""
                    window.renderAcks = [];
                    window.boardSocketReady = false;
                    const send = WebSocket.prototype.send;
                    WebSocket.prototype.send = function(data) {
                        const event = JSON.parse(data);
                        if (event.type === 'element_ack' && event.status === 'rendered') {
                            const element = document.querySelector(`[data-el-id="${event.elementId}"]`);
                            event.chartMounted = !!element?.querySelector('svg.recharts-surface');
                            const frame = element?.querySelector('iframe[data-sim-id]');
                            event.canvasWidth = frame?.contentDocument?.querySelector('#graphCanvas')?.width || 0;
                            event.h = frame?.contentDocument?.querySelector('#hSlider')?.value;
                            window.renderAcks.push(event);
                        }
                        send.call(this, data);
                    };
                    window.WebSocket = class extends WebSocket {
                        constructor(...args) {
                            super(...args);
                            this.addEventListener('message', ({ data }) => {
                                if (JSON.parse(data).type === 'connected') window.boardSocketReady = true;
                            });
                        }
                    };
                """)
                page.goto(f"{base_url}/?session_id={session}&page_id={page_id}", wait_until="domcontentloaded")
                page.locator(f'[data-board-ready="{page_id}"]').wait_for(timeout=10_000)
                page.wait_for_function("window.boardSocketReady")
                endpoint = f"{base_url}/api/elements?session_id={session}"
                graph = http_json("POST", endpoint, {
                    "pageId": page_id, "type": "graph", "x": 80, "y": 80, "width": 520, "height": 330,
                    "meta": {"title": "Đồ thị y = x²", "plot": {
                        "kind": "line", "title": "Đồ thị y = x²", "xKey": "x",
                        "series": [{"key": "y", "label": "y = x²", "color": "#2563eb"}],
                        "data": [{"x": x, "y": x * x} for x in range(-2, 3)],
                    }},
                })
                simulation = http_json("POST", endpoint, {
                    "pageId": page_id, "type": "simulation", "x": 640, "y": 80, "width": 680, "height": 640,
                    "content": "/simulations/derivative-tangent.html",
                    "meta": {"title": "Tiếp tuyến và cát tuyến", "simKey": "derivative-tangent", "simParams": {"h": 0.4}},
                })
                graph_ack = page.wait_for_function(
                    "(id) => window.renderAcks.find(ack => ack.elementId === id)", arg=graph["id"]
                ).json_value()
                sim_ack = page.wait_for_function(
                    "(id) => window.renderAcks.find(ack => ack.elementId === id)", arg=simulation["id"]
                ).json_value()
                assert graph_ack["chartMounted"]
                assert sim_ack["canvasWidth"] > 0
                assert float(sim_ack["h"]) == 0.4
                assert all(
                    ack["sessionId"] == session and ack["pageId"] == page_id and ack["eventId"] and ack["clientId"]
                    for ack in (graph_ack, sim_ack)
                )

                http_json("PATCH", f"{base_url}/api/elements/{simulation['id']}?author=student", {
                    "meta": {"simParams": {"h": 1.2}},
                })
                updated = page.wait_for_function("""
                    ({ id, revision }) => window.renderAcks.find(
                        ack => ack.elementId === id && ack.revision > revision
                    )
                """, arg={"id": simulation["id"], "revision": sim_ack["revision"]}).json_value()
                assert float(updated["h"]) == 1.2
                assert updated["eventId"] != sim_ack["eventId"]
                assert updated["clientId"] == sim_ack["clientId"]
                print("Graph SVG, derivative canvas and applied parameter verified at WebSocket acknowledgement.")
                screenshots = Path(__file__).resolve().parents[1] / "outputs" / "wave5"
                screenshots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshots / "renderer-readiness.png"))
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
