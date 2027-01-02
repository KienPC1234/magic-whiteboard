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
                    window.renderProgress = [];
                    window.boardSocketReady = false;
                    const send = WebSocket.prototype.send;
                    WebSocket.prototype.send = function(data) {
                        const event = JSON.parse(data);
                        if (event.type === 'element_ack') window.renderProgress.push(event);
                        if (event.type === 'element_ack' && ['rendered', 'failed'].includes(event.status)) {
                            const element = document.querySelector(`[data-el-id="${event.elementId}"]`);
                            event.chartMounted = !!element?.querySelector('svg.recharts-surface');
                            const frame = element?.querySelector('iframe[data-sim-id]');
                            event.canvasWidth = frame?.contentDocument?.querySelector('#graphCanvas')?.width || 0;
                            event.h = frame?.contentDocument?.querySelector('#hSlider')?.value;
                            event.plotlyReady = element?.querySelector('[data-plotly-ready]')?.dataset.plotlyReady;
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

                page.route("**/assets/plotly.min-*.js", lambda route: route.fulfill(
                    content_type="application/javascript",
                    body="""
                        const Plotly = {
                            react: (el, data) => new Promise((resolve, reject) => {
                                window.plotlyReleases ??= {};
                                const name = data[0].name;
                                window.plotlyReleases[name] = () => {
                                    if (name === 'bad') return reject(new Error('Fixture Plotly failure'));
                                    el.innerHTML = '<div data-plotly-ready="' + name + '"></div>';
                                    resolve();
                                };
                            }),
                            purge: (el) => { el.innerHTML = ''; },
                            Plots: { resize() {} },
                        };
                        export default Plotly;
                        export const p = { default: Plotly };
                    """,
                ))

                def plot_params(name):
                    return {"data": [{"type": "scatter", "x": [0, 1], "y": [0, 1], "name": name}]}

                plotly = http_json("POST", endpoint, {
                    "pageId": page_id, "type": "simulation", "x": 80, "y": 425, "width": 500, "height": 300,
                    "content": "native://plotly-chart",
                    "meta": {"simKey": "plotly-chart", "simParams": plot_params("stale")},
                })
                plotly_id = plotly["id"]
                page.wait_for_function(
                    "(id) => window.plotlyReleases?.stale || window.renderAcks.some(a => a.elementId === id)",
                    arg=plotly_id,
                )
                assert page.evaluate("Boolean(window.plotlyReleases?.stale)"), page.evaluate("window.renderAcks")
                assert not page.evaluate("(id) => window.renderAcks.some(a => a.elementId === id)", plotly_id)
                changed_plot = http_json("PATCH", f"{base_url}/api/elements/{plotly_id}?author=student", {
                    "meta": {"simParams": plot_params("ready")},
                })
                assert changed_plot["meta"]["simParams"] == plot_params("ready")
                page.wait_for_function(
                    "({id, rev}) => window.renderProgress.some(a => a.elementId === id && a.revision === rev && a.status === 'rendering')",
                    arg={"id": plotly_id, "rev": changed_plot["revision"]},
                )
                page.evaluate("window.plotlyReleases.stale()")
                page.wait_for_function("() => typeof window.plotlyReleases?.ready === 'function'")
                assert not page.evaluate("(id) => window.renderAcks.some(a => a.elementId === id)", plotly_id)
                page.evaluate("window.plotlyReleases.ready()")
                plot_ack = page.wait_for_function(
                    "(id) => window.renderAcks.find(a => a.elementId === id)", arg=plotly_id
                ).json_value()
                assert plot_ack["status"] == "rendered"
                assert plot_ack["plotlyReady"] == "ready"
                assert plot_ack["revision"] > plotly["revision"]
                http_json("PATCH", f"{base_url}/api/elements/{plotly_id}?author=student", {
                    "meta": {"simParams": plot_params("bad")},
                })
                page.wait_for_function("() => typeof window.plotlyReleases?.bad === 'function'")
                page.evaluate("window.plotlyReleases.bad()")
                failed = page.wait_for_function(
                    "(id) => window.renderAcks.find(a => a.elementId === id && a.status === 'failed')",
                    arg=plotly_id,
                ).json_value()
                assert failed["revision"] > plot_ack["revision"]
                assert failed["eventId"] != plot_ack["eventId"]
                assert failed["error"] == "Fixture Plotly failure"
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function("() => typeof window.plotlyReleases?.bad === 'function'")
                page.evaluate("window.plotlyReleases.bad()")
                page.get_by_text("Fixture Plotly failure", exact=True).wait_for()

                print("Graph SVG, derivative canvas and applied parameter verified at WebSocket acknowledgement.")
                print("Plotly ready, stale revision suppression, failure and persisted parameter verified in Chromium.")
                screenshots = Path(__file__).resolve().parents[1] / "outputs" / "wave5"
                screenshots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshots / "renderer-readiness.png"))
                page.unroute("**/assets/plotly.min-*.js")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function("window.boardSocketReady")
                native_widgets = (
                    ("mafs-scene", {"curves": [{"fn": "x^2"}]}, ".MafsView svg"),
                    ("function-plot", {"data": [{"fn": "x^2"}]}, "svg.function-plot"),
                    ("matter-scene", {"running": False, "walls": False,
                                      "bodies": [{"shape": "circle", "x": 0, "y": 60, "radius": 14, "color": "#ff0000"}]}, "canvas"),
                    ("plotly-chart", plot_params("actual renderer"), ".js-plotly-plot .main-svg"),
                )
                for key, params, selector in native_widgets:
                    widget = http_json("POST", endpoint, {
                        "pageId": page_id, "type": "simulation", "x": 80, "y": 430, "width": 560, "height": 350,
                        "content": f"native://{key}", "meta": {"simKey": key, "simParams": params},
                    })
                    ack = page.wait_for_function(
                        "(id) => window.renderAcks.find(a => a.elementId === id)", arg=widget["id"]
                    ).json_value()
                    assert ack["status"] == "rendered", ack
                    surface = page.locator(f'[data-el-id="{widget["id"]}"] {selector}').first
                    surface.wait_for(state="attached")
                    if key == "matter-scene":
                        assert surface.evaluate("""canvas => {
                            const scale = canvas.width / 640;
                            const [r, g, b] = canvas.getContext('2d').getImageData(4 * scale, 60 * scale, 1, 1).data;
                            return r === 255 && g === 0 && b === 0;
                        }""")
                print("All four native widget libraries acknowledged a real render.")
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
