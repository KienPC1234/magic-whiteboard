"""Spatial layout and geometry helpers for non-overlapping agent placement."""

from __future__ import annotations

from collections.abc import Iterable

from .models import BBox, BoardElement, ElementCreate, ElementStyle, new_id

LESSON_ROW_WIDTH = 1220.0
LESSON_BLOCK_GAP = 28.0


def build_flowchart(
    labels: list[str], elements: list[BoardElement], page_id: str, anchor: BBox | None = None,
    *, lesson_ids: set[str] | None = None, section_ids: set[str] | None = None,
) -> list[ElementCreate]:
    """Lay out an ordered process and persist node IDs for its connectors."""
    columns = min(len(labels), 4)
    width, height, gap = 218, 70, 52
    rows = (len(labels) + columns - 1) // columns
    group_width = columns * (width + gap) - gap
    group_height = rows * (height + gap) - gap
    if lesson_ids is not None and section_ids is not None:
        left, top = place_lesson_block(elements, group_width, group_height, section_ids, lesson_ids)
    else:
        left, top = find_free_spot(elements, group_width, group_height, anchor=anchor, protect_documents=True)
    nodes = []
    edges = []
    for index, label in enumerate(labels):
        row, col = divmod(index, columns)
        x = left + (columns - 1 - col if row % 2 else col) * (width + gap)
        y = top + row * (height + gap)
        node = ElementCreate(
            id=new_id("el"), pageId=page_id, type="shape", shapeType="rect", author="agent",
            x=x, y=y, width=width, height=height, content=label, meta={"flowchart": True},
            style=ElementStyle(strokeColor="#2563eb", fillColor="#eff6ff", rounded=True, fontSize=16),
        )
        if nodes:
            preceding = nodes[-1]
            if preceding.y != y:
                points = [[x + width / 2, preceding.y + height], [x + width / 2, y]]
            elif preceding.x < x:
                points = [[preceding.x + width, y + height / 2], [x, y + height / 2]]
            else:
                points = [[preceding.x, y + height / 2], [x + width, y + height / 2]]
            edges.append(ElementCreate(
                pageId=page_id, type="arrow", author="agent", points=points,
                relatedElementIds=[preceding.id, node.id], meta={"flowchart": True},
                style=ElementStyle(strokeColor="#475569", strokeWidth=2),
            ))
        nodes.append(node)
    return [*nodes, *edges]


