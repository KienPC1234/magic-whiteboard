"""Local Stdio MCP Server bridging Antigravity CLI <-> AI Learning Whiteboard.

Run via:
    uv run python -m whiteboard.mcp_server
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

BASE_URL = os.environ.get("WHITEBOARD_URL", "http://127.0.0.1:8765")
mcp = MCPServer("ai-learning-whiteboard")


def _get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as client:
        r = client.get(path, params=params)
        r.raise_for_status()
        return r.json()


def _post(path: str, payload: dict[str, Any] | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as client:
        r = client.post(path, json=payload, params=params)
        r.raise_for_status()
        return r.json()


@mcp.tool()
def whiteboard_get_state(session_id: str | None = None, page_id: str | None = None) -> str:
    """Read the full current whiteboard state (session, pages, elements, questions, documents)."""
    params = {k: v for k, v in {"session_id": session_id, "page_id": page_id}.items() if v}
    _post("/api/agent/heartbeat", params={"status": "processing"})
    return json.dumps(_get("/api/state", params), ensure_ascii=False)


@mcp.tool()
def whiteboard_get_selection(session_id: str | None = None) -> str:
    """Read the student's current selection, bounding box, elements inside, and recommended free spot."""
    params = {"session_id": session_id} if session_id else None
    return json.dumps(_get("/api/selection", params), ensure_ascii=False)


@mcp.tool()
def whiteboard_get_pending_questions(session_id: str | None = None) -> str:
    """List pending Ask AI questions submitted from the whiteboard queue."""
    params: dict[str, Any] = {"status": "pending"}
    if session_id:
        params["session_id"] = session_id
    return json.dumps(_get("/api/questions", params), ensure_ascii=False)


@mcp.tool()
def whiteboard_get_recent_changes(limit: int = 30, since_id: int = 0) -> str:
    """Read recent student and agent events from the whiteboard timeline."""
    return json.dumps(_get("/api/changes", {"limit": limit, "since_id": since_id}), ensure_ascii=False)


@mcp.tool()
def whiteboard_get_screenshot(
    session_id: str | None = None,
    page_id: str | None = None,
    region_json: str | None = None,
) -> str:
    """Capture a PNG screenshot of the current board or region (Playwright if installed, Pillow fallback)."""
    payload = {k: v for k, v in {"sessionId": session_id, "pageId": page_id}.items() if v}
    if region_json:
        payload["region"] = json.loads(region_json)
    return json.dumps(_post("/api/screenshot", payload), ensure_ascii=False)


@mcp.tool()
def whiteboard_add_text(
    content: str,
    x: float = 120.0,
    y: float = 120.0,
    color: str = "#2563eb",
    font_size: float = 18.0,
    width: float | None = None,
    height: float | None = None,
    auto_place_near_bbox_json: str | None = None,
) -> str:
    """Add teacher explanation text to the active whiteboard page."""
    el: dict[str, Any] = {
        "type": "text",
        "author": "agent",
        "x": x,
        "y": y,
        "content": content,
        "style": {"strokeColor": color, "fontSize": font_size},
    }
    if width is not None:
        el["width"] = width
    if height is not None:
        el["height"] = height
    action: dict[str, Any] = {
        "op": "add",
        "author": "agent",
        "element": el,
    }
    if auto_place_near_bbox_json:
        action["autoPlaceNear"] = json.loads(auto_place_near_bbox_json)
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "add_text", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_add_formula(
    latex: str,
    x: float = 120.0,
    y: float = 180.0,
    color: str = "#7c3aed",
    font_size: float = 20.0,
    width: float | None = None,
    height: float | None = None,
    auto_place_near_bbox_json: str | None = None,
) -> str:
    """Add a rendered KaTeX math formula object (storing both mathSource and display)."""
    el: dict[str, Any] = {
        "type": "formula",
        "author": "agent",
        "x": x,
        "y": y,
        "content": latex,
        "mathSource": latex,
        "style": {"strokeColor": color, "fontSize": font_size},
    }
    if width is not None:
        el["width"] = width
    if height is not None:
        el["height"] = height
    action: dict[str, Any] = {
        "op": "add",
        "author": "agent",
        "element": el,
    }
    if auto_place_near_bbox_json:
        action["autoPlaceNear"] = json.loads(auto_place_near_bbox_json)
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "add_formula", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_update_element(element_id: str, patch_json: str) -> str:
    """Update an existing whiteboard element by ID without crafting a full batch."""
    action = {"op": "update", "id": element_id, "author": "agent", "patch": json.loads(patch_json)}
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "update_element", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_delete_element(element_id: str) -> str:
    """Delete a whiteboard element by ID as an undoable agent transaction."""
    action = {"op": "delete", "id": element_id, "author": "agent"}
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "delete_element", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_clear_page(session_id: str | None = None, page_id: str | None = None) -> str:
    """Remove all non-locked elements from the active page as a single undoable transaction."""
    state = _get("/api/elements", {k: v for k, v in {"session_id": session_id, "page_id": page_id}.items() if v})
    actions = [
        {"op": "delete", "id": el["id"], "author": "agent"}
        for el in state.get("elements", [])
        if not el.get("locked")
    ]
    if not actions:
        return json.dumps({"ok": True, "deleted": 0}, ensure_ascii=False)
    payload: dict[str, Any] = {"author": "agent", "label": "clear_page", "actions": actions}
    if session_id:
        payload["sessionId"] = session_id
    if page_id:
        payload["pageId"] = page_id
    return json.dumps(_post("/api/batch", payload), ensure_ascii=False)


