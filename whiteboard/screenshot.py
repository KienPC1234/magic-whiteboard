"""Screenshot & region crop utilities (supports Playwright if available, Pillow fallback)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .db import SCREENSHOTS_DIR
from .models import BBox, BoardElement, new_id


def render_elements_fallback_png(
    elements: list[BoardElement],
    region: BBox | None = None,
    width: int = 1280,
    height: int = 720,
    output_path: Path | None = None,
) -> Path:
    """Fast local fallback screenshot using Pillow when headless browser isn't installed."""
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    out = output_path or (SCREENSHOTS_DIR / f"board_{new_id('shot')}.png")

    img = Image.new("RGB", (width, height), (248, 250, 252))
    draw = ImageDraw.Draw(img)

    if region:
        ox, oy = region.x, region.y
        sx = width / max(region.width, 1.0)
        sy = height / max(region.height, 1.0)
        scale = min(sx, sy)
    else:
        visible = [e for e in elements if not e.hidden]
        if visible:
            min_x = min(e.x for e in visible) - 40
            min_y = min(e.y for e in visible) - 40
            max_x = max(e.x + max(e.width, 60) for e in visible) + 40
            max_y = max(e.y + max(e.height, 40) for e in visible) + 40
            scale = min(width / max(max_x - min_x, 200), height / max(max_y - min_y, 150), 1.5)
            ox, oy = min_x, min_y
        else:
            ox, oy, scale = 0.0, 0.0, 1.0

    def tx(x: float) -> int:
        return int((x - ox) * scale)

    def ty(y: float) -> int:
        return int((y - oy) * scale)

    for el in elements:
        if el.hidden:
            continue
        color = el.style.strokeColor if el.style.strokeColor.startswith("#") else "#0f172a"
        if el.type in ("stroke", "highlight", "arrow") and el.points and len(el.points) >= 2:
            pts = [(tx(p[0]), ty(p[1])) for p in el.points]
            draw.line(pts, fill=color, width=max(1, int(el.style.strokeWidth * scale)))
        elif el.type in ("shape", "sticky"):
            draw.rectangle([tx(el.x), ty(el.y), tx(el.x + el.width), ty(el.y + el.height)], outline=color, width=2)
            if el.content:
                draw.text((tx(el.x) + 8, ty(el.y) + 8), el.content[:120], fill="#0f172a")
        elif el.type in ("text", "formula", "question_marker"):
            txt = el.mathSource or el.content
            draw.text((tx(el.x), ty(el.y)), txt[:160], fill=color)

    img.save(str(out))
    return out


async def capture_live_screenshot(
    url: str,
    output_path: Path | None = None,
    region: dict[str, float] | None = None,
) -> Path | None:
    """Capture a live browser screenshot using Playwright if installed."""
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        return None

    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    out = output_path or (SCREENSHOTS_DIR / f"live_{new_id('shot')}.png")
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1440, "height": 900})
            await page.goto(url, wait_until="networkidle", timeout=15000)
            await page.wait_for_timeout(400)
            if region:
                await page.screenshot(path=str(out), clip=region)
            else:
                await page.screenshot(path=str(out))
            await browser.close()
        return out
    except Exception:
        return None