def build_branch_flowchart(
    nodes: list[dict[str, str]], edges: list[dict[str, str]], elements: list[BoardElement],
    page_id: str, anchor: BBox | None = None,
    *, lesson_ids: set[str] | None = None, section_ids: set[str] | None = None,
) -> list[ElementCreate]:
    """Place editable process nodes in dependency order, keeping branches aligned by column."""
    labels = {node["key"]: " ".join(node["label"].split()) for node in nodes}
    if len(labels) != len(nodes) or not 2 <= len(nodes) <= 12 or any(not label for label in labels.values()):
        raise ValueError("Provide 2–12 distinct nodes with readable labels.")
    links = {(edge["from"], edge["to"]) for edge in edges}
    if len(links) != len(edges) or not links or any(a not in labels or b not in labels or a == b for a, b in links):
        raise ValueError("Connections must reference distinct existing nodes. Use Mermaid for cycles.")
    if labels.keys() - {key for link in links for key in link}:
        raise ValueError("Connect every node to the process.")
    predecessors = {key: {start for start, end in links if end == key} for key in labels}
    levels: dict[str, int] = {}
    while len(levels) < len(labels):
        ready = [key for key in labels if key not in levels and predecessors[key] <= levels.keys()]
        if not ready:
            raise ValueError("Use Mermaid for diagrams with feedback loops.")
        for key in ready:
            levels[key] = max((levels[parent] + 1 for parent in predecessors[key]), default=0)
    columns = [[key for key in labels if levels[key] == depth] for depth in range(max(levels.values()) + 1)]
    if len(columns) > 4:
        raise ValueError("Use Mermaid for diagrams with more than four stages, or split the explanation.")
    node_width, node_height, column_gap, row_gap = 206, 74, 90, 36
    max_rows = max(map(len, columns))
    group_width = len(columns) * (node_width + column_gap) - column_gap
    group_height = max_rows * (node_height + row_gap) - row_gap
    if lesson_ids is not None and section_ids is not None:
        x, y = place_lesson_block(elements, group_width, group_height, section_ids, lesson_ids)
    else:
        x, y = find_free_spot(elements, group_width, group_height, anchor=anchor, protect_documents=True)
    shapes = {}
    for col, keys in enumerate(columns):
        for row, key in enumerate(keys):
            decision = sum(start == key for start, _ in links) > 1
            shapes[key] = ElementCreate(
                id=new_id("el"), pageId=page_id, type="shape", shapeType="rect", author="agent",
                x=x + col * (node_width + column_gap),
                y=y + (row + (max_rows - len(keys)) / 2) * (node_height + row_gap),
                width=node_width, height=node_height, content=labels[key],
                meta={"flowchart": True, "nodeKey": key, "decision": decision},
                style=ElementStyle(strokeColor="#a16207" if decision else "#2563eb", rounded=True, fontSize=16),
            )
    connectors = []
    for edge in edges:
        start, end = shapes[edge["from"]], shapes[edge["to"]]
        start_y, end_y = start.y + node_height / 2, end.y + node_height / 2
        middle_x = (start.x + node_width + end.x) / 2
        connectors.append(ElementCreate(
            pageId=page_id, type="arrow", author="agent", content=edge.get("label", ""),
            points=[[start.x + node_width, start_y], [middle_x, start_y], [middle_x, end_y], [end.x, end_y]],
            relatedElementIds=[start.id, end.id], meta={"flowchart": True},
            style=ElementStyle(strokeColor="#475569", strokeWidth=2),
        ))
    return [*shapes.values(), *connectors]


def _element_bounds(el: BoardElement) -> tuple[float, float, float, float]:
    """Return raw (x1, y1, x2, y2) bounds without allocating a Pydantic BBox."""
    if el.points and len(el.points) >= 1 and el.type in ("stroke", "highlight", "arrow"):
        xs = [p[0] for p in el.points]
        ys = [p[1] for p in el.points]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        pad = max(el.style.strokeWidth / 2.0, 2.0)
        x1 = min_x - pad
        y1 = min_y - pad
        return (x1, y1, x1 + max(max_x - min_x + 2 * pad, 8.0), y1 + max(max_y - min_y + 2 * pad, 8.0))
    return (el.x, el.y, el.x + max(el.width, 1.0), el.y + max(el.height, 1.0))


