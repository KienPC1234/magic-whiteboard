"""Arrange existing teaching blocks without changing their content or links."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from .layout import LESSON_BLOCK_GAP, bboxes_overlap, element_bbox, estimate_text_box
from .models import BBox, BoardElement, ElementCreate, ElementStyle, LectureStep

if TYPE_CHECKING:
    from .db import WhiteboardDB

MOVABLE_TYPES = frozenset({"text", "sticky", "formula", "graph", "simulation", "image", "shape", "arrow"})


class LayoutPosition(BaseModel):
    x: float = Field(ge=-20000, le=20000)
    y: float = Field(ge=-20000, le=20000)
    width: float | None = Field(None, ge=60, le=2000)
    height: float | None = Field(None, ge=24, le=4000)


class LayoutMove(LayoutPosition):
    elementId: str
    text: str | None = Field(None, max_length=8000)


class LayoutText(LayoutPosition):
    text: str = Field(min_length=1, max_length=800)
    heading: bool = False


class ExplicitBoardLayout(BaseModel):
    moves: list[LayoutMove] = Field(default_factory=list, max_length=60)
    labels: list[LayoutText] = Field(default_factory=list, max_length=12)
    focus: LayoutPosition | None = None


def plan_explicit_board_layout(elements: list[BoardElement], page_id: str, layout: ExplicitBoardLayout) -> list[dict]:
    visible = {el.id: el for el in elements if not el.hidden}
    moves = {move.elementId: move for move in layout.moves}
    if len(moves) != len(layout.moves) or not (moves or layout.labels):
        raise ValueError("Provide distinct element IDs or new labels.")
    protected = [
        el for el in visible.values()
        if el.author != "agent" or el.locked or el.type not in MOVABLE_TYPES
    ]
    actions: list[dict] = []
    placed: dict[str, BoardElement] = {}
    boxes = []
    for eid, move in moves.items():
        el = visible.get(eid)
        if not el or el.author != "agent" or el.locked or el.rotation or el.type not in MOVABLE_TYPES - {"arrow"}:
            raise ValueError(f"Cannot arrange {eid}. Move only unlocked AI blocks on this page.")
        patch = move.model_dump(exclude_none=True, exclude={"elementId", "text"})
        if move.text is not None:
            if el.type not in {"text", "sticky", "shape"}:
                raise ValueError(f"{eid} is not an editable text block.")
            patch["content"] = move.text
        placed[eid] = el.model_copy(update=patch)
        boxes.append((eid, element_bbox(placed[eid])))
        if any(getattr(el, key) != value for key, value in patch.items()):
            actions.append({"op": "update", "id": eid, "patch": patch, "expectedRevision": el.revision})
    for label in layout.labels:
        size = 24 if label.heading else 17
        width = label.width or 550
        _, estimated = estimate_text_box(label.text, size, max_width=width)
        height = label.height or estimated
        el = ElementCreate(
            pageId=page_id, type="text", author="agent", content=label.text,
            x=label.x, y=label.y, width=width, height=height,
            style=ElementStyle(fontSize=size, strokeColor="#155e54" if label.heading else "#0f172a"),
        )
        boxes.append((label.text[:48], BBox(x=el.x, y=el.y, width=el.width, height=el.height)))
        actions.append({"op": "add", "element": el})
    for label, bounds in boxes:
        for obstacle in protected:
            if bboxes_overlap(bounds, element_bbox(obstacle), padding=0):
                raise ValueError(f"{label} would overlap protected element {obstacle.id}. No changes made.")
    for edge in visible.values():
        if edge.type != "arrow" or len(edge.relatedElementIds) != 2 or not (moves.keys() & set(edge.relatedElementIds)):
            continue
        if edge.author != "agent" or edge.locked:
            raise ValueError(f"A protected connector is attached to {edge.id}. No changes made.")
        start, end = (placed.get(eid) or visible.get(eid) for eid in edge.relatedElementIds)
        if not start or not end:
            continue
        a = [start.x + start.width / 2, start.y + start.height / 2]
        b = [end.x + end.width / 2, end.y + end.height / 2]
        points = [a, b]
        if edge.points and not edge.meta.get("flowchart"):
            old_a, old_b = (visible[eid] for eid in edge.relatedElementIds)
            dx1, dy1 = start.x - old_a.x, start.y - old_a.y
            dx2, dy2 = end.x - old_b.x, end.y - old_b.y
            segments = max(1, len(edge.points) - 1)
            points = [[px + dx1 + (dx2 - dx1) * i / segments, py + dy1 + (dy2 - dy1) * i / segments]
                      for i, (px, py) in enumerate(edge.points)]
        if edge.points != points:
            actions.append({"op": "update", "id": edge.id, "patch": {"points": points},
                            "expectedRevision": edge.revision})
    return actions


@dataclass
class Cluster:
    elements: list[BoardElement]
    bounds: BBox


def _union(boxes: list[BBox]) -> BBox:
    x = min(box.x for box in boxes)
    y = min(box.y for box in boxes)
    return BBox(x=x, y=y, width=max(box.x + box.width for box in boxes) - x,
                height=max(box.y + box.height for box in boxes) - y)


def plan_board_reflow(
    elements: list[BoardElement], steps: list[LectureStep], width: float,
    measurements: dict[str, tuple[int, float]], current_step_id: str | None,
) -> tuple[list[dict], BBox | None]:
    visible = {element.id: element for element in elements if not element.hidden}
    candidates = {
        el.id for el in visible.values() if el.author == "agent" and not el.locked and not el.rotation
        and el.type in MOVABLE_TYPES and (el.type != "arrow" or len(el.relatedElementIds) == 2)
    }
    neighbors: dict[str, set[str]] = defaultdict(set)
    for el in visible.values():
        links = [*el.relatedElementIds]
        if el.parentId:
            links.append(el.parentId)
        for linked_id in links:
            if linked_id in visible:
                neighbors[el.id].add(linked_id)
                neighbors[linked_id].add(el.id)

    sizes: dict[str, BBox] = {}
    for el in visible.values():
        bbox = element_bbox(el)
        measured = measurements.get(el.id)
        if el.type in {"text", "sticky"} and measured and measured[0] == el.revision:
            bbox.height = max(24, measured[1])
        sizes[el.id] = bbox
    clusters: list[Cluster] = []
    fixed_boxes: list[BBox] = []
    visited: set[str] = set()
    for eid in visible:
        pending = [eid]
        linked = []
        while pending:
            current = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            linked.append(current)
            pending.extend(neighbors[current] - visited)
        if not linked:
            continue
        cluster = [visible[key] for key in linked]
        bounds = _union([sizes[key] for key in linked])
        if candidates.issuperset(linked):
            clusters.append(Cluster(cluster, bounds))
        else:
            fixed_boxes.extend(sizes[key] for key in linked)

    ranks: dict[str, int] = {}
    for index, step in enumerate(steps):
        for eid in step.elementIds:
            ranks.setdefault(eid, index)
    clusters.sort(key=lambda cluster: (
        min((ranks.get(el.id, len(steps)) for el in cluster.elements), default=len(steps)),
        cluster.bounds.y, cluster.bounds.x,
    ))
    focus_ids = {eid for step in steps if step.stepId == current_step_id for eid in step.elementIds}
    gap = LESSON_BLOCK_GAP
    rows: list[list[Cluster]] = []
    row_width = 0.0
    for cluster in clusters:
        if not rows or row_width + gap + cluster.bounds.width > width:
            rows.append([])
            row_width = 0.0
        if rows[-1]:
            row_width += gap
        rows[-1].append(cluster)
        row_width += cluster.bounds.width
    actions = []
    first_row: list[BBox] = []
    focus: list[BBox] = []
    y = 100.0
    for index, row in enumerate(rows):
        height = max(cluster.bounds.height for cluster in row)
        row_box = BBox(x=100, y=y, width=sum(cluster.bounds.width for cluster in row) + gap * (len(row) - 1),
                       height=height)
        for obstacle in sorted(fixed_boxes, key=lambda box: box.y):
            if bboxes_overlap(row_box, obstacle, padding=gap):
                row_box.y = obstacle.y + obstacle.height + gap
        x = row_box.x
        for cluster in row:
            dx, dy = round(x - cluster.bounds.x, 1), round(row_box.y - cluster.bounds.y, 1)
            placed = BBox(x=x, y=row_box.y, width=cluster.bounds.width, height=cluster.bounds.height)
            if index == 0:
                first_row.append(placed)
            if any(el.id in focus_ids for el in cluster.elements):
                focus.append(placed)
            for el in cluster.elements:
                patch: dict = {}
                if dx or dy:
                    if el.type == "arrow" and el.points:
                        patch["points"] = [[px + dx, py + dy] for px, py in el.points]
                    else:
                        patch.update(x=el.x + dx, y=el.y + dy)
                if el.type in {"text", "sticky"} and sizes[el.id].height != el.height:
                    patch["height"] = sizes[el.id].height
                if patch:
                    actions.append({"op": "update", "id": el.id, "patch": patch, "expectedRevision": el.revision})
            x += cluster.bounds.width + gap
        y = row_box.y + height + gap
    target = focus or first_row
    return actions, _union(target) if target else None


def apply_board_reflow(
    db: WhiteboardDB, session_id: str, page_id: str, width: float,
    measurements: dict[str, tuple[int, float]], current_step_id: str | None,
) -> tuple[list[dict], BBox | None]:
    lecture = db.get_active_lecture(session_id, page_id)
    steps = db.list_lecture_steps(lecture.id) if lecture else []
    actions, focus = plan_board_reflow(db.get_elements(page_id), steps, width, measurements, current_step_id)
    if not actions:
        return [], focus
    batch = db.apply_batch_atomic(session_id, page_id, actions, label="Sắp xếp lại phần AI")
    return batch["events"], focus
