"""Export synchronized lectures (steps, formulas, board illustrations, notes) to HTML, Markdown, or PDF."""

from __future__ import annotations

import html
import logging
from pathlib import Path

import pymupdf

from .db import EXPORTS_DIR, WORKSPACE_ROOT
from .models import BoardElement, LectureInfo, LectureStep, new_id

logger = logging.getLogger(__name__)

_KATEX_DIST = WORKSPACE_ROOT / "web" / "node_modules" / "katex" / "dist"


def _katex_asset_tags() -> str:
    css = _KATEX_DIST / "katex.min.css"
    js = _KATEX_DIST / "katex.min.js"
    auto = _KATEX_DIST / "contrib" / "auto-render.min.js"
    if css.is_file() and js.is_file() and auto.is_file():
        css_url = css.as_uri()
        js_url = js.as_uri()
        auto_url = auto.as_uri()
    else:
        css_url = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css"
        js_url = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"
        auto_url = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"
    return (
        f'<link rel="stylesheet" href="{css_url}" />\n'
        f'  <script defer src="{js_url}"></script>\n'
        f'  <script defer src="{auto_url}"\n'
        '          onload="renderMathInElement(document.body, {delimiters:[{left:\'$$\',right:\'$$\',display:true},{left:\'$\',right:\'$\',display:false}]});"></script>'
    )


def _pick_unicode_font_path() -> str | None:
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

LEVEL_LABELS = {
    "intuition": "Trực giác",
    "basic": "Giải thích cơ bản",
    "detailed": "Giải thích chi tiết",
    "proof": "Chứng minh toán học",
    "application": "Ứng dụng thực tế",
    "advanced": "Kiến thức nâng cao",
}


def export_lecture_markdown(lecture: LectureInfo, steps: list[LectureStep]) -> Path:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = EXPORTS_DIR / f"lecture_{lecture.id}_{new_id('md')}.md"
    lines: list[str] = [
        f"# {lecture.title}",
        "",
        f"- **Môn học**: {lecture.subject}",
        f"- **Số bước**: {len(steps)}",
        "",
    ]
    if lecture.summary:
        lines.extend([lecture.summary, ""])

    for i, s in enumerate(steps, 1):
        status = " [Đã hiểu]" if s.status == "understood" else " [Cần xem lại]" if s.status == "confusing" else ""
        bm = " [Bookmark]" if s.bookmarked else ""
        lines.append(f"## {i}. {s.title}{status}{bm}")
        lines.append("")
        lines.append(s.narration)
        lines.append("")
        if s.formulas:
            lines.append("**Công thức:**")
            for f in s.formulas:
                lines.append(f"- `{f}`")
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