@mcp.tool()
def whiteboard_add_arrow(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: str = "#2563eb",
    dashed: bool = False,
) -> str:
    """Draw a directional arrow connecting two points/concepts on the board."""
    action = {
        "op": "add",
        "author": "agent",
        "element": {
            "type": "arrow",
            "author": "agent",
            "points": [[x1, y1], [x2, y2]],
            "style": {"strokeColor": color, "strokeWidth": 2.4, "dashed": dashed},
        },
    }
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "add_arrow", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_highlight(x: float, y: float, width: float, height: float) -> str:
    """Add a translucent orange highlight box around a step or expression."""
    action = {"op": "highlight", "author": "agent", "x": x, "y": y, "width": width, "height": height}
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "highlight", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_get_registry() -> str:
    """List reusable interactive simulations, parameters, templateUrl, and lessons from registry.json."""
    return json.dumps(_get("/engine/core/registry.json"), ensure_ascii=False)


@mcp.tool()
def whiteboard_add_simulation(
    title: str,
    url: str,
    x: float = 120.0,
    y: float = 120.0,
    width: float = 780.0,
    height: float = 520.0,
) -> str:
    """Embed an interactive simulation HTML (e.g. /simulations/derivative-tangent.html) onto the board."""
    action = {
        "op": "add",
        "author": "agent",
        "element": {
            "type": "simulation",
            "author": "agent",
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "content": url,
            "meta": {"title": title},
        },
    }
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "add_simulation", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_apply_batch(actions_json: str, label: str = "Agent lesson step") -> str:
    """Apply a grouped transactional batch of whiteboard actions (undoable as one group without affecting student work)."""
    actions = json.loads(actions_json)
    return json.dumps(_post("/api/batch", {"author": "agent", "label": label, "actions": actions}), ensure_ascii=False)


@mcp.tool()
def whiteboard_answer_question(question_id: str, response: str) -> str:
    """Mark a queued Ask AI question as answered with the teacher's summary response."""
    with httpx.Client(base_url=BASE_URL, timeout=15.0) as client:
        r = client.patch(f"/api/questions/{question_id}", json={"status": "answered", "agentResponse": response})
        r.raise_for_status()
        return json.dumps(r.json(), ensure_ascii=False)


@mcp.tool()
def whiteboard_focus_region(x: float, y: float, width: float, height: float) -> str:
    """Request the browser viewport to focus on a region (honored when Follow Teacher is enabled)."""
    action = {"op": "focus", "x": x, "y": y, "width": width, "height": height}
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "focus_region", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_undo_agent_action() -> str:
    """Undo the most recent agent action transaction while leaving all student work intact."""
    return json.dumps(_post("/api/undo", params={"author": "agent"}), ensure_ascii=False)


@mcp.tool()
def whiteboard_export_pdf(mode: str = "current") -> str:
    """Export the whiteboard (current | all | teacher_only) to a PDF file."""
    return json.dumps(_post("/api/export/pdf", {"mode": mode}), ensure_ascii=False)