def element_bbox(el: BoardElement) -> BBox:
    x1, y1, x2, y2 = _element_bounds(el)
    return BBox(x=x1, y=y1, width=x2 - x1, height=y2 - y1)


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
                t0 = max(t0, t)
            else:
                if t < t0:
                    return False
                t1 = min(t1, t)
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
    *,
    protect_documents: bool = False,
) -> tuple[float, float]:
    """Find a non-overlapping (x, y) spot preferably to the right of anchor, else below/above/left."""
    boxes = []
    document_right: float | None = None
    for el in existing:
        if el.hidden or (el.type == "pdf_page" and not protect_documents):
            continue
        bounds = _element_bounds(el)
        boxes.append(bounds)
        if el.type == "pdf_page" and anchor is not None:
            x1, y1, x2, y2 = bounds
            if anchor.x < x2 and x1 < anchor.x + anchor.width and anchor.y < y2 and y1 < anchor.y + anchor.height:
                document_right = x2 if document_right is None else max(document_right, x2)

    if anchor is None:
        if not boxes:
            return (120.0, 120.0)
        # Try placing below the rightmost/bottommost compact cluster
        min_x = min(b[0] for b in boxes)
        max_y = max(b[3] for b in boxes)
        return (round(min_x, 1), round(max_y + padding, 1))

    ax, ay, aw, ah = anchor.x, anchor.y, anchor.width, anchor.height
    right = max(ax + aw, document_right) if document_right is not None else ax + aw
    candidates: list[tuple[float, float]] = [
        # Right of selection (preferred teacher explanation zone)
        (right + 56.0, ay),
        (right + 56.0, ay - 40.0),
        (right + 56.0, ay + 80.0),
        # Below selection
        (ax, ay + ah + 48.0),
        # Above selection
        (ax, ay - target_height - 48.0),
        # Left of selection
        (ax - target_width - 56.0, ay),
    ]

    for step in range(1, 14):
        offset_y = step * (target_height + padding)
        offset_x = step * (target_width + padding)
        candidates.append((right + 56.0, ay + offset_y))
        candidates.append((ax, ay + ah + 48.0 + offset_y))
        candidates.append((right + 56.0 + offset_x, ay))
        if ay - target_height - 48.0 - offset_y >= 24.0:
            candidates.append((ax, ay - target_height - 48.0 - offset_y))
        if ax - target_width - 56.0 - offset_x >= 24.0:
            candidates.append((ax - target_width - 56.0 - offset_x, ay))

    padded_boxes = [(x1, y1, x2 + padding, y2 + padding) for x1, y1, x2, y2 in boxes]
    w_pad = target_width + padding
    h_pad = target_height + padding

    for cx, cy in candidates:
        tx2 = cx + w_pad
        ty2 = cy + h_pad
        overlaps = False
        for bx1, by1, bx2p, by2p in padded_boxes:
            if tx2 > bx1 and bx2p > cx and ty2 > by1 and by2p > cy:
                overlaps = True
                break
        if not overlaps:
            return (round(cx, 1), round(cy, 1))

    # Fallback: safely below everything on the page
    max_y = max((b[3] for b in boxes), default=ay + ah)
    return (round(ax, 1), round(max_y + 64.0, 1))


def place_lesson_block(
    existing: list[BoardElement], width: float, height: float,
    section_ids: set[str], lesson_ids: set[str],
) -> tuple[float, float]:
    """Place related blocks side by side, then wrap to the start of the next row."""
    visible = [element for element in existing if not element.hidden]
    surfaces = {element.id: _element_bounds(element) for element in visible
                if element.type not in {"arrow", "highlight", "stroke", "pdf_page"}}
    lesson = [surfaces[element_id] for element_id in lesson_ids & surfaces.keys()]
    section = [surfaces[element_id] for element_id in section_ids & surfaces.keys()]
    if not section and not lesson:
        return find_free_spot(visible, width, height, protect_documents=True)
    obstacles = [_element_bounds(element) for element in visible]
    group = section or lesson
    gap = LESSON_BLOCK_GAP if section else 52.0
    x = min(bounds[0] for bounds in group)
    if section:
        last_row_y = max(bounds[1] for bounds in section)
        row = [bounds for bounds in section if bounds[1] >= last_row_y - LESSON_BLOCK_GAP / 2]
        top = min(bounds[1] for bounds in row)
        right = max(bounds[2] for bounds in row) + gap
        if right + width <= x + LESSON_ROW_WIDTH and all(
            right >= bx2 + gap or right + width + gap <= bx1
            or top >= by2 + gap or top + height + gap <= by1
            for bx1, by1, bx2, by2 in obstacles
        ):
            return round(right, 1), round(top, 1)
    y = max(bounds[3] for bounds in group) + gap
    for left, top, right, bottom in sorted(obstacles, key=lambda bounds: bounds[1]):
        if x < right + gap and left < x + width + gap and y < bottom + gap and top < y + height + gap:
            y = bottom + gap
    return round(x, 1), round(y, 1)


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