def export_lecture_html(lecture: LectureInfo, steps: list[LectureStep], elements: list[BoardElement]) -> Path:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = EXPORTS_DIR / f"lecture_{lecture.id}_{new_id('html')}.html"
    el_map = {e.id: e for e in elements}

    sections: list[str] = []
    for idx, s in enumerate(steps, 1):
        formula_html = "".join(f'<div class="formula">$$ {html.escape(f)} $$</div>' for f in s.formulas)
        linked_items = []
        for eid in s.elementIds:
            el = el_map.get(eid)
            if not el:
                continue
            label = el.mathSource or el.content or el.type
            linked_items.append(f"<li><code>{html.escape(el.type)}</code>: {html.escape(str(label)[:140])}</li>")
        board_box = (
            f'<div class="board-col"><h3>Nội dung bảng</h3><ul>{"".join(linked_items)}</ul>{formula_html}</div>'
            if (linked_items or formula_html)
            else '<div class="board-col"><p class="muted">Không có đối tượng bảng gắn trực tiếp.</p></div>'
        )
        exps_html = "".join(
            f'<div class="exp"><strong>{html.escape(LEVEL_LABELS.get(e.level, e.level))}'
            f'{": " + html.escape(e.title) if e.title else ""}</strong><p>{html.escape(e.content)}</p></div>'
            for e in s.explanations
        )
        notes_html = f'<div class="note"><strong>Ghi chú cá nhân:</strong> {html.escape(s.personalNotes)}</div>' if s.personalNotes else ""
        q_html = f'<div class="think"><strong>Câu hỏi suy nghĩ:</strong> {html.escape(s.thinkingQuestion)}</div>' if s.thinkingQuestion else ""
        sections.append(
            f"""
            <section class="step">
              <h2>{idx}. {html.escape(s.title)}</h2>
              <div class="step-grid">
                <div class="narration-col">
                  <p class="narration">{html.escape(s.narration).replace(chr(10), "<br/>")}</p>
                  {exps_html}
                  {q_html}
                  {notes_html}
                </div>
                {board_box}
              </div>
            </section>
            """
        )

    doc = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <title>{html.escape(lecture.title)}</title>
  {_katex_asset_tags()}
  <style>
    body {{ font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 28px; line-height: 1.68; }}
    .wrap {{ max-width: 980px; margin: 0 auto; }}
    header {{ border-bottom: 2px solid #e2e8f0; padding-bottom: 14px; margin-bottom: 24px; }}
    h1 {{ margin: 0 0 6px; font-size: 1.8rem; }}
    .meta {{ color: #475569; font-size: 0.92rem; }}
    .step {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px 24px; margin-bottom: 20px; page-break-inside: avoid; }}
    .step h2 {{ margin-top: 0; font-size: 1.25rem; color: #1d4ed8; }}
    .step-grid {{ display: grid; grid-template-columns: 1.45fr 1fr; gap: 20px; align-items: start; }}
    .board-col {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px; font-size: 0.92rem; }}
    .board-col h3 {{ margin: 0 0 8px; font-size: 0.9rem; color: #334155; }}
    .formula {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px; margin-top: 8px; overflow-x: auto; }}
    .exp {{ background: #eff6ff; border-left: 3px solid #2563eb; padding: 10px 12px; border-radius: 6px; margin-top: 10px; font-size: 0.92rem; }}
    .think {{ background: #f0fdf4; border-left: 3px solid #16a34a; padding: 10px 12px; border-radius: 6px; margin-top: 10px; font-size: 0.92rem; }}
    .note {{ background: #fffbeb; border-left: 3px solid #d97706; padding: 10px 12px; border-radius: 6px; margin-top: 10px; font-size: 0.9rem; }}
    .muted {{ color: #64748b; }}
    @media print {{ body {{ background: #fff; padding: 0; }} .step {{ border: 1px solid #cbd5e1; }} }}
    @media (max-width: 780px) {{ .step-grid {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>{html.escape(lecture.title)}</h1>
      <div class="meta">Môn học: {html.escape(lecture.subject)} · {len(steps)} bước giảng</div>
      {f"<p>{html.escape(lecture.summary)}</p>" if lecture.summary else ""}
    </header>
    {"".join(sections)}
  </div>
</body>
</html>"""
    out.write_text(doc, encoding="utf-8")
    return out


async def export_lecture_pdf(lecture: LectureInfo, steps: list[LectureStep], elements: list[BoardElement]) -> Path:
    """Export study-formatted PDF: uses Playwright when available, PyMuPDF fallback otherwise."""
    html_path = export_lecture_html(lecture, steps, elements)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    pdf_out = EXPORTS_DIR / f"lecture_{lecture.id}_{new_id('pdf')}.pdf"

    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page()
                await page.goto(html_path.as_uri(), wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_timeout(500)
                await page.pdf(
                    path=str(pdf_out),
                    format="A4",
                    print_background=True,
                    margin={"top": "14mm", "bottom": "14mm", "left": "12mm", "right": "12mm"},
                )
            finally:
                await browser.close()
        return pdf_out
    except Exception as exc:
        logger.warning("Playwright lecture PDF export failed, falling back to PyMuPDF: %s", exc)

    # Clean PyMuPDF fallback with structured side-by-side step layout
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    font_path = _pick_unicode_font_path()
    font_kwargs: dict[str, object] = {}
    if font_path:
        page.insert_font(fontname="vi_sans", fontfile=font_path)
        font_kwargs = {"fontname": "vi_sans"}
    y = 44.0
    page.insert_textbox(pymupdf.Rect(38, y, 557, y + 36), lecture.title, fontsize=17, color=(0.06, 0.09, 0.16), **font_kwargs)
    y += 38
    page.insert_textbox(
        pymupdf.Rect(38, y, 557, y + 18),
        f"Môn học: {lecture.subject} | {len(steps)} bước giảng",
        fontsize=10,
        color=(0.35, 0.42, 0.5),
        **font_kwargs,
    )
    y += 26

    for idx, s in enumerate(steps, 1):
        narr_txt = s.narration or ""
        narr_lines = max(4, (len(narr_txt) // 58) + narr_txt.count("\n") + 2)
        formula_txt = (
            "Công thức:\n" + "\n".join(s.formulas)
            if s.formulas
            else "Liên kết: " + ", ".join(s.elementIds[:8])
        )
        formula_lines = max(4, (len(formula_txt) // 28) + formula_txt.count("\n") + 2)
        box_h = max(120.0, min(560.0, max(narr_lines, formula_lines) * 13.5))
        if y + box_h + 36 > 800:
            page = doc.new_page(width=595, height=842)
            if font_path:
                page.insert_font(fontname="vi_sans", fontfile=font_path)
            y = 44.0
        rect_title = pymupdf.Rect(38, y, 557, y + 22)
        page.insert_textbox(rect_title, f"{idx}. {s.title}", fontsize=12, color=(0.11, 0.31, 0.85), **font_kwargs)
        y += 22
        left_rect = pymupdf.Rect(38, y, 365, y + box_h)
        right_rect = pymupdf.Rect(378, y, 557, y + box_h)
        sh = page.new_shape()
        sh.draw_rect(right_rect)
        sh.finish(color=(0.82, 0.86, 0.91), fill=(0.97, 0.98, 0.99), width=0.8)
        sh.commit()

        page.insert_textbox(left_rect, narr_txt, fontsize=9.5, color=(0.1, 0.14, 0.2), **font_kwargs)
        page.insert_textbox(
            pymupdf.Rect(386, y + 8, 549, y + box_h - 6),
            formula_txt,
            fontsize=9,
            color=(0.2, 0.26, 0.38),
            **font_kwargs,
        )
        y += box_h + 14

        for exp in s.explanations:
            exp_lines = max(2, (len(exp.content) // 85) + exp.content.count("\n") + 2)
            exp_h = max(34.0, min(220.0, exp_lines * 12.5))
            if y + exp_h > 800:
                page = doc.new_page(width=595, height=842)
                if font_path:
                    page.insert_font(fontname="vi_sans", fontfile=font_path)
                y = 44.0
            lbl = LEVEL_LABELS.get(exp.level, exp.level)
            page.insert_textbox(
                pymupdf.Rect(46, y, 548, y + exp_h),
                f"[{lbl}] {exp.content}",
                fontsize=8.8,
                color=(0.12, 0.25, 0.55),
                **font_kwargs,
            )
            y += exp_h + 6

    doc.save(str(pdf_out))
    doc.close()
    return pdf_out