# ------------------------------------------------------------------
# Synchronized Lecture Script MCP Tools (12 tools)
# ------------------------------------------------------------------
@mcp.tool()
def lecture_create(title: str, subject: str = "Toán học", summary: str = "", session_id: str | None = None, page_id: str | None = None) -> str:
    """Create a new synchronized Lecture Script attached to the active whiteboard page."""
    payload = {k: v for k, v in {"title": title, "subject": subject, "summary": summary, "sessionId": session_id, "pageId": page_id}.items() if v is not None}
    return json.dumps(_post("/api/lectures", payload), ensure_ascii=False)


@mcp.tool()
def lecture_add_step(
    lecture_id: str,
    title: str,
    narration: str,
    step_id: str | None = None,
    formulas_json: str = "[]",
    element_ids_json: str = "[]",
    highlight_ids_json: str = "[]",
    simulation_actions_json: str = "[]",
    thinking_question: str | None = None,
) -> str:
    """Append a structured Teaching Step to a Lecture Script, linked to whiteboard elements."""
    payload: dict[str, Any] = {
        "title": title,
        "narration": narration,
        "formulas": json.loads(formulas_json),
        "elementIds": json.loads(element_ids_json),
        "highlightIds": json.loads(highlight_ids_json),
        "simulationActions": json.loads(simulation_actions_json),
    }
    if step_id:
        payload["stepId"] = step_id
    if thinking_question:
        payload["thinkingQuestion"] = thinking_question
    return json.dumps(_post(f"/api/lectures/{lecture_id}/steps", payload), ensure_ascii=False)


@mcp.tool()
def lecture_update_step(lecture_id: str, step_id: str, patch_json: str) -> str:
    """Update fields (title, narration, formulas, elementIds, highlightIds, status, etc.) of a Teaching Step."""
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as client:
        r = client.patch(f"/api/lectures/{lecture_id}/steps/{step_id}", json=json.loads(patch_json))
        r.raise_for_status()
        return json.dumps(r.json(), ensure_ascii=False)


@mcp.tool()
def lecture_get_current_step(lecture_id: str) -> str:
    """Get the Teaching Step the student is currently reading."""
    data = _get(f"/api/lectures/{lecture_id}")
    cur_id = data["lecture"].get("currentStepId")
    step = next((s for s in data["steps"] if s["stepId"] == cur_id), data["steps"][0] if data["steps"] else None)
    return json.dumps({"lectureId": lecture_id, "currentStepId": cur_id, "step": step}, ensure_ascii=False)


@mcp.tool()
def lecture_get_selection(lecture_id: str) -> str:
    """Get the last text passage selected by the student inside the Lecture Script."""
    data = _get(f"/api/lectures/{lecture_id}")
    return json.dumps({"lectureId": lecture_id, "lastSelection": data["lecture"].get("lastSelection")}, ensure_ascii=False)


@mcp.tool()
def lecture_get_reading_position(lecture_id: str) -> str:
    """Get the student's saved reading position (currentStepId, readingMode, scrollY)."""
    lec = _get(f"/api/lectures/{lecture_id}")["lecture"]
    return json.dumps(
        {
            "lectureId": lecture_id,
            "currentStepId": lec.get("currentStepId"),
            "readingMode": lec.get("readingMode"),
            "scrollY": lec.get("scrollY"),
        },
        ensure_ascii=False,
    )


@mcp.tool()
def lecture_get_confusing_sections(lecture_id: str) -> str:
    """Return steps marked confusing, bookmarked, or highlighted by the student."""
    return json.dumps(_get(f"/api/lectures/{lecture_id}/confusing"), ensure_ascii=False)


@mcp.tool()
def lecture_link_elements(lecture_id: str, step_id: str, element_ids_json: str) -> str:
    """Link whiteboard element IDs to a Teaching Step for two-way synchronization."""
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as client:
        r = client.patch(f"/api/lectures/{lecture_id}/steps/{step_id}", json={"elementIds": json.loads(element_ids_json)})
        r.raise_for_status()
        return json.dumps(r.json(), ensure_ascii=False)


@mcp.tool()
def lecture_highlight(lecture_id: str, step_id: str, highlight_ids_json: str) -> str:
    """Set which whiteboard element IDs are highlighted when viewing a Teaching Step."""
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as client:
        r = client.patch(f"/api/lectures/{lecture_id}/steps/{step_id}", json={"highlightIds": json.loads(highlight_ids_json)})
        r.raise_for_status()
        return json.dumps(r.json(), ensure_ascii=False)


