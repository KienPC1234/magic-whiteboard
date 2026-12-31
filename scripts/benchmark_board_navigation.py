"""Measure browser navigation against one built frontend and a temporary classroom."""

from __future__ import annotations

import argparse
import gzip
import json
import re
import statistics
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from e2e_browser_scenarios import (
    create_session,
    find_free_port,
    http_json,
    start_whiteboard_server,
    wait_for_server,
)

FIBER_PROBE = """() => {
  window.__boardCommitSample = null;
  window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
    supportsFiber: true, inject: () => 1,
    onCommitFiberRoot: (_id, root) => {
      const sample = window.__boardCommitSample;
      if (!sample) return;
      sample.commits += 1;
      const stack = [root.current];
      while (stack.length) {
        const fiber = stack.pop();
        if (fiber.memoizedProps?.canvasRef && fiber.memoizedProps?.onChangeViewport && (fiber.flags & 1)) {
          sample.canvasCommits += 1;
          break;
        }
        if (fiber.child) stack.push(fiber.child);
        if (fiber.sibling) stack.push(fiber.sibling);
      }
    },
    onCommitFiberUnmount: () => {},
  };
}"""


def benchmark(dist: Path) -> dict:
    html = (dist / "index.html").read_text(encoding="utf-8")
    initial_sources = list(dict.fromkeys(re.findall(r'["\'](/assets/[^"\']+\.js)["\']', html)))
    assets = [(dist / source.lstrip("/")).read_bytes() for source in initial_sources]
    port = find_free_port()
    base = f"http://127.0.0.1:{port}"
    with TemporaryDirectory(prefix="whiteboard-browser-benchmark-") as temporary:
        server, thread = start_whiteboard_server(Path(temporary), port, find_free_port(), dist_dir=dist)
        try:
            wait_for_server(base)
            session, first = create_session(base, "Benchmark")
            second = http_json("POST", f"{base}/api/sessions/{session}/pages", {"title": "Benchmark B", "activate": False})["id"]
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.add_init_script(f"({FIBER_PROBE})();")
                page.goto(f"{base}/?session_id={session}&page_id={first}", wait_until="networkidle")
                expect(page.locator(f'[data-board-ready="{first}"]')).to_be_visible()
                expect(page.locator('[data-online="true"]')).to_be_visible()
                requests = []
                page.on("request", lambda request: requests.append(urlsplit(request.url).path))
                durations, counts = [], []
                for iteration in range(8):
                    title, destination = ("Benchmark B", second) if iteration % 2 == 0 else ("Trang 1", first)
                    page.get_by_role("button", name="Chuyển trang trong bài học").click()
                    requests.clear()
                    start = time.perf_counter()
                    page.locator(".studio-page-list").get_by_role("button", name=title).click()
                    expect(page.locator(f'[data-board-ready="{destination}"]')).to_be_visible()
                    if iteration >= 2:
                        durations.append((time.perf_counter() - start) * 1000)
                        counts.append(sum(path.startswith("/api/") for path in requests))

                page.evaluate("""async (session) => {
                  window.__boardCommitSample = {commits: 0, canvasCommits: 0};
                  for (let i = 0; i < 20; i++) {
                    const response = await fetch('/api/classroom/status', {
                      method: 'POST', headers: {'Content-Type': 'application/json'},
                      body: JSON.stringify({sessionId: session, status: 'PROCESSING', message: String(i)}),
                    });
                    if (!response.ok) throw new Error('Status HTTP ' + response.status);
                    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                  }
                }""", session)
                render_counts = page.evaluate("window.__boardCommitSample")
                browser_version = browser.version
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
    return {
        "chromium": browser_version,
        "initialJavaScriptBytes": sum(map(len, assets)),
        "initialJavaScriptGzipBytes": sum(len(gzip.compress(asset, compresslevel=6, mtime=0)) for asset in assets),
        "navigationRequests": counts,
        "navigationMedianMs": round(statistics.median(durations), 1),
        "navigationSamplesMs": [round(duration, 1) for duration in durations],
        "statusFrames": 20,
        **render_counts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "web" / "dist")
    print(json.dumps(benchmark(parser.parse_args().dist.resolve()), indent=2))
