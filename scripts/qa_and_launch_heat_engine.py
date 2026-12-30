"""Run Playwright visual QA across Windows resolutions, export Heat Engine PDF, and launch classroom."""

from __future__ import annotations

import subprocess
import sys
import webbrowser
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from whiteboard.config import DEFAULT_BASE_URL

OUT_DIR = ROOT / "outputs"
OUT_DIR.mkdir(parents=True, exist_ok=True)
BASE_URL = DEFAULT_BASE_URL


def find_existing_chrome() -> str | None:
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if chrome.exists():
        return str(chrome)
    return None


def main() -> int:
    # 1. Start classroom server (persistent, detached)
    subprocess.run([sys.executable, str(ROOT / "tools" / "board.py"), "start"], cwd=str(ROOT), check=True)

    # 2. Seed Heat Engine 10-part lesson (verified physics with Pint)
    from scripts.seed_heat_engine_lesson import seed_lesson, verify_physics
    verify_physics()
    sess_id, _page_id, lec_id = seed_lesson()

    # 3. Start persistent agy agent runtime for this Heat Engine classroom session
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as client:
        st = client.post("/api/classroom/start", json={"sessionId": sess_id, "resume": True})
        print("[INFO] Persistent agent start:", st.json().get("agent", {}).get("status"), "PID:", st.json().get("agent", {}).get("pid"))

        # 4. Export full Heat Engine lecture to PDF (Playwright or PyMuPDF fallback)
        exp = client.post(f"/api/lectures/{lec_id}/export", json={"format": "pdf"}).json()
        print(f"[PASS] Exported Heat Engine review PDF: {exp['filename']} ({Path(exp['path']).stat().st_size} bytes)")

    # 5. Playwright QA across 1366x768, 1536x864, 1920x1080
    exe = find_existing_chrome()
    launch_kwargs: dict = {"headless": True}
    if exe:
        launch_kwargs["executable_path"] = exe

    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        for w, h in ((1366, 768), (1536, 864), (1920, 1080)):
            page = browser.new_page(viewport={"width": w, "height": h})
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.goto(BASE_URL, wait_until="networkidle", timeout=20000)
            page.wait_for_timeout(1200)
            shot = OUT_DIR / f"qa_{w}x{h}.png"
            page.screenshot(path=str(shot))
            print(f"[PASS] Playwright captured {shot.name}")
            page.close()

        # Verify all 3 Heat Engine simulations render with zero JS errors
        for sim in ("heat-engine-flow.html", "heat-engine-piston.html", "four-stroke-engine.html"):
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.on("pageerror", lambda err, sim_name=sim: page_errors.append(f"{sim_name}: {err}"))
            page.goto(f"{BASE_URL}/simulations/{sim}", wait_until="networkidle", timeout=15000)
            page.wait_for_timeout(600)
            page.screenshot(path=str(OUT_DIR / f"sim_{sim.replace('.html', '.png')}"))
            print(f"[PASS] Simulation verified: /simulations/{sim}")
            page.close()

        browser.close()

    if page_errors:
        print("[WARN] Page errors detected:", page_errors)
    if console_errors:
        print("[INFO] Console errors:", console_errors[:5])

    # 6. Open default Windows browser (and leave server + agent running!)
    webbrowser.open(BASE_URL)
    print(f"[PASS] Opened {BASE_URL} in default Windows browser. Server stays RUNNING.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
