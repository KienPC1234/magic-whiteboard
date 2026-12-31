"""Export synchronized lectures (steps, formulas, board illustrations, notes) to HTML, Markdown, or PDF."""

from __future__ import annotations

import html
import logging
from pathlib import Path

import pymupdf

from .db import EXPORTS_DIR, WORKSPACE_ROOT
from .models import BoardElement, LectureInfo, LectureStep, PageInfo, new_id
from .pdf_service import pick_unicode_font_path as _pick_unicode_font_path

logger = logging.getLogger(__name__)

_KATEX_DIST = WORKSPACE_ROOT / "web" / "node_modules" / "katex" / "dist"

LEVEL_LABELS = {
    "intuition": "Trực giác",
    "basic": "Giải thích cơ bản",
    "detailed": "Giải thích chi tiết",
    "proof": "Chứng minh toán học",
    "application": "Ứng dụng thực tế",
    "advanced": "Kiến thức nâng cao",
}


def _katex_asset_tags(*, for_file_uri: bool = False) -> str:
    css = _KATEX_DIST / "katex.min.css"
    js = _KATEX_DIST / "katex.min.js"
    auto = _KATEX_DIST / "contrib" / "auto-render.min.js"
    has_local = css.is_file() and js.is_file() and auto.is_file()
    if has_local and for_file_uri:
        css_url = css.as_uri()
        js_url = js.as_uri()
        auto_url = auto.as_uri()
    elif has_local:
        css_url = "/files/katex/katex.min.css"
        js_url = "/files/katex/katex.min.js"
        auto_url = "/files/katex/contrib/auto-render.min.js"
    else:
        css_url = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css"
        js_url = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"
        auto_url = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"
    return (
        f'<link rel="stylesheet" href="{css_url}" />\n'
        f'  <script defer src="{js_url}"></script>\n'
        f'  <script defer src="{auto_url}"\n'
        '          onload="window.__katexReady=false;try{renderMathInElement(document.body,{delimiters:[{left:\'$$\',right:\'$$\',display:true},{left:\'$\',right:\'$\',display:false}],strict:false,throwOnError:false});}finally{window.__katexReady=true;}"></script>'
    )


def _page_title_map(pages: list[PageInfo] | None) -> dict[str, str]:
    if not pages:
        return {}
    return {p.id: (p.title or f"Trang {p.indexOrder + 1}") for p in pages}


def _element_label(el: BoardElement) -> str:
    if el.mathSource:
        return str(el.mathSource)
    if el.content:
        return str(el.content)
    title = (el.meta or {}).get("title")
    if title:
        return str(title)
    return el.type


