"""PDF import (rasterize pages + extract text) and annotated PDF export using PyMuPDF."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pymupdf

from .db import EXPORTS_DIR, UPLOADS_DIR
from .models import BoardElement, new_id

_RGBA_RE = re.compile(
    r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9]*\.?[0-9]+))?\s*\)$",
    re.IGNORECASE,
)


def parse_color_rgba(color: str) -> tuple[tuple[float, float, float], float]:
    """Parse hex, rgb(), or rgba() into ((r, g, b), alpha) in 0..1."""
    raw = (color or "#0f172a").strip()
    m = _RGBA_RE.match(raw)
    if m:
        r = min(255, max(0, int(m.group(1)))) / 255.0
        g = min(255, max(0, int(m.group(2)))) / 255.0
        b = min(255, max(0, int(m.group(3)))) / 255.0
        a = float(m.group(4)) if m.group(4) is not None else 1.0
        return ((r, g, b), min(1.0, max(0.0, a)))

    c = raw.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return ((0.06, 0.09, 0.16), 1.0)
    try:
        return ((int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0), 1.0)
    except ValueError:
        return ((0.06, 0.09, 0.16), 1.0)


def pick_unicode_font_path() -> str | None:
    candidates = [
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/tahoma.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def hex_to_rgb01(color: str) -> tuple[float, float, float]:
    return parse_color_rgba(color)[0]


def parse_page_range(spec: str | None, total_pages: int, max_pages: int = 20) -> tuple[list[int], bool]:
    """Parse a 1-indexed page range string (e.g. '1-5,8,10-12') into 0-indexed page indices.

    Returns (indices, truncated). Caps the number of rasterized pages to `max_pages`.
    """
    if total_pages <= 0:
        return [], False
    cap = max(1, min(max_pages, 50))
    if not spec or not spec.strip():
        indices = list(range(min(total_pages, cap)))
        return indices, total_pages > cap

    chosen: set[int] = set()
    for part in spec.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            left, right = token.split("-", 1)
            try:
                start = max(1, int(left.strip()))
                end = min(total_pages, int(right.strip()))
            except ValueError:
                continue
            if start <= end:
                chosen.update(range(start - 1, end))
        else:
            try:
                num = int(token)
            except ValueError:
                continue
            if 1 <= num <= total_pages:
                chosen.add(num - 1)

    if not chosen:
        indices = list(range(min(total_pages, cap)))
        return indices, total_pages > cap

    ordered = sorted(chosen)
    truncated = len(ordered) > cap
    return ordered[:cap], truncated


def import_pdf_to_images(
    pdf_bytes: bytes,
    filename: str,
    dpi: int = 150,
    *,
    page_range: str | None = None,
    max_pages: int = 20,
) -> dict[str, Any]:
    doc_id = new_id("doc")
    doc_dir = UPLOADS_DIR / doc_id
    doc_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    pdf_path = doc_dir / safe_name
    pdf_path.write_bytes(pdf_bytes)

    pdf = pymupdf.open(str(pdf_path))
    total_pages = len(pdf)
    selected_indices, truncated = parse_page_range(page_range, total_pages, max_pages=max_pages)
    selected_set = set(selected_indices)
    pages_meta: list[dict[str, Any]] = []
    texts: list[str] = []
    scale = dpi / 72.0

    for idx in range(total_pages):
        page = pdf[idx]
        # Extract text from all pages so textbook search works across the entire PDF.
        texts.append(page.get_text("text"))
        if idx not in selected_set:
            continue
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        img_name = f"page_{idx + 1}.png"
        img_path = doc_dir / img_name
        pix.save(str(img_path))
        pages_meta.append(
            {
                "pageNumber": idx + 1,
                "imageUrl": f"/files/uploads/{doc_id}/{img_name}",
                "width": float(page.rect.width) * 1.25,
                "height": float(page.rect.height) * 1.25,
                "pdfWidth": float(page.rect.width),
                "pdfHeight": float(page.rect.height),
            }
        )
    pdf.close()

    return {
        "docId": doc_id,
        "filename": safe_name,
        "storedPath": str(pdf_path),
        "pageCount": total_pages,
        "importedPages": len(pages_meta),
        "truncated": truncated,
        "pages": pages_meta,
        "extractedText": texts,
    }


def export_page_annotations_to_pdf(
    source_pdf_path: str | None,
    page_elements_list: list[tuple[int | None, list[BoardElement]]],
    output_name: str | None = None,
) -> Path:
    """Export one or more board pages to a PDF file, preserving original PDF pages when present."""
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXPORTS_DIR / (output_name or f"board_export_{new_id('pdf')}.pdf")

    out_doc = pymupdf.open()
    src_doc = pymupdf.open(source_pdf_path) if (source_pdf_path and Path(source_pdf_path).exists()) else None
    unicode_font_path = pick_unicode_font_path()
    text_font_kwargs: dict[str, object] = {}
    if unicode_font_path:
        text_font_kwargs = {"fontname": "vi_unicode", "fontfile": unicode_font_path}

    for doc_page_idx, elements in page_elements_list:
        pdf_bg = next((e for e in elements if e.type == "pdf_page"), None)
        if src_doc is not None and doc_page_idx is not None and 1 <= doc_page_idx <= len(src_doc):
            out_doc.insert_pdf(src_doc, from_page=doc_page_idx - 1, to_page=doc_page_idx - 1)
            page = out_doc[-1]
            sx = page.rect.width / (pdf_bg.width if pdf_bg and pdf_bg.width > 0 else page.rect.width)
            sy = page.rect.height / (pdf_bg.height if pdf_bg and pdf_bg.height > 0 else page.rect.height)
            ox = pdf_bg.x if pdf_bg else 0.0
            oy = pdf_bg.y if pdf_bg else 0.0
        else:
            page = out_doc.new_page(width=842, height=595)
            # Fit elements into A4 landscape comfortably
            content_els = [e for e in elements if not e.hidden and e.type != "pdf_page"]
            if content_els:
                min_x = min(e.x for e in content_els) - 30
                min_y = min(e.y for e in content_els) - 30
                max_x = max(e.x + max(e.width, 40) for e in content_els) + 30
                max_y = max(e.y + max(e.height, 30) for e in content_els) + 30
                bw = max(max_x - min_x, 400)
                bh = max(max_y - min_y, 300)
                fit_scale = min((page.rect.width - 40) / bw, (page.rect.height - 40) / bh, 1.0)
                sx = sy = fit_scale
                ox = min_x - 20 / fit_scale
                oy = min_y - 20 / fit_scale
            else:
                sx = sy = 1.0
                ox = oy = 0.0

        def tx(x: float, _ox: float = ox, _sx: float = sx) -> float:
            return (x - _ox) * _sx

        def ty(y: float, _oy: float = oy, _sy: float = sy) -> float:
            return (y - _oy) * _sy

        for el in elements:
            if el.hidden or el.type == "pdf_page":
                continue
            color = hex_to_rgb01(el.style.strokeColor)
            if el.type in ("stroke", "highlight") and el.points and len(el.points) >= 2:
                shape = page.new_shape()
                pts = [pymupdf.Point(tx(p[0]), ty(p[1])) for p in el.points]
                shape.draw_polyline(pts)
                shape.finish(
                    color=color,
                    width=max(0.8, el.style.strokeWidth * sx),
                    stroke_opacity=el.style.opacity if el.type == "highlight" else 1.0,
                )
                shape.commit()
            elif el.type == "arrow" and el.points and len(el.points) >= 2:
                shape = page.new_shape()
                pts = [pymupdf.Point(tx(p[0]), ty(p[1])) for p in el.points]
                shape.draw_polyline(pts)
                shape.finish(color=color, width=max(1.0, el.style.strokeWidth * sx))
                shape.commit()
            elif el.type in ("shape", "sticky"):
                rect = pymupdf.Rect(tx(el.x), ty(el.y), tx(el.x + el.width), ty(el.y + el.height))
                shape = page.new_shape()
                if el.shapeType in ("circle", "ellipse"):
                    shape.draw_oval(rect)
                else:
                    shape.draw_rect(rect)
                if el.style.fillColor and el.style.fillColor != "transparent":
                    fill, fill_opacity = parse_color_rgba(el.style.fillColor)
                else:
                    fill, fill_opacity = None, 1.0
                shape.finish(
                    color=color,
                    fill=fill,
                    fill_opacity=fill_opacity,
                    width=max(0.8, el.style.strokeWidth * sx),
                )
                shape.commit()
                if el.content:
                    page.insert_textbox(rect, el.content, fontsize=max(8, el.style.fontSize * sx), color=(0.06, 0.09, 0.16), **text_font_kwargs)
            elif el.type in ("text", "formula", "question_marker"):
                txt = el.mathSource or el.content
                if txt:
                    rect = pymupdf.Rect(tx(el.x), ty(el.y), tx(el.x + max(el.width, 160)), ty(el.y + max(el.height, 40)))
                    page.insert_textbox(rect, txt, fontsize=max(8, el.style.fontSize * sx), color=color, **text_font_kwargs)

    out_doc.save(str(out_path))
    out_doc.close()
    if src_doc is not None:
        src_doc.close()
    return out_path
