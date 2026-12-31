"""PDF import (rasterize pages + extract text) and annotated PDF export using PyMuPDF."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import TypedDict

import pymupdf

from .db import EXPORTS_DIR, UPLOADS_DIR
from .models import BoardElement, new_id

logger = logging.getLogger(__name__)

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


class PdfPageImage(TypedDict):
    pageNumber: int
    imageName: str
    width: float
    height: float


class PreparedPdf(TypedDict):
    pageCount: int
    truncated: bool
    pages: list[PdfPageImage]
    extractedText: list[str]


class InvalidPdf(ValueError):
    pass


def prepare_pdf_images(pdf_path: Path, page_range: str | None, max_pages: int) -> PreparedPdf:
    """Render selected pages and extract searchable text in an isolated worker process."""
    try:
        # Failed path opens can leave a file handle open on Windows. Keep the bounded PDF bytes in the worker.
        pdf = pymupdf.open(stream=pdf_path.read_bytes(), filetype="pdf")
    except (pymupdf.EmptyFileError, pymupdf.FileDataError) as exc:
        raise InvalidPdf("Không thể đọc tệp PDF.") from exc
    with pdf:
        if pdf.needs_pass or not len(pdf):
            raise InvalidPdf("PDF không có trang hoặc được bảo vệ bằng mật khẩu.")
        total_pages = len(pdf)
        selected_indices, truncated = parse_page_range(page_range, total_pages, max_pages=max_pages)
        if not selected_indices:
            raise InvalidPdf("Không có trang PDF phù hợp.")
        images: list[PdfPageImage] = []
        for index in selected_indices:
            page = pdf[index]
            rect = page.rect
            # Preserve the standard resolution for normal pages and bound unusually large raster images.
            scale = min(150 / 72, 4096 / max(rect.width, rect.height, 1.0))
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            image_name = f"page_{index + 1}.png"
            pixmap.save(str(pdf_path.parent / image_name))
            images.append({
                "pageNumber": index + 1,
                "imageName": image_name,
                "width": float(rect.width) * 1.25,
                "height": float(rect.height) * 1.25,
            })
        return {
            "pageCount": total_pages,
            "truncated": truncated,
            "pages": images,
            "extractedText": [page.get_text("text") for page in pdf],
        }


def _insert_textbox_safe(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    text: str,
    *,
    fontsize: float,
    color: tuple[float, float, float],
    text_font_kwargs: dict[str, object],
) -> None:
    """Try inserting text without silently dropping content when rect is slightly tight."""
    base_size = max(7.0, fontsize)
    for size in (base_size, max(7.0, base_size * 0.85), max(6.5, base_size * 0.7)):
        rc = page.insert_textbox(rect, text, fontsize=size, color=color, **text_font_kwargs)
        if rc >= 0:
            return
    expanded = pymupdf.Rect(rect.x0, rect.y0, max(rect.x1, page.rect.width - 16), max(rect.y1 + 120, page.rect.height - 16))
    rc = page.insert_textbox(expanded, text, fontsize=7.5, color=color, **text_font_kwargs)
    if rc < 0:
        page.insert_text(
            pymupdf.Point(rect.x0, rect.y0 + 10),
            text[:160].replace("\n", " "),
            fontsize=7.5,
            color=color,
            **text_font_kwargs,
        )


def _clean_text_for_pdf(raw: str) -> str:
    """Convert light Markdown/LaTeX markup into clean readable Unicode text for PyMuPDF fallback."""
    if not raw:
        return ""
    txt = raw.replace("\r\n", "\n").replace("\r", "\n")
    # Unwrap simple LaTeX text helpers
    txt = re.sub(r"\\text\{([^}]*)\}", r"\1", txt)
    txt = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", txt)
    txt = re.sub(r"\\textbf\{([^}]*)\}", r"\1", txt)
    txt = re.sub(r"\\textit\{([^}]*)\}", r"\1", txt)
    txt = txt.replace(r"\qquad", "   ").replace(r"\quad", "  ").replace(r"\,", " ")
    txt = txt.replace(r"\_", "_").replace(r"\{", "{").replace(r"\}", "}")
    txt = txt.replace(r"\rightarrow", "→").replace(r"\to", "→").replace(r"\leftarrow", "←")
    txt = txt.replace(r"\times", "×").replace(r"\cdot", "·").replace(r"\pm", "±")
    txt = txt.replace(r"\neq", "≠").replace(r"\le", "≤").replace(r"\ge", "≥")
    txt = re.sub(r"\\(?:left|right)", "", txt)
    # Strip basic Markdown markers while preserving structure
    cleaned_lines: list[str] = []
    for line in txt.split("\n"):
        stripped = line.strip()
        if re.match(r"^\|?[\s:\-|]+\|?$", stripped) and "-" in stripped and "|" in stripped:
            continue
        line = re.sub(r"^#{1,6}\s+", "", line)
        line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        line = re.sub(r"~~([^~]+)~~", r"\1", line)
        line = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", line)
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines).strip()


def _wrap_text_lines(text: str, font: pymupdf.Font, fontsize: float, max_width: float) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        if not para.strip():
            lines.append("")
            continue
        words = para.split(" ")
        cur = ""
        for w in words:
            cand = f"{cur} {w}".strip() if cur else w
            if font.text_length(cand, fontsize=fontsize) <= max_width:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                if font.text_length(w, fontsize=fontsize) <= max_width:
                    cur = w
                else:
                    chunk = ""
                    for ch in w:
                        if font.text_length(chunk + ch, fontsize=fontsize) <= max_width:
                            chunk += ch
                        else:
                            if chunk:
                                lines.append(chunk)
                            chunk = ch
                    cur = chunk
        if cur:
            lines.append(cur)
    return lines


def _export_flow_page_pymupdf(
    out_doc: pymupdf.Document,
    elements: list[BoardElement],
    unicode_font_path: str | None,
) -> None:
    """Flow board elements sequentially across A4 portrait pages with zero overlap."""
    page_w, page_h = 595.0, 842.0
    margin_x, margin_top, margin_bottom = 42.0, 44.0, 44.0
    content_w = page_w - margin_x * 2
    font_obj = pymupdf.Font(fontfile=unicode_font_path) if unicode_font_path else pymupdf.Font("helv")
    font_kwargs: dict[str, object] = {"fontname": "vi_unicode", "fontfile": unicode_font_path} if unicode_font_path else {}

    def new_page() -> pymupdf.Page:
        p = out_doc.new_page(width=page_w, height=page_h)
        if unicode_font_path:
            p.insert_font(fontname="vi_unicode", fontfile=unicode_font_path)
        return p

    page = new_page()
    y = margin_top

    def ensure_space(needed: float) -> None:
        nonlocal page, y
        if y + needed > page_h - margin_bottom and y > margin_top + 10:
            page = new_page()
            y = margin_top

    def draw_text_block(raw_text: str, fontsize: float = 10.5, color: tuple[float, float, float] = (0.08, 0.11, 0.17), pad_bg: tuple[float, float, float] | None = None, border: tuple[float, float, float] | None = None) -> None:
        nonlocal page, y
        text = _clean_text_for_pdf(raw_text)
        if not text:
            return
        inner_w = content_w - (20.0 if (pad_bg or border) else 0.0)
        lines = _wrap_text_lines(text, font_obj, fontsize, inner_w)
        line_h = fontsize * 1.42
        idx = 0
        while idx < len(lines):
            avail = (page_h - margin_bottom) - y - (14.0 if (pad_bg or border) else 0.0)
            fit = int(avail // line_h)
            if fit < 1:
                page = new_page()
                y = margin_top
                continue
            chunk = lines[idx : idx + fit]
            block_h = len(chunk) * line_h + (14.0 if (pad_bg or border) else 0.0)
            if pad_bg or border:
                rect = pymupdf.Rect(margin_x, y, margin_x + content_w, y + block_h)
                sh = page.new_shape()
                sh.draw_rect(rect)
                sh.finish(color=border, fill=pad_bg, width=0.6)
                sh.commit()
            tx0 = margin_x + (10.0 if (pad_bg or border) else 0.0)
            ty0 = y + (7.0 if (pad_bg or border) else 0.0)
            for li, line_txt in enumerate(chunk):
                if line_txt:
                    page.insert_text(pymupdf.Point(tx0, ty0 + (li + 0.82) * line_h), line_txt, fontsize=fontsize, color=color, **font_kwargs)
            y += block_h + 10.0
            idx += fit

    content_els = [e for e in elements if not e.hidden and e.type not in ("pdf_page", "stroke", "highlight", "arrow", "shape")]
    content_els.sort(key=lambda e: (round(e.y / 16.0), e.x))

    if not content_els:
        draw_text_block("Trang này chưa có nội dung văn bản, công thức, ảnh hoặc mô phỏng.", fontsize=10.5, color=(0.4, 0.45, 0.55))
        return

    for el in content_els:
        if el.type == "formula":
            draw_text_block(el.mathSource or el.content, fontsize=11.0, color=(0.06, 0.14, 0.32), pad_bg=(0.95, 0.97, 1.0), border=(0.78, 0.84, 0.95))
        elif el.type == "sticky":
            draw_text_block(el.content, fontsize=10.0, color=(0.25, 0.16, 0.04), pad_bg=(1.0, 0.98, 0.88), border=(0.92, 0.78, 0.42))
        elif el.type == "image" and el.content and el.content.startswith("/files/uploads/"):
            from urllib.parse import unquote, urlsplit
            rel = unquote(urlsplit(el.content).path[len("/files/uploads/"):])
            img_path = (UPLOADS_DIR / rel).resolve()
            if img_path.is_file() and img_path.is_relative_to(UPLOADS_DIR.resolve()):
                aspect = (el.height / el.width) if el.width > 0 and el.height > 0 else 0.6
                draw_h = min(320.0, max(120.0, content_w * aspect))
                ensure_space(draw_h + 12.0)
                rect = pymupdf.Rect(margin_x, y, margin_x + content_w, y + draw_h)
                try:
                    page.insert_image(rect, filename=str(img_path), keep_proportion=True)
                    y += draw_h + 12.0
                except (RuntimeError, ValueError, OSError):
                    draw_text_block(f"[Hình ảnh: {img_path.name}]", fontsize=9.5, color=(0.35, 0.4, 0.5))
        elif el.type in ("simulation", "graph"):
            label = str((el.meta or {}).get("title") or ("Đồ thị tương tác" if el.type == "graph" else "Mô phỏng tương tác"))
            sub = (el.meta or {}).get("mermaid")
            body = f"[{label}]" + (f"\n(Sơ đồ Mermaid - dùng nút In / Lưu PDF trên trình duyệt để xuất đồ họa sắc nét)\n{sub!s}" if isinstance(sub, str) else "")
            draw_text_block(body, fontsize=9.5, color=(0.15, 0.22, 0.35), pad_bg=(0.96, 0.97, 0.99), border=(0.72, 0.78, 0.86))
        else:
            draw_text_block(el.content or el.mathSource or "", fontsize=10.5)


def export_page_annotations_to_pdf(
    source_pdf_path: str | None,
    page_elements_list: list[tuple[int | None, list[BoardElement]]] | list[tuple[str | None, int | None, list[BoardElement]]],
    output_name: str | None = None,
) -> Path:
    """Export one or more board pages to a PDF file, preserving original PDF pages when present."""
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXPORTS_DIR / (output_name or f"board_export_{new_id('pdf')}.pdf")

    out_doc = pymupdf.open()
    open_docs: dict[str, pymupdf.Document] = {}

    def get_src_doc(path_str: str | None) -> pymupdf.Document | None:
        if not path_str or not Path(path_str).exists():
            return None
        if path_str not in open_docs:
            open_docs[path_str] = pymupdf.open(path_str)
        return open_docs[path_str]

    unicode_font_path = pick_unicode_font_path()
    text_font_kwargs: dict[str, object] = {}
    if unicode_font_path:
        text_font_kwargs = {"fontname": "vi_unicode", "fontfile": unicode_font_path}

    for entry in page_elements_list:
        if len(entry) == 3:
            page_src_path, doc_page_idx, elements = entry
        else:
            page_src_path = source_pdf_path
            doc_page_idx, elements = entry
        src_doc = get_src_doc(page_src_path)
        pdf_bg = next((e for e in elements if e.type == "pdf_page"), None)
        if src_doc is not None and doc_page_idx is not None and 1 <= doc_page_idx <= len(src_doc):
            out_doc.insert_pdf(src_doc, from_page=doc_page_idx - 1, to_page=doc_page_idx - 1)
            page = out_doc[-1]
            sx = page.rect.width / (pdf_bg.width if pdf_bg and pdf_bg.width > 0 else page.rect.width)
            sy = page.rect.height / (pdf_bg.height if pdf_bg and pdf_bg.height > 0 else page.rect.height)
            ox = pdf_bg.x if pdf_bg else 0.0
            oy = pdf_bg.y if pdf_bg else 0.0
        else:
            _export_flow_page_pymupdf(out_doc, elements, unicode_font_path)
            continue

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
                    _insert_textbox_safe(
                        page,
                        rect,
                        el.content,
                        fontsize=max(8, el.style.fontSize * sx),
                        color=(0.06, 0.09, 0.16),
                        text_font_kwargs=text_font_kwargs,
                    )
            elif el.type in ("text", "formula", "question_marker"):
                txt = el.mathSource or el.content
                if txt:
                    rect = pymupdf.Rect(tx(el.x), ty(el.y), tx(el.x + max(el.width, 160)), ty(el.y + max(el.height, 40)))
                    _insert_textbox_safe(
                        page,
                        rect,
                        txt,
                        fontsize=max(8, el.style.fontSize * sx),
                        color=color,
                        text_font_kwargs=text_font_kwargs,
                    )
            elif el.type == "image" and el.content:
                prefix = "/files/uploads/"
                if el.content.startswith(prefix):
                    from urllib.parse import unquote, urlsplit
                    rel = unquote(urlsplit(el.content).path[len(prefix):])
                    img_path = (UPLOADS_DIR / rel).resolve()
                    if img_path.is_file() and img_path.is_relative_to(UPLOADS_DIR.resolve()):
                        rect = pymupdf.Rect(tx(el.x), ty(el.y), tx(el.x + max(el.width, 40)), ty(el.y + max(el.height, 40)))
                        try:
                            page.insert_image(rect, filename=str(img_path), keep_proportion=True)
                        except (RuntimeError, ValueError, OSError):
                            logger.debug("PDF export could not embed an image", exc_info=True)
            elif el.type in ("simulation", "graph"):
                rect = pymupdf.Rect(tx(el.x), ty(el.y), tx(el.x + max(el.width, 120)), ty(el.y + max(el.height, 60)))
                shape = page.new_shape()
                shape.draw_rect(rect)
                shape.finish(color=(0.58, 0.64, 0.72), fill=(0.96, 0.97, 0.99), width=0.8)
                shape.commit()
                label = str((el.meta or {}).get("title") or ("Đồ thị tương tác" if el.type == "graph" else "Mô phỏng tương tác"))
                sub = (el.meta or {}).get("mermaid")
                body = f"[{el.type}] {label}" + (f"\n{str(sub)[:180]}" if isinstance(sub, str) else "")
                _insert_textbox_safe(
                    page,
                    pymupdf.Rect(rect.x0 + 8, rect.y0 + 8, rect.x1 - 8, rect.y1 - 8),
                    body,
                    fontsize=max(8, 10 * sx),
                    color=(0.15, 0.22, 0.35),
                    text_font_kwargs=text_font_kwargs,
                )

    out_doc.save(str(out_path))
    out_doc.close()
    for src_doc in open_docs.values():
        src_doc.close()
    return out_path
