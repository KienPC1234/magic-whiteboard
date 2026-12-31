"""High-fidelity PDF export by rendering the local frontend via Playwright (zero external CDN)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pymupdf

from .db import EXPORTS_DIR, SCREENSHOTS_DIR
from .models import BoardElement, new_id

logger = logging.getLogger(__name__)


def compute_board_capture_frame(
    elements: list[BoardElement],
    *,
    padding: float = 48.0,
    max_width: int = 1920,
    max_height: int = 3600,
    min_width: int = 1024,
    min_height: int = 640,
) -> tuple[dict[str, float], dict[str, int]]:
    """Compute viewport {x, y, zoom} and browser size {width, height} that frames all elements cleanly."""
    visible = [e for e in elements if not e.hidden]
    if not visible:
        return {"x": 0.0, "y": 0.0, "zoom": 1.0}, {"width": min_width, "height": min_height}

    min_x = float("inf")
    min_y = float("inf")
    max_x = float("-inf")
    max_y = float("-inf")
    for el in visible:
        if el.points and len(el.points) > 0:
            for px, py in el.points:
                min_x = min(min_x, px)
                min_y = min(min_y, py)
                max_x = max(max_x, px)
                max_y = max(max_y, py)
        else:
            min_x = min(min_x, el.x)
            min_y = min(min_y, el.y)
            max_x = max(max_x, el.x + max(el.width, 40.0))
            max_y = max(max_y, el.y + max(el.height, 30.0))

    raw_w = max(max_x - min_x + padding * 2, 400.0)
    raw_h = max(max_y - min_y + padding * 2, 300.0)

    zoom = 1.0
    if raw_w > max_width:
        zoom = min(zoom, max_width / raw_w)
    if raw_h * zoom > max_height:
        zoom = min(zoom, max_height / raw_h)
    zoom = max(0.35, min(1.0, zoom))

    vp_w = int(max(min_width, min(max_width, round(raw_w * zoom))))
    vp_h = int(max(min_height, min(max_height, round(raw_h * zoom))))

    # Center horizontally if padded out to min_width, anchor top-left vertically with padding
    world_offset_x = (vp_w - raw_w * zoom) / 2.0
    offset_x = world_offset_x - (min_x - padding) * zoom
    offset_y = -(min_y - padding) * zoom

    return (
        {"x": round(offset_x, 2), "y": round(offset_y, 2), "zoom": round(zoom, 4)},
        {"width": vp_w, "height": vp_h},
    )


async def _wait_for_render_stability(page: Any, extra_ms: int = 700) -> None:
    await page.evaluate(
        """async () => {
            if (document.fonts && document.fonts.ready) {
                await document.fonts.ready;
            }
            const imgs = Array.from(document.querySelectorAll('img'));
            await Promise.all(imgs.map((img) =>
                img.complete ? Promise.resolve() : new Promise((res) => {
                    img.addEventListener('load', res, { once: true });
                    img.addEventListener('error', res, { once: true });
                    setTimeout(res, 4000);
                })
            ));
        }"""
    )
    await page.wait_for_timeout(extra_ms)


async def export_via_local_frontend_pdf(
    base_url: str,
    *,
    session_id: str,
    board_pages: list[tuple[str, list[BoardElement]]],
    teacher_only: bool = False,
    lecture_id: str | None = None,
    lecture_first: bool = False,
    output_name: str | None = None,
) -> Path:
    """Capture board pages (exact visual layout) and optional lecture script via local Playwright.

    Zero external CDN required: all KaTeX, Mermaid, Recharts, Tailwind, and images load from base_url.
    """
    from playwright.async_api import Error, async_playwright

    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXPORTS_DIR / (output_name or f"export_{new_id('pdf')}.pdf")
    root = base_url.rstrip("/")

    board_pngs: list[tuple[Path, int, int]] = []
    lecture_pdf_path: Path | None = None
    temp_files: list[Path] = []

    try:
        async with async_playwright() as p:
            try:
                browser = await p.chromium.launch(headless=True)
            except Error:
                if sys.platform != "win32":
                    raise
                browser = await p.chromium.launch(channel="msedge", headless=True)

            try:
                # 1. Capture each board page at 2x DPI preserving exact layout, tables, KaTeX, Mermaid, widgets
                for page_id, elements in board_pages:
                    filtered = (
                        [e for e in elements if e.author in ("agent", "system")]
                        if teacher_only
                        else elements
                    )
                    if not [e for e in filtered if not e.hidden]:
                        continue
                    viewport, size = compute_board_capture_frame(filtered)
                    params: dict[str, Any] = {
                        "session_id": session_id,
                        "page_id": page_id,
                        "capture": "board",
                        "x": viewport["x"],
                        "y": viewport["y"],
                        "zoom": viewport["zoom"],
                    }
                    if teacher_only:
                        params["author"] = "teacher"
                    url = f"{root}/?{urlencode(params)}"

                    context = await browser.new_context(viewport=size, device_scale_factor=1.5)
                    try:
                        pw_page = await context.new_page()
                        await pw_page.goto(url, wait_until="domcontentloaded", timeout=25000)
                        board = pw_page.locator("[data-board-ready]").filter(has=pw_page.locator("[data-board-canvas]"))
                        await board.wait_for(timeout=15000)
                        await _wait_for_render_stability(pw_page, extra_ms=450)
                        shot_path = SCREENSHOTS_DIR / f"_tmp_export_{new_id('pg')}.jpg"
                        temp_files.append(shot_path)
                        await board.locator("[data-board-canvas]").screenshot(
                            path=str(shot_path),
                            type="jpeg",
                            quality=88,
                            timeout=20000,
                            style="[data-board-controls] { visibility: hidden !important; }",
                        )
                        board_pngs.append((shot_path, size["width"], size["height"]))
                    finally:
                        await context.close()

                # 2. Capture vector lecture script pages (steps, narration, formulas, explanations, notes)
                if lecture_id:
                    lec_params = {
                        "session_id": session_id,
                        "capture": "lecture",
                        "lecture_id": lecture_id,
                    }
                    lec_url = f"{root}/?{urlencode(lec_params)}"
                    context = await browser.new_context(viewport={"width": 1024, "height": 900}, device_scale_factor=1.5)
                    try:
                        pw_page = await context.new_page()
                        await pw_page.goto(lec_url, wait_until="domcontentloaded", timeout=25000)
                        await pw_page.locator("[data-print-ready='true']").wait_for(timeout=15000)
                        await _wait_for_render_stability(pw_page, extra_ms=500)
                        lecture_pdf_path = EXPORTS_DIR / f"_tmp_lec_{new_id('pdf')}.pdf"
                        temp_files.append(lecture_pdf_path)
                        await pw_page.pdf(
                            path=str(lecture_pdf_path),
                            format="A4",
                            print_background=True,
                            margin={"top": "12mm", "right": "10mm", "bottom": "12mm", "left": "10mm"},
                        )
                    finally:
                        await context.close()
            finally:
                await browser.close()

        # 3. Assemble final multi-page PDF
        merged = pymupdf.open()

        def append_board_pages() -> None:
            for png_path, logical_w, logical_h in board_pngs:
                if not png_path.is_file():
                    continue
                # Match PDF page size to image aspect ratio scaled around A4 (pt)
                max_pt_w = 842.0 if logical_w >= logical_h else 595.0
                scale = max_pt_w / max(logical_w, 1)
                pdf_w = max(200.0, logical_w * scale)
                pdf_h = max(200.0, logical_h * scale)
                pdf_page = merged.new_page(width=pdf_w, height=pdf_h)
                pdf_page.insert_image(pymupdf.Rect(0, 0, pdf_w, pdf_h), filename=str(png_path), keep_proportion=True)

        def append_lecture_pages() -> None:
            if lecture_pdf_path and lecture_pdf_path.is_file():
                with pymupdf.open(str(lecture_pdf_path)) as lec_doc:
                    merged.insert_pdf(lec_doc)

        if lecture_first:
            append_lecture_pages()
            append_board_pages()
        else:
            append_board_pages()
            append_lecture_pages()

        if len(merged) == 0:
            blank = merged.new_page(width=595.0, height=842.0)
            blank.insert_text(pymupdf.Point(48, 72), "No visible content to export.", fontsize=12)

        merged.save(str(out_path), deflate=True, garbage=4)
        merged.close()
        return out_path
    finally:
        for tmp in temp_files:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