@mcp.tool()
def lecture_add_explanation(lecture_id: str, step_id: str, content: str, level: str = "detailed", title: str = "") -> str:
    """Append a progressive explanation layer (intuition|basic|detailed|proof|application|advanced) without overwriting previous text."""
    payload = {"level": level, "title": title, "content": content, "author": "agent"}
    return json.dumps(_post(f"/api/lectures/{lecture_id}/steps/{step_id}/explanations", payload), ensure_ascii=False)


@mcp.tool()
def lecture_get_state(session_id: str | None = None, page_id: str | None = None) -> str:
    """Get the active Lecture Script and all its Teaching Steps for the current whiteboard page."""
    params = {k: v for k, v in {"session_id": session_id, "page_id": page_id}.items() if v}
    return json.dumps(_get("/api/lectures/active", params), ensure_ascii=False)


@mcp.tool()
def lecture_export(lecture_id: str, format: str = "pdf") -> str:
    """Export a full Lecture Script (pdf | html | markdown) to a study document."""
    return json.dumps(_post(f"/api/lectures/{lecture_id}/export", {"format": format}), ensure_ascii=False)


# ------------------------------------------------------------------
# Classroom Agent Activity & Status MCP Tools
# ------------------------------------------------------------------
@mcp.tool()
def classroom_set_status(status: str, message: str = "", session_id: str | None = None) -> str:
    """Publish honest real-time agent activity status to the classroom web UI."""
    payload = {"status": status, "message": message, "sessionId": session_id}
    return json.dumps(_post("/api/classroom/status", payload), ensure_ascii=False)


@mcp.tool()
def classroom_start_task(task_id: str, status: str, message: str, target: str = "whiteboard", session_id: str | None = None) -> str:
    """Announce the start of a real task (e.g. CALCULATING, GENERATING_VISUAL, CREATING_SIMULATION)."""
    payload = {"sessionId": session_id, "status": status, "message": message, "task": {"id": task_id, "target": target, "state": "active"}}
    return json.dumps(_post("/api/classroom/status", payload), ensure_ascii=False)


@mcp.tool()
def classroom_complete_task(task_id: str, message: str = "Đã hoàn thành.", session_id: str | None = None) -> str:
    """Mark an announced task as completed."""
    payload = {"sessionId": session_id, "status": "COMPLETED", "message": message, "task": {"id": task_id, "state": "done"}}
    return json.dumps(_post("/api/classroom/status", payload), ensure_ascii=False)


@mcp.tool()
def classroom_fail_task(task_id: str, message: str = "Đã xảy ra lỗi.", session_id: str | None = None) -> str:
    """Mark an announced task as failed with an honest error message."""
    payload = {"sessionId": session_id, "status": "ERROR", "message": message, "task": {"id": task_id, "state": "error"}}
    return json.dumps(_post("/api/classroom/status", payload), ensure_ascii=False)


@mcp.tool()
def classroom_prepare_visual(element_id: str, label: str = "Đang dựng đồ thị…", bbox_json: str | None = None, session_id: str | None = None) -> str:
    """Show a non-blocking skeleton placeholder on the whiteboard before rendering a graph or simulation."""
    payload: dict[str, Any] = {"action": "prepare", "elementId": element_id, "label": label, "sessionId": session_id}
    if bbox_json:
        payload["bbox"] = json.loads(bbox_json)
    return json.dumps(_post("/api/classroom/visual-placeholder", payload), ensure_ascii=False)


@mcp.tool()
def classroom_finish_visual(element_id: str, session_id: str | None = None) -> str:
    """Remove the skeleton placeholder once the real visual/simulation element is rendered."""
    payload = {"action": "finish", "elementId": element_id, "sessionId": session_id}
    return json.dumps(_post("/api/classroom/visual-placeholder", payload), ensure_ascii=False)


@mcp.tool()
def whiteboard_add_plot(
    title: str,
    x_json: str,
    series_json: str,
    kind: str = "line",
    x_label: str = "x",
    y_label: str = "y",
    note: str = "",
    session_id: str | None = None,
    page_id: str | None = None,
) -> str:
    """Insert an interactive native Recharts plot on the board from JSON arrays (zero HTML/iframe)."""
    payload: dict[str, Any] = {
        "title": title,
        "kind": kind,
        "xKey": "x",
        "xLabel": x_label,
        "yLabel": y_label,
        "x": json.loads(x_json),
        "series": json.loads(series_json),
        "note": note,
        "sessionId": session_id,
        "pageId": page_id,
        "author": "agent",
    }
    return json.dumps(_post("/api/visuals/plot", payload), ensure_ascii=False)


