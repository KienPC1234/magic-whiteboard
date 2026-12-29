"""Spatial layout and geometry helpers for non-overlapping agent placement."""

from __future__ import annotations

from typing import Iterable

from .models import BBox, BoardElement


def element_bbox(el: BoardElement) -> BBox:
    if el.points and len(el.points) >= 1 and el.type in ("stroke", "highlight", "arrow"):
        xs = [p[0] for p in el.points]
        ys = [p[1] for p in el.points]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        pad = max(el.style.strokeWidth / 2.0, 2.0)
        return BBox(
            x=min_x - pad,
            y=min_y - pad,
            width=max(max_x - min_x + 2 * pad, 8.0),
            height=max(max_y - min_y + 2 * pad, 8.0),
        )
    return BBox(x=el.x, y=el.y, width=max(el.width, 1.0), height=max(el.height, 1.0))


def bboxes_overlap(a: BBox, b: BBox, padding: float = 16.0) -> bool:
    return not (
        a.x + a.width + padding <= b.x
        or b.x + b.width + padding <= a.x
        or a.y + a.height + padding <= b.y
        or b.y + b.height + padding <= a.y
    )


def elements_in_bbox(elements: Iterable[BoardElement], box: BBox, margin: float = 6.0) -> list[BoardElement]:
    expanded = BBox(
        x=box.x - margin,
        y=box.y - margin,
        width=box.width + 2 * margin,
        height=box.height + 2 * margin,
    )
    matched: list[BoardElement] = []
    for el in elements:
        if el.hidden:
            continue
        eb = element_bbox(el)
        if bboxes_overlap(eb, expanded, padding=0.0):
            matched.append(el)
    return matched


def find_free_spot(
    existing: Iterable[BoardElement],
    target_width: float,
    target_height: float,
    anchor: BBox | None = None,
    padding: float = 28.0,
) -> tuple[float, float]:
    """Find a non-overlapping (x, y) spot preferably to the right of anchor, else below/above/left."""
    boxes = [element_bbox(el) for el in existing if not el.hidden and el.type != "pdf_page"]

    if anchor is None:
        if not boxes:
            return (120.0, 120.0)
        # Try placing below the rightmost/bottommost compact cluster
        min_x = min(b.x for b in boxes)
        max_y = max(b.y + b.height for b in boxes)
        return (min_x, max_y + padding)

    candidates: list[tuple[float, float]] = [
        # Right of selection (preferred teacher explanation zone)
        (anchor.x + anchor.width + 56.0, anchor.y),
        (anchor.x + anchor.width + 56.0, anchor.y - 40.0),
        (anchor.x + anchor.width + 56.0, anchor.y + 80.0),
        # Below selection
        (anchor.x, anchor.y + anchor.height + 48.0),
        # Above selection
        (anchor.x, anchor.y - target_height - 48.0),
        # Left of selection
        (anchor.x - target_width - 56.0, anchor.y),
    ]

    for step in range(1, 7):
        offset = step * (target_height + padding)
        candidates.append((anchor.x + anchor.width + 56.0, anchor.y + offset))
        candidates.append((anchor.x, anchor.y + anchor.height + 48.0 + offset))

    for cx, cy in candidates:
        trial = BBox(x=cx, y=cy, width=target_width, height=target_height)
        if not any(bboxes_overlap(trial, b, padding=padding) for b in boxes):
            return (round(cx, 1), round(cy, 1))

    # Fallback: safely below everything on the page
    max_y = max((b.y + b.height for b in boxes), default=anchor.y + anchor.height)
    return (round(anchor.x, 1), round(max_y + 64.0, 1))


def estimate_text_box(text: str, font_size: float = 18.0, is_formula: bool = False) -> tuple[float, float]:
    lines = text.splitlines() or [text]
    max_len = max((len(line) for line in lines), default=4)
    char_w = font_size * (0.58 if not is_formula else 0.52)
    width = max(120.0, min(640.0, max_len * char_w + 36.0))
    line_h = font_size * (1.55 if not is_formula else 1.85)
    height = max(44.0, len(lines) * line_h + 24.0)
    return (round(width, 1), round(height, 1))
