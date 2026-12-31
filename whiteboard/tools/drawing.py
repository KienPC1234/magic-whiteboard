"""Board drawing and annotation handlers."""

from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING, Any

from whiteboard.agent.render_wait import broadcast_board_render_events
from whiteboard.layout import (
    bboxes_overlap,
    build_branch_flowchart,
    build_flowchart,
    element_bbox,
    estimate_text_box,
    find_free_spot,
    is_arrow_path_clear,
)
from whiteboard.models import BBox, ElementCreate, ElementStyle, new_id

if TYPE_CHECKING:
    from .executor import ToolCall

MERMAID_HEADER = re.compile(
    r"^(?:flowchart|graph|sequenceDiagram|stateDiagram(?:-v2)?|classDiagram|erDiagram|mindmap)(?=\s|$)", re.IGNORECASE,
)


async def add_text_block(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    sess = call.session
    pid = call.page_id
    existing = agent.db.get_elements(pid)
    if name == "add_formula":
        src = str(args.get("latex") or "")
        fsize = float(args.get("fontSize") or 22.0)
        w, h = estimate_text_box(src.replace(r"\\", "\n"), fsize, is_formula=True, max_width=640.0)
        w, h = max(180.0, w), max(76.0, h)
        el_type = "formula"
        stroke = str(args.get("strokeColor") or "#2563eb")
        fill = str(args.get("fillColor") or "transparent")
        math_src: str | None = src
    elif name == "add_text":
        src = str(args.get("text") or "")
        w, h = estimate_text_box(src, float(args.get("fontSize") or 18.0))
        el_type = "text"
        stroke = str(args.get("strokeColor") or "#0f172a")
        fill = "transparent"
        fsize = float(args.get("fontSize") or 18.0)
        math_src = None
    else:
        src = str(args.get("text") or "")
        w = 390.0
        lines = max(3, sum(max(1, len(ln) // 36 + 1) for ln in src.splitlines()) or 3)
        h = float(min(380, max(124, lines * 30 + 48)))
        el_type = "sticky"
        stroke = str(args.get("strokeColor") or "#2563eb")
        fill = str(args.get("fillColor") or "#eff6ff")
        fsize = 15.0
        math_src = None

    if context.get("_layout_step"):
        px, py = agent._place_board_block(existing, w, h, context)
    elif args.get("x") is not None and args.get("y") is not None:
        req_x, req_y = float(args["x"]), float(args["y"])
        trial = BBox(x=req_x, y=req_y, width=w, height=h)
        obstacles = [element_bbox(e) for e in existing if not e.hidden]
        if any(bboxes_overlap(trial, b, padding=20.0) for b in obstacles):
            px, py = find_free_spot(existing, w, h, anchor=trial, padding=34.0, protect_documents=True)
        else:
            px, py = req_x, req_y
    else:
        anchor_raw = args.get("autoPlaceNear") or context.get("selectionBox")
        anchor = BBox(**anchor_raw) if isinstance(anchor_raw, dict) else None
        if anchor is None:
            sel_ids = set(context.get("selectedIds", sess.selectionIds))
            sel_els = [e for e in existing if e.id in sel_ids]
            if sel_els:
                anchor = element_bbox(sel_els[0])
        px, py = find_free_spot(existing, w, h, anchor=anchor, padding=34.0, protect_documents=True)

    label_map = {
        "add_formula": "AI đang viết công thức…",
        "add_text": "AI đang viết bài…",
        "add_sticky": "AI đang tạo ghi chú…",
    }
    await agent._glide_pointer(px, py, label_map.get(name, "AI đang viết…"), page_id=pid)
    el = ElementCreate(
        type=el_type,
        author="agent",
        x=px,
        y=py,
        width=w,
        height=h,
        content=src,
        mathSource=math_src,
        style=ElementStyle(strokeColor=stroke, fillColor=fill, strokeWidth=2.0, fontSize=fsize),
    )
    saved = agent.db.add_element(agent.session_id, pid, el)
    ack = await agent._broadcast_element_and_wait(
        "element_added",
        saved,
        tool_name=name,
        context=context,
    )
    return {"ok": True, "elementId": saved.id, "x": px, "y": py, **ack}


async def annotate_selection(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    sess = call.session
    pid = call.page_id
    existing = agent.db.get_elements(pid)
    note_text = str(args.get("noteText") or "").strip()
    if not note_text:
        return {"ok": False, "error": "noteText không được để trống."}
    sel_ids = set(context.get("selectedIds", sess.selectionIds))
    anchor_raw = context.get("selectionBox")
    anchor = BBox(**anchor_raw) if isinstance(anchor_raw, dict) else None
    if anchor is None:
        sel_els = [e for e in existing if e.id in sel_ids]
        if sel_els:
            min_x = min(e.x for e in sel_els)
            min_y = min(e.y for e in sel_els)
            max_x = max(e.x + max(e.width, 80.0) for e in sel_els)
            max_y = max(e.y + max(e.height, 40.0) for e in sel_els)
            anchor = BBox(x=min_x, y=min_y, width=max_x - min_x, height=max_y - min_y)

    formula_latex = str(args.get("formulaLatex") or "").strip()
    w = 390.0
    lines = max(3, sum(max(1, len(ln) // 36 + 1) for ln in note_text.splitlines()) or 3)
    h = float(min(380, max(126, lines * 30 + 52)))
    total_h = h + (88.0 if formula_latex else 0.0)
    px, py = find_free_spot(existing, w, total_h, anchor=anchor, padding=36.0, protect_documents=True)

    await agent._glide_pointer(px, py, "AI đang ghi chú giải thích…", page_id=pid)
    sticky_el = ElementCreate(
        id=new_id("el"),
        pageId=pid,
        type="sticky",
        author="agent",
        x=px,
        y=py,
        width=w,
        height=h,
        content=note_text,
        style=ElementStyle(
            strokeColor="#0284c7",
            fillColor=str(args.get("fillColor") or "#f0f9ff"),
            strokeWidth=2.0,
            fontSize=14.5,
        ),
    )
    annotations = [sticky_el]

    if args.get("drawArrow", True) and anchor is not None:
        document_bounds = [
            element_bbox(el) for el in existing if el.type == "pdf_page" and not el.hidden
        ]
        arrow_anchor = next((box for box in document_bounds if bboxes_overlap(box, anchor)), anchor)
        # Connect nearest edge of anchor to nearest edge of note only when short & unobstructed
        if px >= arrow_anchor.x + arrow_anchor.width:
            x1, y1 = arrow_anchor.x + arrow_anchor.width + 6, anchor.y + anchor.height / 2
            x2, y2 = px - 6, py + min(h / 2, 70.0)
        elif px + w <= arrow_anchor.x:
            x1, y1 = arrow_anchor.x - 6, anchor.y + anchor.height / 2
            x2, y2 = px + w + 6, py + min(h / 2, 70.0)
        elif py >= arrow_anchor.y + arrow_anchor.height:
            x1, y1 = anchor.x + anchor.width / 2, arrow_anchor.y + arrow_anchor.height + 6
            x2, y2 = px + w / 2, py - 6
        else:
            x1, y1 = anchor.x + anchor.width / 2, arrow_anchor.y - 6
            x2, y2 = px + w / 2, py + h + 6

        dist = math.hypot(x2 - x1, y2 - y1)
        ignore = sel_ids
        if dist <= 360.0 and is_arrow_path_clear(x1, y1, x2, y2, existing, ignore_ids=ignore):
            arrow_el = ElementCreate(
                pageId=pid,
                type="arrow",
                author="agent",
                x=min(x1, x2),
                y=min(y1, y2),
                width=max(abs(x2 - x1), 8.0),
                height=max(abs(y2 - y1), 8.0),
                points=[[x1, y1], [x2, y2]],
                style=ElementStyle(strokeColor="#ea580c", strokeWidth=2.2),
            )
            annotations.append(arrow_el)

    if formula_latex:
        fx, fy = px, py + h + 14
        f_el = ElementCreate(
            pageId=pid,
            type="formula",
            author="agent",
            x=fx,
            y=fy,
            width=w,
            height=70.0,
            content=formula_latex,
            mathSource=formula_latex,
            style=ElementStyle(strokeColor="#1d4ed8", fillColor="#eff6ff", strokeWidth=1.5, fontSize=18.0),
        )
        annotations.append(f_el)

    batch = agent.db.apply_batch_atomic(
        agent.session_id, pid, [{"op": "add", "element": el.model_dump()} for el in annotations],
        label="Giải thích vùng chọn",
    )
    ack = await broadcast_board_render_events(
        agent.hub, agent.broadcast, batch["events"], run_id=context.get("_run_id"), client_id=context.get("clientId"),
    )
    return {
        "ok": True, "elementIds": [event["element"]["id"] for event in batch["events"]],
        "noteId": sticky_el.id, "transactionId": batch["transactionId"], "x": px, "y": py, **ack,
    }


async def add_arrow(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    pid = call.page_id
    related = []
    if args.get("fromElementId") or args.get("toElementId"):
        source_id, target_id = args.get("fromElementId"), args.get("toElementId")
        if not source_id or not target_id:
            return {"ok": False, "error": "Cần cả ID khối đầu và ID khối đích."}
        elements = agent.db.get_visible_elements_by_ids(agent.session_id, [source_id, target_id], pid)
        boxes = {element.id: element_bbox(element) for element in elements if not element.points}
        if source_id == target_id or source_id not in boxes or target_id not in boxes:
            return {"ok": False, "error": "Chọn hai khối khác nhau trên trang đang mở để nối."}
        start, end = boxes[source_id], boxes[target_id]
        x1, y1 = start.x + start.width / 2, start.y + start.height / 2
        x2, y2 = end.x + end.width / 2, end.y + end.height / 2
        related = [source_id, target_id]
    elif {"x1", "y1", "x2", "y2"} <= args.keys():
        x1, y1 = float(args["x1"]), float(args["y1"])
        x2, y2 = float(args["x2"]), float(args["y2"])
    else:
        return {"ok": False, "error": "Cần hai ID khối hoặc đủ bốn tọa độ để vẽ mũi tên."}
    await agent._glide_pointer(x2, y2, "AI đang vẽ mũi tên…", page_id=pid)
    el = ElementCreate(
        pageId=pid,
        type="arrow",
        author="agent",
        x=min(x1, x2),
        y=min(y1, y2),
        width=max(abs(x2 - x1), 8.0),
        height=max(abs(y2 - y1), 8.0),
        points=[[x1, y1], [x2, y2]],
        relatedElementIds=related,
        meta={"attachedConnector": True} if related else {},
        style=ElementStyle(
            strokeColor=str(args.get("strokeColor") or "#ea580c"),
            strokeWidth=float(args.get("strokeWidth") or 2.5),
        ),
    )
    saved = agent.db.add_element(agent.session_id, pid, el)
    ack = await agent._broadcast_element_and_wait("element_added", saved, tool_name=name, context=context)
    return {"ok": True, "elementId": saved.id, **ack}


async def add_flowchart(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    pid = call.page_id
    anchor = BBox(**context["selectionBox"]) if isinstance(context.get("selectionBox"), dict) else None
    layout_ids = agent._lesson_block_ids(context)
    placement = {
        "section_ids": layout_ids[0] if layout_ids else None,
        "lesson_ids": layout_ids[1] if layout_ids else None,
    }
    elements = agent.db.get_elements(pid)
    if args.get("nodes") or args.get("edges"):
        diagram = build_branch_flowchart(
            args.get("nodes", []), args.get("edges", []), elements, pid, anchor, **placement,
        )
    else:
        labels = [" ".join(label.split()) for label in args.get("labels", [])]
        if not 2 <= len(labels) <= 12 or any(not label or len(label) > 64 for label in labels):
            return {"ok": False, "error": "Cần từ 2 đến 12 nhãn, mỗi nhãn có tối đa 64 ký tự."}
        diagram = build_flowchart(labels, elements, pid, anchor, **placement)
    batch = agent.db.apply_batch_atomic(
        agent.session_id, pid, [{"op": "add", "element": el.model_dump()} for el in diagram],
        label="Thêm sơ đồ quy trình",
    )
    ack = await broadcast_board_render_events(
        agent.hub, agent.broadcast, batch["events"], run_id=context.get("_run_id"), client_id=context.get("clientId"),
    )
    return {
        "ok": True, "elementIds": [event["element"]["id"] for event in batch["events"]],
        "nodes": [
            {"id": node.id, "label": node.content, **({"key": node.meta["nodeKey"]} if "nodeKey" in node.meta else {})}
            for node in diagram if node.type == "shape"
        ], **ack,
    }


async def add_mermaid_diagram(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    pid = call.page_id
    source = str(args["source"]).strip()
    if not MERMAID_HEADER.match(source) or len(source) > 8000 or "%%{" in source:
        return {"ok": False, "error": "Use raw Mermaid with a supported diagram header, up to 8,000 characters, without Markdown fences or directives."}
    width, height = 620, 340
    anchor = BBox(**context["selectionBox"]) if isinstance(context.get("selectionBox"), dict) else None
    x, y = agent._place_board_block(agent.db.get_elements(pid), width, height, context, anchor)
    saved = agent.db.add_element(agent.session_id, pid, ElementCreate(
        pageId=pid, type="graph", author="agent", x=x, y=y, width=width, height=height, content=source,
        meta={"title": str(args["title"]).strip()[:120] or "Sơ đồ Mermaid", "mermaid": source},
    ))
    ack = await agent._broadcast_element_and_wait("element_added", saved, tool_name=name, context=context)
    return {"ok": True, "elementId": saved.id, **ack}


async def add_shape(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    pid = call.page_id
    shape_type = str(args.get("shapeType") or "rect")
    w = float(args.get("width") or 180.0)
    h = float(args.get("height") or 100.0)
    if context.get("_layout_step"):
        px, py = agent._place_board_block(agent.db.get_elements(pid), w, h, context)
    elif args.get("x") is not None and args.get("y") is not None:
        px, py = float(args["x"]), float(args["y"])
    else:
        existing = agent.db.get_elements(pid)
        anchor = BBox(**context["selectionBox"]) if isinstance(context.get("selectionBox"), dict) else None
        px, py = find_free_spot(existing, w, h, anchor=anchor, protect_documents=True)
    await agent._glide_pointer(px, py, "AI đang vẽ sơ đồ…", page_id=pid)
    el = ElementCreate(
        pageId=pid,
        type="shape",
        shapeType=shape_type,
        author="agent",
        x=px,
        y=py,
        width=w,
        height=h,
        content=str(args.get("content") or ""),
        style=ElementStyle(
            strokeColor=str(args.get("strokeColor") or "#2563eb"),
            fillColor=str(args.get("fillColor") or "rgba(37, 99, 235, 0.08)"),
            strokeWidth=2.0,
            rounded=(shape_type == "rect"),
        ),
    )
    saved = agent.db.add_element(agent.session_id, pid, el)
    ack = await agent._broadcast_element_and_wait(
        "element_added",
        saved,
        tool_name=name,
        context=context,
    )
    return {"ok": True, "elementId": saved.id, "x": px, "y": py, **ack}


async def highlight_region(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    pid = call.page_id
    hx, hy = float(args["x"]), float(args["y"])
    hw, hh = float(args["width"]), float(args["height"])
    await agent._glide_pointer(hx, hy, "AI đang đánh dấu…", page_id=pid)
    el = ElementCreate(
        pageId=pid,
        type="shape",
        shapeType="rect",
        author="agent",
        x=hx,
        y=hy,
        width=hw,
        height=hh,
        style=ElementStyle(
            strokeColor="#ea580c",
            fillColor="rgba(251, 146, 60, 0.22)",
            strokeWidth=2.0,
            opacity=0.9,
            rounded=True,
        ),
        meta={"isHighlightBox": True},
    )
    saved = agent.db.add_element(agent.session_id, pid, el)
    ack = await agent._broadcast_element_and_wait("element_added", saved, tool_name=name, context=context)
    return {"ok": True, "elementId": saved.id, **ack}


HANDLERS = {
    "add_formula": add_text_block,
    "add_text": add_text_block,
    "add_sticky": add_text_block,
    "annotate_selection": annotate_selection,
    "add_arrow": add_arrow,
    "add_flowchart": add_flowchart,
    "add_mermaid_diagram": add_mermaid_diagram,
    "add_shape": add_shape,
    "highlight_region": highlight_region,
}
