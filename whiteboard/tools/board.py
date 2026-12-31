"""Board inspection, page navigation, and edit handlers."""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any

from whiteboard.agent.render_wait import broadcast_board_render_events
from whiteboard.board_reflow import (
    ExplicitBoardLayout,
    apply_board_reflow,
    plan_explicit_board_layout,
)
from whiteboard.layout import element_bbox, elements_in_bbox, find_free_spot
from whiteboard.models import BBox, ElementStyle, TeacherPointer
from whiteboard.replay import restored_board_events
from whiteboard.screenshot import render_elements_fallback_png

if TYPE_CHECKING:
    from .executor import ToolCall


async def apply_board_layout(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    pid = call.page_id
    if not any(page.id == pid for page in agent.db.list_pages(agent.session_id)):
        return {"ok": False, "error": "The page is not part of this board."}
    layout = ExplicitBoardLayout.model_validate(args)
    actions = plan_explicit_board_layout(agent.db.get_elements(pid), pid, layout)
    if not actions:
        return {"ok": True, "changed": 0, "pageId": pid}
    batch = agent.db.apply_batch_atomic(agent.session_id, pid, actions, label="Thiết kế lại bố cục")
    ack = await broadcast_board_render_events(
        agent.hub, agent.broadcast, batch["events"], run_id=context.get("_run_id"),
        client_id=context.get("clientId"),
    )
    if layout.focus and layout.focus.width and layout.focus.height:
        await agent.broadcast({"type": "focus_region", "pageId": pid, "reading": True, "persist": True,
                              "bbox": layout.focus.model_dump()})
    return {"ok": True, "changed": len(actions), "transactionId": batch["transactionId"],
            "elementIds": [event["element"]["id"] for event in batch["events"]], **ack}


async def reflow_board(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    context = call.turn
    pid = call.page_id
    events, focus = apply_board_reflow(agent.db, agent.session_id, pid, 1220, {}, context.get("currentStepId"))
    for event in events:
        await agent.broadcast(event)
    if focus:
        await agent.broadcast({"type": "focus_region", "pageId": pid, "bbox": focus.model_dump(), "reading": True})
    return {"ok": True, "changed": len(events), "pageId": pid}


async def get_board_state(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    pid = call.page_id
    limit = max(1, min(40, int(args.get("limit") or 16)))
    selected = set(context.get("selectedIds") or ())
    elements = [el for el in agent.db.get_elements(pid) if not el.hidden]
    if args.get("kind"):
        elements = [el for el in elements if el.type == args["kind"]]
    elements.sort(key=lambda el: (el.id in selected, el.updatedAt), reverse=True)
    return {
        "pageId": pid,
        "count": len(elements),
        "truncated": len(elements) > limit,
        "elements": [
            {
                "id": el.id, "type": el.type, "x": round(el.x), "y": round(el.y),
                "width": round(el.width), "height": round(el.height),
                "author": el.author, "locked": el.locked, "revision": el.revision,
                **({"links": el.relatedElementIds[:8]} if el.relatedElementIds else {}),
                "content": str(el.mathSource or el.meta.get("title") or el.content)[:140],
                **({"simKey": el.meta.get("simKey")} if el.type == "simulation" else {}),
            }
            for el in elements[:limit]
        ],
    }


async def inspect_board_visual(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    pid = call.page_id
    elements = agent.db.get_elements(pid)
    region_box: BBox | None = None
    if all(k in args and args[k] is not None for k in ("x", "y", "width", "height")):
        region_box = BBox(
            x=float(args["x"]),
            y=float(args["y"]),
            width=max(float(args["width"]), 20.0),
            height=max(float(args["height"]), 20.0),
        )
    elif isinstance(context.get("selectionBox"), dict):
        sb = context["selectionBox"]
        region_box = BBox(
            x=float(sb["x"]),
            y=float(sb["y"]),
            width=max(float(sb["width"]), 20.0),
            height=max(float(sb["height"]), 20.0),
        )
    scoped = elements_in_bbox(elements, region_box, margin=12.0) if region_box else elements
    visual: dict[str, str] = {}
    if context.get("_agentSupportsVision"):
        def render_image() -> str:
            with TemporaryDirectory(prefix="whiteboard-vision-") as directory:
                path = render_elements_fallback_png(
                    elements, region_box, width=960, height=540, output_path=Path(directory) / "region.png"
                )
                return base64.b64encode(path.read_bytes()).decode("ascii")

        b64 = await asyncio.to_thread(render_image)
        visual["_visionImageDataUrl"] = f"data:image/png;base64,{b64}"
    else:
        visual["imageNote"] = "Model này nhận dữ liệu chữ của bảng. Ảnh chỉ dùng với model hỗ trợ ảnh."
    pdf_text = ""
    pages = agent.db.list_pages(agent.session_id)
    cur_page = next((p for p in pages if p.id == pid), None)
    if cur_page and cur_page.documentId:
        doc = agent.db.get_document(cur_page.documentId)
        if doc and doc.get("extractedText") and cur_page.documentPage:
            idx = cur_page.documentPage - 1
            if 0 <= idx < len(doc["extractedText"]):
                pdf_text = str(doc["extractedText"][idx])[:1500]
    return {
        "ok": True,
        "pageId": pid,
        "region": region_box.model_dump() if region_box else None,
        "elementCount": len(scoped),
        "strokeCount": sum(1 for e in scoped if e.type in ("stroke", "highlight")),
        "elements": [
            {
                "id": e.id,
                "type": e.type,
                "x": round(e.x, 1),
                "y": round(e.y, 1),
                "content": (e.mathSource or e.content)[:220],
            }
            for e in scoped[:30]
        ],
        "pdfPageText": pdf_text,
        **visual,
    }


async def edit_element(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    pid = call.page_id
    eid = str(args.get("elementId") or "")
    items = agent.db.get_visible_elements_by_ids(agent.session_id, [eid], pid)
    if not items:
        return {"ok": False, "error": f"Element not found: {eid}"}
    existing_el = items[0]
    if existing_el.locked or existing_el.type == "pdf_page" or (
        existing_el.author != "agent" and not (
            context.get("_allow_student_element_edit") and eid in (context.get("selectedIds") or [])
        )
    ):
        return {"ok": False, "error": "Chọn đúng khối cần sửa và yêu cầu thao tác trực tiếp. Khối đã khóa và trang PDF được giữ nguyên."}
    revision = args.get("expectedRevision", existing_el.revision)
    if revision != existing_el.revision:
        return {"ok": False, "error": "Khối vừa thay đổi. Đọc lại trạng thái bảng trước khi thử lại."}
    if name == "delete_element":
        batch = agent.db.apply_batch_atomic(agent.session_id, pid, [
            {"op": "delete", "id": eid, "expectedRevision": revision},
        ], label="Xóa khối")
        for event in batch["events"]:
            await agent.broadcast(event)
        return {"ok": True, "elementId": eid, "persisted": True}

    patch = {key: args[key] for key in ("content", "mathSource", "x", "y", "width", "height") if key in args}
    style = {key: args[key] for key in ("strokeColor", "fillColor", "strokeWidth", "fontSize", "dashed") if key in args}
    if style:
        updated_style = ElementStyle.model_validate({**existing_el.style.model_dump(), **style})
        if updated_style != existing_el.style:
            patch["style"] = style
    if existing_el.type == "formula" and "content" in patch and "mathSource" not in patch:
        patch["mathSource"] = patch["content"]
    if existing_el.type == "text" and "height" in patch and not existing_el.meta.get("explicitTextHeight"):
        patch["meta"] = {"explicitTextHeight": True}
    if existing_el.points and {"x", "y", "width", "height"} & patch.keys():
        bounds = element_bbox(existing_el)
        if existing_el.relatedElementIds and existing_el.type == "arrow":
            return {"ok": False, "error": "Mũi tên này đi theo hai khối. Hãy di chuyển các khối để đổi vị trí."}
        x, y = patch.get("x", bounds.x), patch.get("y", bounds.y)
        sx = patch.get("width", bounds.width) / bounds.width
        sy = patch.get("height", bounds.height) / bounds.height
        patch["points"] = [[x + (px - bounds.x) * sx, y + (py - bounds.y) * sy] for px, py in existing_el.points]
    patch = {key: value for key, value in patch.items() if getattr(existing_el, key) != value}
    if not patch:
        return {"ok": True, "elementId": eid, "changed": False, "revision": revision}
    batch = agent.db.apply_batch_atomic(agent.session_id, pid, [
        {"op": "update", "id": eid, "patch": patch, "expectedRevision": revision},
    ], label="Chỉnh sửa khối")
    ack = await broadcast_board_render_events(
        agent.hub, agent.broadcast, batch["events"], run_id=context.get("_run_id"), client_id=context.get("clientId"),
    )
    return {"ok": True, "elementId": eid, "changed": True,
            "revision": batch["results"][0]["element"]["revision"], **ack}


async def answer_question(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    return await agent._answer_question(str(args.get("questionId") or ""), str(args.get("response") or ""))


async def get_selection(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    context = call.turn
    sess = call.session
    pid = call.page_id
    elements = agent.db.get_elements(pid)
    selection_ids = context.get("selectedIds", sess.selectionIds)
    raw_box = context.get("selectionBox", sess.selectionBox)
    box = BBox(**raw_box) if isinstance(raw_box, dict) else raw_box
    selected = [e for e in elements if e.id in set(selection_ids) and not e.hidden]
    if box and not selected:
        selected = elements_in_bbox(elements, box, margin=10.0)
    anchor = box or (element_bbox(selected[0]) if selected else None)
    return {
        "pageId": pid,
        "selectionIds": selection_ids,
        "selectionBox": box.model_dump() if box else None,
        "selectedElements": [
            {"id": e.id, "type": e.type, "x": e.x, "y": e.y, "content": (e.mathSource or e.content)[:220]}
            for e in selected[:20]
        ],
        "freeSpotRight": find_free_spot(elements, 280, 120, anchor=anchor, protect_documents=True),
    }


async def get_pending_questions(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    qs = agent.db.list_questions(agent.session_id, status="pending")
    return {"count": len(qs), "questions": [q.model_dump() for q in qs[:20]]}


async def focus_region(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    pid = call.page_id
    bbox = {
        "x": float(args["x"]),
        "y": float(args["y"]),
        "width": float(args["width"]),
        "height": float(args["height"]),
    }
    await agent.broadcast({"type": "focus_region", "pageId": pid, "bbox": bbox})
    return {"ok": True, "bbox": bbox}


async def move_pointer(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    pid = call.page_id
    ptr = TeacherPointer(
        x=float(args["x"]),
        y=float(args["y"]),
        label=str(args.get("label") or ""),
        visible=bool(args.get("visible", True)),
        pageId=pid,
    )
    await agent.broadcast({"type": "teacher_pointer", "pointer": ptr.model_dump()})
    return {"ok": True, "pointer": ptr.model_dump()}


async def undo_agent_action(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    pid = call.page_id
    res = agent.db.undo_last(agent.session_id, author="agent", page_id=pid)
    if not res:
        return {"ok": False, "message": "Không còn thao tác AI để hoàn tác"}
    for event in restored_board_events(agent.db, agent.session_id, res, "undo"):
        await agent.broadcast(event)
    return {"ok": True, **res}


async def list_pages(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    sess = call.session
    pages = agent.db.list_pages(agent.session_id)
    return {"activePageId": sess.activePageId, "pages": [p.model_dump() for p in pages]}


async def create_page(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    activate = bool(args.get("activate", True))
    page = agent.db.create_page(
        agent.session_id,
        title=args.get("title"),
        background=str(args.get("background") or "grid"),
        activate=activate,
    )
    await agent.broadcast({"type": "page_created", "page": page.model_dump(), "activate": activate})
    return {"ok": True, "page": page.model_dump(), "activated": activate}


async def update_page(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    page = agent.db.update_page(
        str(args["pageId"]), session_id=agent.session_id,
        title=args.get("title"), background=args.get("background"),
    )
    await agent.broadcast({"type": "page_updated", "page": page.model_dump()})
    return {"ok": True, "page": page.model_dump()}


async def request_page_deletion(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    pages = agent.db.list_pages(agent.session_id)
    page = next((page for page in pages if page.id == args["pageId"]), None)
    if page is None:
        return {"ok": False, "error": "Không tìm thấy trang trong bài học hiện tại."}
    if len(pages) == 1:
        return {"ok": False, "error": "Bài học cần giữ ít nhất một trang."}
    client_id = context.get("clientId")
    if not client_id:
        return {"ok": False, "error": "Mở menu trang trên bảng để xác nhận xóa."}
    await agent.broadcast({"type": "page_deletion_requested", "clientId": client_id, "page": page.model_dump()})
    return {"ok": True, "status": "awaiting_confirmation", "page": page.model_dump()}


HANDLERS = {
    "apply_board_layout": apply_board_layout,
    "reflow_board": reflow_board,
    "get_board_state": get_board_state,
    "inspect_board_visual": inspect_board_visual,
    "update_element": edit_element,
    "delete_element": edit_element,
    "answer_question": answer_question,
    "get_selection": get_selection,
    "get_pending_questions": get_pending_questions,
    "focus_region": focus_region,
    "move_pointer": move_pointer,
    "undo_agent_action": undo_agent_action,
    "list_pages": list_pages,
    "create_page": create_page,
    "update_page": update_page,
    "request_page_deletion": request_page_deletion,
}
