"""Screenshot & region crop utilities (supports Playwright if available, Pillow fallback)."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PIL import Image, ImageDraw

from .db import SCREENSHOTS_DIR, UPLOADS_DIR
from .models import BBox, BoardElement, new_id


def _paint_local_image(canvas: Image.Image, url: str, x: int, y: int, width: int, height: int) -> None:
    prefix = "/files/uploads/"
    if not url.startswith(prefix) or min(width, height) < 1:
        return
    try:
        source = urlsplit(url)
        root = UPLOADS_DIR.resolve()
        path = (root / unquote(source.path[len(prefix):])).resolve()
        if not path.is_relative_to(root):
            return
        with Image.open(path) as picture:
            scale = min(width / picture.width, height / picture.height)
            image_x = x + (width - picture.width * scale) / 2
            image_y = y + (height - picture.height * scale) / 2
            left = max(0, round(image_x))
            top = max(0, round(image_y))
            right = min(canvas.width, round(image_x + picture.width * scale))
            bottom = min(canvas.height, round(image_y + picture.height * scale))
            if left < right and top < bottom:
                crop = picture.transform(
                    (right - left, bottom - top),
                    Image.Transform.EXTENT,
                    ((left - image_x) / scale, (top - image_y) / scale,
                     (right - image_x) / scale, (bottom - image_y) / scale),
                    resample=Image.Resampling.BILINEAR,
                ).convert("RGBA")
                canvas.paste(crop, (left, top), crop)
    except (OSError, ValueError, Image.DecompressionBombError):
        return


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

    # PDF backgrounds are rendered underneath all board annotations.
    for el in sorted(elements, key=lambda item: (item.type != "pdf_page", item.zIndex)):
        if el.hidden:
            continue
        color = el.style.strokeColor if el.style.strokeColor.startswith("#") else "#0f172a"
        if el.type in ("image", "pdf_page"):
            _paint_local_image(img, el.content, tx(el.x), ty(el.y), round(el.width * scale), round(el.height * scale))
        elif el.type in ("stroke", "highlight", "arrow") and el.points and len(el.points) >= 2:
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
    board_page: str | None = None,
    viewport_size: dict[str, int] | None = None,
) -> Path | None:
    """Capture a live browser screenshot using Playwright if installed."""
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError:
        return None

    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    out = output_path or (SCREENSHOTS_DIR / f"live_{new_id('shot')}.png")
    try:
        async with async_playwright() as p:
            try:
                browser = await p.chromium.launch(headless=True)
            except Error:
                if sys.platform != "win32":
                    raise
                browser = await p.chromium.launch(channel="msedge", headless=True)
            try:
                page = await browser.new_page(viewport=viewport_size or {"width": 1440, "height": 900})
                await page.goto(url, wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_timeout(400)
                if board_page:
                    board = page.locator("[data-board-ready]").filter(has=page.locator("[data-board-canvas]"))
                    await board.wait_for(timeout=5000)
                    if await board.get_attribute("data-board-ready") != board_page:
                        return None
                    await board.locator("[data-board-canvas]").screenshot(
                        path=str(out), timeout=5000, style="[data-board-controls] { visibility: hidden; }"
                    )
                elif region:
                    await page.screenshot(path=str(out), clip=region)
                else:
                    await page.screenshot(path=str(out))
            finally:
                await browser.close()
        return out
    except Exception:  # noqa: BLE001 - Optional Playwright screenshot falls back cleanly to Pillow renderer
        return None