@mcp.tool()
def whiteboard_move_pointer(
    x: float,
    y: float,
    label: str = "",
    visible: bool = True,
    page_id: str | None = None,
) -> str:
    """Move the teacher laser/pointer on the whiteboard to highlight a location."""
    payload: dict[str, Any] = {"x": x, "y": y, "label": label, "visible": visible}
    if page_id:
        payload["pageId"] = page_id
    return json.dumps(_post("/api/pointer", payload), ensure_ascii=False)


@mcp.tool()
def whiteboard_add_shape(
    shape_type: str = "rect",
    x: float = 120.0,
    y: float = 120.0,
    width: float = 180.0,
    height: float = 100.0,
    content: str = "",
    stroke_color: str = "#2563eb",
    fill_color: str = "rgba(37, 99, 235, 0.08)",
) -> str:
    """Add a geometric shape (rect, circle, ellipse) to the active whiteboard page."""
    el: dict[str, Any] = {
        "type": "shape",
        "shapeType": shape_type,
        "author": "agent",
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "content": content,
        "style": {"strokeColor": stroke_color, "fillColor": fill_color, "strokeWidth": 2.0, "rounded": shape_type == "rect"},
    }
    action = {"op": "add", "author": "agent", "element": el}
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "add_shape", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_add_sticky(
    content: str,
    x: float = 120.0,
    y: float = 120.0,
    fill_color: str = "#eff6ff",
    stroke_color: str = "#2563eb",
    width: float = 320.0,
    height: float = 120.0,
) -> str:
    """Add a colored sticky note (supports Markdown + KaTeX) to the active whiteboard page."""
    el: dict[str, Any] = {
        "type": "sticky",
        "author": "agent",
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "content": content,
        "style": {"strokeColor": stroke_color, "fillColor": fill_color, "strokeWidth": 2.0, "fontSize": 15.0},
    }
    action = {"op": "add", "author": "agent", "element": el}
    return json.dumps(_post("/api/batch", {"author": "agent", "label": "add_sticky", "actions": [action]}), ensure_ascii=False)


@mcp.tool()
def whiteboard_list_pages(session_id: str | None = None) -> str:
    """List pages in the active whiteboard session."""
    params = {"session_id": session_id} if session_id else None
    state = _get("/api/state", params)
    return json.dumps({"activePageId": state.get("activePageId"), "pages": state.get("pages", [])}, ensure_ascii=False)


@mcp.tool()
def whiteboard_create_page(
    session_id: str | None = None,
    title: str | None = None,
    background: str = "grid",
    activate: bool = True,
) -> str:
    """Create a new whiteboard page in the session and optionally activate it."""
    sid = session_id or _get("/api/state")["session"]["id"]
    payload: dict[str, Any] = {"background": background, "activate": activate}
    if title:
        payload["title"] = title
    return json.dumps(_post(f"/api/sessions/{sid}/pages", payload), ensure_ascii=False)


@mcp.tool()
def memory_get(filename: str | None = None) -> str:
    """Read learning memory markdown files from memory/ (or a single file by name)."""
    data = _get("/api/memory")
    items = data.get("items", [])
    if filename:
        match = next((it for it in items if it.get("filename") == filename), None)
        if not match:
            return json.dumps({"ok": False, "error": f"Memory file not found: {filename}"}, ensure_ascii=False)
        return json.dumps({"ok": True, "item": match}, ensure_ascii=False)
    return json.dumps(data, ensure_ascii=False)


@mcp.tool()
def memory_update(filename: str, content: str) -> str:
    """Update a learning memory markdown file in memory/."""
    with httpx.Client(base_url=BASE_URL, timeout=20.0) as client:
        r = client.put(f"/api/memory/{filename}", json={"content": content})
        r.raise_for_status()
        return json.dumps(r.json(), ensure_ascii=False)


@mcp.tool()
async def verify_math_python(code: str, purpose: str = "") -> str:
    """Run safe Python (sympy/numpy/scipy/mpmath/pint) in an isolated sandbox to verify math/physics calculations."""
    from .math_sandbox import run_math_sandbox

    res = await run_math_sandbox(code)
    if purpose:
        res["purpose"] = purpose
    return json.dumps(res, ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()