def export_lecture_markdown(
    lecture: LectureInfo,
    steps: list[LectureStep],
    elements: list[BoardElement] | None = None,
    pages: list[PageInfo] | None = None,
) -> Path:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = EXPORTS_DIR / f"lecture_{lecture.id}_{new_id('md')}.md"
    el_map = {e.id: e for e in (elements or [])}
    page_titles = _page_title_map(pages)
    multi_page = len(page_titles) > 1

    lines: list[str] = [
        f"# {lecture.title}",
        "",
        f"- **Môn học**: {lecture.subject}",
        f"- **Số bước**: {len(steps)}",
    ]
    if multi_page:
        lines.append(f"- **Số trang bảng**: {len(page_titles)}")
    lines.append("")
    if lecture.summary:
        lines.extend([lecture.summary, ""])

    for i, s in enumerate(steps, 1):
        status = " [Đã hiểu]" if s.status == "understood" else " [Cần xem lại]" if s.status == "confusing" else ""
        bm = " [Bookmark]" if s.bookmarked else ""
        lines.append(f"## {i}. {s.title}{status}{bm}")
        lines.append("")
        if s.narration:
            lines.append(s.narration)
            lines.append("")
        if s.formulas:
            lines.append("**Công thức:**")
            for f in s.formulas:
                lines.append(f"- `$${f}$$`")
            lines.append("")
        linked = [el_map[eid] for eid in s.elementIds if eid in el_map]
        if linked:
            lines.append("**Liên kết bảng:**")
            for el in linked:
                prefix = f"[{page_titles.get(el.pageId, 'Trang')}] " if multi_page else ""
                lines.append(f"- {prefix}`{el.type}`: {_element_label(el)[:160]}")
            lines.append("")
        for exp in s.explanations:
            lbl = LEVEL_LABELS.get(exp.level, exp.level)
            lines.append(f"### {lbl}" + (f": {exp.title}" if exp.title else ""))
            lines.append("")
            lines.append(exp.content)
            lines.append("")
        if s.thinkingQuestion:
            lines.append(f"> **Câu hỏi suy nghĩ:** {s.thinkingQuestion}")
            lines.append("")
        if s.personalNotes:
            lines.append(f"**Ghi chú cá nhân:** {s.personalNotes}")
            lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def _render_lecture_html_doc(
    lecture: LectureInfo,
    steps: list[LectureStep],
    elements: list[BoardElement],
    pages: list[PageInfo] | None = None,
    *,
    for_file_uri: bool = False,
) -> str:
    el_map = {e.id: e for e in elements}
    page_titles = _page_title_map(pages)
    multi_page = len(page_titles) > 1

    sections: list[str] = []
    for idx, s in enumerate(steps, 1):
        formula_html = "".join(f'<div class="formula">$$ {html.escape(f)} $$</div>' for f in s.formulas)
        linked_items = []
        for eid in s.elementIds:
            el = el_map.get(eid)
            if not el:
                continue
            page_badge = f'<span class="page-badge">{html.escape(page_titles.get(el.pageId, "Trang"))}</span> ' if multi_page else ""
            label = _element_label(el)
            linked_items.append(f"<li>{page_badge}<code>{html.escape(el.type)}</code>: {html.escape(label[:160])}</li>")
        board_box = (
            f'<div class="board-col"><h3>Nội dung bảng</h3><ul>{"".join(linked_items)}</ul>{formula_html}</div>'
            if (linked_items or formula_html)
            else '<div class="board-col"><p class="muted">Không có đối tượng bảng gắn trực tiếp.</p></div>'
        )
        exps_html = "".join(
            f'<div class="exp"><strong>{html.escape(LEVEL_LABELS.get(e.level, e.level))}'
            f'{": " + html.escape(e.title) if e.title else ""}</strong><p>{html.escape(e.content).replace(chr(10), "<br/>")}</p></div>'
            for e in s.explanations
        )
        notes_html = (
            f'<div class="note"><strong>Ghi chú cá nhân:</strong> {html.escape(s.personalNotes).replace(chr(10), "<br/>")}</div>'
            if s.personalNotes else ""
        )
        q_html = (
            f'<div class="think"><strong>Câu hỏi suy nghĩ:</strong> {html.escape(s.thinkingQuestion).replace(chr(10), "<br/>")}</div>'
            if s.thinkingQuestion else ""
        )
        sections.append(
            f"""
            <section class="step">
              <h2>{idx}. {html.escape(s.title)}</h2>
              <div class="step-grid">
                <div class="narration-col">
                  <p class="narration">{html.escape(s.narration or "").replace(chr(10), "<br/>")}</p>
                  {exps_html}
                  {q_html}
                  {notes_html}
                </div>
                {board_box}
              </div>
            </section>
            """
        )

    meta_parts = [f"Môn học: {html.escape(lecture.subject)}", f"{len(steps)} bước giảng"]
    if multi_page:
        meta_parts.append(f"{len(page_titles)} trang bảng")

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <title>{html.escape(lecture.title)}</title>
  {_katex_asset_tags(for_file_uri=for_file_uri)}
  <style>
    @page {{ size: A4; margin: 14mm 12mm; }}
    body {{ font-family: "Segoe UI", system-ui, -apple-system, Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 28px; line-height: 1.65; }}
    .wrap {{ max-width: 980px; margin: 0 auto; }}
    .katex .mord.text {{ font-family: inherit; font-size: 0.92em; }}
    header {{ border-bottom: 2px solid #e2e8f0; padding-bottom: 14px; margin-bottom: 22px; }}
    h1 {{ margin: 0 0 6px; font-size: 1.75rem; }}
    .meta {{ color: #475569; font-size: 0.92rem; }}
    .step {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 18px 22px; margin-bottom: 18px; break-inside: auto; }}
    .step h2 {{ margin: 0 0 10px; font-size: 1.2rem; color: #1d4ed8; break-after: avoid; }}
    .step-grid {{ display: grid; grid-template-columns: 1.45fr 1fr; gap: 18px; align-items: start; }}
    .board-col {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px; font-size: 0.9rem; break-inside: avoid; }}
    .board-col h3 {{ margin: 0 0 8px; font-size: 0.88rem; color: #334155; }}
    .board-col ul {{ margin: 0; padding-left: 18px; }}
    .board-col li {{ margin-bottom: 4px; word-break: break-word; }}
    .page-badge {{ display: inline-block; background: #dbeafe; color: #1e40af; border-radius: 4px; padding: 0 5px; font-size: 0.78rem; }}
    .formula {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px; margin-top: 8px; overflow-x: auto; break-inside: avoid; }}
    .exp {{ background: #eff6ff; border-left: 3px solid #2563eb; padding: 9px 12px; border-radius: 6px; margin-top: 10px; font-size: 0.9rem; break-inside: avoid; }}
    .think {{ background: #f0fdf4; border-left: 3px solid #16a34a; padding: 9px 12px; border-radius: 6px; margin-top: 10px; font-size: 0.9rem; break-inside: avoid; }}
    .note {{ background: #fffbeb; border-left: 3px solid #d97706; padding: 9px 12px; border-radius: 6px; margin-top: 10px; font-size: 0.88rem; break-inside: avoid; }}
    .exp p, .narration {{ margin: 0; }}
    .muted {{ color: #64748b; margin: 0; }}
    @media print {{ body {{ background: #fff; padding: 0; }} .step {{ border: 1px solid #cbd5e1; box-shadow: none; }} }}
    @media (max-width: 780px) {{ .step-grid {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>{html.escape(lecture.title)}</h1>
      <div class="meta">{" · ".join(meta_parts)}</div>
      {f"<p>{html.escape(lecture.summary)}</p>" if lecture.summary else ""}
    </header>
    {"".join(sections) if sections else '<p class="muted">Bài giảng chưa có bước nào.</p>'}
  </div>
</body>
</html>"""


def export_lecture_html(
    lecture: LectureInfo,
    steps: list[LectureStep],
    elements: list[BoardElement],
    pages: list[PageInfo] | None = None,
    *,
    for_file_uri: bool = True,
) -> Path:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = EXPORTS_DIR / f"lecture_{lecture.id}_{new_id('html')}.html"
    doc = _render_lecture_html_doc(lecture, steps, elements, pages, for_file_uri=for_file_uri)
    out.write_text(doc, encoding="utf-8")
    return out


def _wrap_text(font: pymupdf.Font | None, text: str, max_width: float, fontsize: float) -> list[str]:
    """Word-wrap text accurately using real font metrics when available."""
    paragraphs = (text or "").replace("\r\n", "\n").split("\n")
    out: list[str] = []

    def measure(s: str) -> float:
        if font is not None:
            return font.text_length(s, fontsize=fontsize)
        return len(s) * fontsize * 0.52

    for para in paragraphs:
        if not para.strip():
            out.append("")
            continue
        words = para.split(" ")
        line = ""
        for word in words:
            candidate = word if not line else f"{line} {word}"
            if measure(candidate) <= max_width:
                line = candidate
            else:
                if line:
                    out.append(line)
                if measure(word) <= max_width:
                    line = word
                else:
                    chunk = ""
                    for ch in word:
                        if chunk and measure(chunk + ch) > max_width:
                            out.append(chunk)
                            chunk = ch
                        else:
                            chunk += ch
                    line = chunk
        if line:
            out.append(line)
    return out


def _export_lecture_pdf_pymupdf(
    pdf_out: Path,
    lecture: LectureInfo,
    steps: list[LectureStep],
    elements: list[BoardElement],
    pages: list[PageInfo] | None = None,
) -> Path:
    """Reliable multi-page PyMuPDF renderer that never silently clips text."""
    page_w, page_h = 595.0, 842.0
    margin_x = 38.0
    top_y = 42.0
    bottom_y = page_h - 42.0
    content_w = page_w - 2 * margin_x

    doc = pymupdf.open()
    font_path = _pick_unicode_font_path()
    font_obj = pymupdf.Font(fontfile=font_path) if font_path else None
    font_name = "vi_sans" if font_path else "helv"

    def new_page() -> pymupdf.Page:
        p = doc.new_page(width=page_w, height=page_h)
        if font_path:
            p.insert_font(fontname=font_name, fontfile=font_path)
        return p

    page = new_page()
    y = top_y

    def ensure_space(needed: float) -> None:
        nonlocal page, y
        if y + needed > bottom_y:
            page = new_page()
            y = top_y

    def draw_wrapped(
        text: str,
        x: float,
        max_w: float,
        fontsize: float,
        color: tuple[float, float, float],
        *,
        line_gap: float = 1.42,
        bg_fill: tuple[float, float, float] | None = None,
        border_color: tuple[float, float, float] | None = None,
        pad_x: float = 0.0,
        pad_y: float = 0.0,
    ) -> None:
        nonlocal page, y
        inner_w = max(60.0, max_w - 2 * pad_x)
        lines = _wrap_text(font_obj, text, inner_w, fontsize)
        line_h = fontsize * line_gap
        idx = 0
        while idx < len(lines):
            avail = bottom_y - y - 2 * pad_y
            if avail < line_h:
                page = new_page()
                y = top_y
                avail = bottom_y - y - 2 * pad_y
            max_lines = max(1, int(avail // line_h))
            chunk = lines[idx : idx + max_lines]
            idx += len(chunk)
            box_h = len(chunk) * line_h + 2 * pad_y
            if bg_fill is not None or border_color is not None:
                sh = page.new_shape()
                sh.draw_rect(pymupdf.Rect(x, y, x + max_w, y + box_h))
                sh.finish(color=border_color, fill=bg_fill, width=0.6 if border_color else 0)
                sh.commit()
            cursor_y = y + pad_y + fontsize
            for line in chunk:
                if line:
                    page.insert_text(
                        pymupdf.Point(x + pad_x, cursor_y),
                        line,
                        fontname=font_name,
                        fontsize=fontsize,
                        color=color,
                    )
                cursor_y += line_h
            y += box_h

    draw_wrapped(lecture.title, margin_x, content_w, 16.5, (0.06, 0.09, 0.16), line_gap=1.35)
    y += 4
    page_titles = _page_title_map(pages)
    meta = f"Môn học: {lecture.subject} | {len(steps)} bước giảng"
    if len(page_titles) > 1:
        meta += f" | {len(page_titles)} trang bảng"
    draw_wrapped(meta, margin_x, content_w, 9.5, (0.35, 0.42, 0.5), line_gap=1.35)
    if lecture.summary:
        y += 4
        draw_wrapped(lecture.summary, margin_x, content_w, 9.5, (0.18, 0.24, 0.34), line_gap=1.42)
    y += 10
    sh = page.new_shape()
    sh.draw_line(pymupdf.Point(margin_x, y), pymupdf.Point(margin_x + content_w, y))
    sh.finish(color=(0.82, 0.86, 0.91), width=0.8)
    sh.commit()
    y += 12

    el_map = {e.id: e for e in elements}
    multi_page = len(page_titles) > 1

    for step_idx, s in enumerate(steps, 1):
        ensure_space(48)
        draw_wrapped(f"{step_idx}. {s.title}", margin_x, content_w, 12.2, (0.11, 0.31, 0.85), line_gap=1.35)
        y += 4
        if s.narration:
            draw_wrapped(s.narration, margin_x, content_w, 9.8, (0.1, 0.14, 0.2), line_gap=1.46)
            y += 6

        if s.formulas:
            draw_wrapped(
                "Công thức:\n" + "\n".join(f"- {f}" for f in s.formulas),
                margin_x,
                content_w,
                9.2,
                (0.15, 0.2, 0.32),
                bg_fill=(0.96, 0.97, 0.99),
                border_color=(0.82, 0.86, 0.91),
                pad_x=8,
                pad_y=6,
            )
            y += 6

        linked = [el_map[eid] for eid in s.elementIds if eid in el_map]
        if linked:
            link_lines = []
            for el in linked[:16]:
                prefix = f"[{page_titles.get(el.pageId, 'Trang')}] " if multi_page else ""
                link_lines.append(f"- {prefix}{el.type}: {_element_label(el)[:140]}")
            draw_wrapped(
                "Liên kết bảng:\n" + "\n".join(link_lines),
                margin_x,
                content_w,
                8.8,
                (0.25, 0.32, 0.42),
                bg_fill=(0.98, 0.98, 0.99),
                border_color=(0.86, 0.89, 0.93),
                pad_x=8,
                pad_y=5,
            )
            y += 6

        for exp in s.explanations:
            lbl = LEVEL_LABELS.get(exp.level, exp.level)
            heading = f"[{lbl}] {exp.title}: " if exp.title else f"[{lbl}] "
            draw_wrapped(
                heading + exp.content,
                margin_x + 8,
                content_w - 8,
                9.0,
                (0.12, 0.25, 0.55),
                bg_fill=(0.94, 0.97, 1.0),
                border_color=(0.75, 0.85, 0.98),
                pad_x=7,
                pad_y=5,
            )
            y += 5

        if s.thinkingQuestion:
            draw_wrapped(
                f"Câu hỏi suy nghĩ: {s.thinkingQuestion}",
                margin_x + 8,
                content_w - 8,
                9.0,
                (0.08, 0.38, 0.2),
                bg_fill=(0.94, 0.99, 0.96),
                border_color=(0.73, 0.91, 0.78),
                pad_x=7,
                pad_y=5,
            )
            y += 5

        if s.personalNotes:
            draw_wrapped(
                f"Ghi chú cá nhân: {s.personalNotes}",
                margin_x + 8,
                content_w - 8,
                9.0,
                (0.45, 0.28, 0.04),
                bg_fill=(1.0, 0.98, 0.92),
                border_color=(0.95, 0.82, 0.52),
                pad_x=7,
                pad_y=5,
            )
            y += 5

        y += 10

    # Add page numbers footer across all pages
    total = len(doc)
    for idx, p in enumerate(doc, 1):
        footer = f"Trang {idx} / {total}"
        fw = font_obj.text_length(footer, fontsize=8.5) if font_obj else len(footer) * 4.5
        p.insert_text(
            pymupdf.Point((page_w - fw) / 2, page_h - 20),
            footer,
            fontname=font_name,
            fontsize=8.5,
            color=(0.45, 0.52, 0.6),
        )

    doc.save(str(pdf_out))
    doc.close()
    return pdf_out


async def export_lecture_pdf(
    lecture: LectureInfo,
    steps: list[LectureStep],
    elements: list[BoardElement],
    pages: list[PageInfo] | None = None,
) -> Path:
    """Export study-formatted multi-page PDF: uses Playwright when available, PyMuPDF fallback otherwise."""
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    pdf_out = EXPORTS_DIR / f"lecture_{lecture.id}_{new_id('pdf')}.pdf"
    tmp_html = EXPORTS_DIR / f".tmp_{lecture.id}_{new_id('html')}.html"
    tmp_html.write_text(
        _render_lecture_html_doc(lecture, steps, elements, pages, for_file_uri=True),
        encoding="utf-8",
    )

    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeout
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page()
                await page.goto(tmp_html.as_uri(), wait_until="load", timeout=20000)
                try:
                    await page.wait_for_function("() => window.__katexReady === true", timeout=5000)
                except PlaywrightTimeout:
                    logger.debug("KaTeX was unavailable before the PDF export deadline")
                await page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                await page.pdf(
                    path=str(pdf_out),
                    format="A4",
                    print_background=True,
                    display_header_footer=True,
                    header_template="<div></div>",
                    footer_template=(
                        '<div style="width:100%;text-align:center;font-size:9px;color:#64748b;">'
                        'Trang <span class="pageNumber"></span> / <span class="totalPages"></span></div>'
                    ),
                    margin={"top": "14mm", "bottom": "16mm", "left": "12mm", "right": "12mm"},
                )
            finally:
                await browser.close()
        return pdf_out
    except Exception as exc:  # noqa: BLE001 - Playwright launch/render errors vary by platform and browser install.
        logger.warning("Playwright lecture PDF export failed, falling back to PyMuPDF: %s", exc)
    finally:
        try:
            tmp_html.unlink(missing_ok=True)
        except OSError:
            pass

    return _export_lecture_pdf_pymupdf(pdf_out, lecture, steps, elements, pages)
