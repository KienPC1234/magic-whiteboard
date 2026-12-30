"""Spatial layout and geometry helpers for non-overlapping agent placement."""

from __future__ import annotations

from collections.abc import Iterable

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


def segment_intersects_bbox(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    box: BBox,
    pad: float = 8.0,
) -> bool:
    """Return True if the line segment (x1,y1)->(x2,y2) intersects the padded BBox."""
    xmin, xmax = box.x - pad, box.x + box.width + pad
    ymin, ymax = box.y - pad, box.y + box.height + pad
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - xmin), (dx, xmax - x1), (-dy, y1 - ymin), (dy, ymax - y1)):
        if abs(p) < 1e-9:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return t0 <= t1


def is_arrow_path_clear(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    existing: Iterable[BoardElement],
    ignore_ids: set[str] | None = None,
) -> bool:
    """Check that an arrow segment does not cut across any existing board element."""
    skip = ignore_ids or set()
    for el in existing:
        if el.hidden or el.type in ("pdf_page", "arrow") or el.id in skip:
            continue
        if segment_intersects_bbox(x1, y1, x2, y2, element_bbox(el), pad=6.0):
            return False
    return True


def find_free_spot(
    existing: Iterable[BoardElement],
    target_width: float,
    target_height: float,
    anchor: BBox | None = None,
    padding: float = 36.0,
) -> tuple[float, float]:
    """Find a non-overlapping (x, y) spot preferably to the right of anchor, else below/above/left."""
    boxes = [element_bbox(el) for el in existing if not el.hidden and el.type != "pdf_page"]

    if anchor is None:
        if not boxes:
            return (120.0, 120.0)
        # Try placing below the rightmost/bottommost compact cluster
        min_x = min(b.x for b in boxes)
        max_y = max(b.y + b.height for b in boxes)
        return (round(min_x, 1), round(max_y + padding, 1))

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

    for step in range(1, 14):
        offset_y = step * (target_height + padding)
        offset_x = step * (target_width + padding)
        candidates.append((anchor.x + anchor.width + 56.0, anchor.y + offset_y))
        candidates.append((anchor.x, anchor.y + anchor.height + 48.0 + offset_y))
        candidates.append((anchor.x + anchor.width + 56.0 + offset_x, anchor.y))
        if anchor.y - target_height - 48.0 - offset_y >= 24.0:
            candidates.append((anchor.x, anchor.y - target_height - 48.0 - offset_y))
        if anchor.x - target_width - 56.0 - offset_x >= 24.0:
            candidates.append((anchor.x - target_width - 56.0 - offset_x, anchor.y))

    for cx, cy in candidates:
        trial = BBox(x=cx, y=cy, width=target_width, height=target_height)
        if not any(bboxes_overlap(trial, b, padding=padding) for b in boxes):
            return (round(cx, 1), round(cy, 1))

    # Fallback: safely below everything on the page
    max_y = max((b.y + b.height for b in boxes), default=anchor.y + anchor.height)
    return (round(anchor.x, 1), round(max_y + 64.0, 1))


def estimate_text_box(
    text: str,
    font_size: float = 18.0,
    is_formula: bool = False,
    max_width: float = 560.0,
) -> tuple[float, float]:
    """Estimate rendered bounding box accounting for word-wrapping inside max_width."""
    import math

    raw_lines = text.splitlines() or [text]
    char_w = font_size * (0.58 if not is_formula else 0.56)
    usable_max = max(160.0, max_width - 36.0)
    max_chars_per_line = max(12, int(usable_max / max(char_w, 1.0)))

    wrapped_lines = 0
    longest_line_chars = 0
    for line in raw_lines:
        stripped = line.rstrip()
        if not stripped:
            wrapped_lines += 1
            continue
        if is_formula:
            wrapped_lines += 1
            longest_line_chars = max(longest_line_chars, len(stripped))
        else:
            count = max(1, math.ceil(len(stripped) / max_chars_per_line))
            wrapped_lines += count
            longest_line_chars = max(longest_line_chars, min(len(stripped), max_chars_per_line))

    width = max(120.0, min(max_width, longest_line_chars * char_w + 36.0))
    line_h = font_size * (1.58 if not is_formula else 1.9)
    height = max(44.0, wrapped_lines * line_h + 26.0)
    return (round(width, 1), round(height, 1))
