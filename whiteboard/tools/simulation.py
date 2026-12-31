"""Simulation, chart, and scientific figure handlers."""

from __future__ import annotations

import asyncio
import math
from typing import TYPE_CHECKING, Any

from whiteboard.db import UPLOADS_DIR
from whiteboard.figure_renderer import render_python_figure
from whiteboard.models import BBox, ElementCreate, ElementPatch, ElementStyle, new_id
from whiteboard.registry import find_simulation_entry, load_simulation_registry

if TYPE_CHECKING:
    from .executor import ToolCall


async def add_plot(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    pid = call.page_id
    x_vals = list(args.get("x") or [])
    series_in = list(args.get("series") or [])
    keys = [f"y{i + 1}" for i in range(len(series_in))]
    rows: list[dict[str, Any]] = []
    for idx, xv in enumerate(x_vals):
        row: dict[str, Any] = {"x": xv}
        for s_idx, s in enumerate(series_in):
            vals = s.get("values") or []
            raw_v = vals[idx] if idx < len(vals) else None
            if isinstance(raw_v, (int, float)) and not math.isfinite(raw_v):
                row[keys[s_idx]] = None
            else:
                row[keys[s_idx]] = raw_v
        rows.append(row)
    palette = ["#2563eb", "#ea580c", "#16a34a", "#7c3aed", "#dc2626"]
    plot_spec = {
        "title": str(args.get("title") or "Đồ thị"),
        "kind": "line",
        "xKey": "x",
        "xLabel": str(args.get("xLabel") or "x"),
        "yLabel": str(args.get("yLabel") or "y"),
        "note": str(args.get("note") or ""),
        "data": rows,
        "series": [
            {
                "key": keys[i],
                "label": str(s.get("label") or keys[i]),
                "color": str(s.get("color") or palette[i % len(palette)]),
                "strokeWidth": 2.4,
                "dashed": bool(s.get("dashed", False)),
            }
            for i, s in enumerate(series_in)
        ],
    }
    existing = agent.db.get_elements(pid)
    px, py = agent._place_board_block(existing, 600, 380, context)
    await agent._glide_pointer(px, py, "AI đang dựng đồ thị…", page_id=pid)
    el = ElementCreate(
        type="graph",
        author="agent",
        x=px,
        y=py,
        width=600,
        height=380,
        content=plot_spec["title"],
        meta={"title": plot_spec["title"], "plot": plot_spec},
        style=ElementStyle(strokeColor="#2563eb", fillColor="#ffffff", strokeWidth=1.5),
    )
    saved = agent.db.add_element(agent.session_id, pid, el)
    ack = await agent._broadcast_element_and_wait("element_added", saved, tool_name=name, context=context)
    return {"ok": True, "elementId": saved.id, **ack}


async def get_simulation_catalog(call: ToolCall) -> dict[str, Any]:
    args = call.args
    registry = load_simulation_registry()
    subj_filter = str(args.get("subject") or "").strip().lower()
    items = []
    for comp in registry.get("components") or []:
        if comp.get("catalog") == "legacy" and not args.get("includeLegacy"):
            continue
        subj = str(comp.get("subject") or ("Toán học" if str(comp.get("category", "")).startswith("math/") else "Vật lý"))
        if subj_filter and subj_filter not in subj.lower() and subj_filter not in str(comp.get("category", "")).lower():
            continue
        items.append(
            {
                "simKey": comp.get("id"),
                "widgetKey": comp.get("widgetKey"),
                "renderer": comp.get("renderer", "iframe"),
                "subject": subj,
                "title": comp.get("title"),
                "parameters": comp.get("parameters") or [],
                "parameterHelp": comp.get("parameterHelp") or {},
                "defaultParams": comp.get("defaultParams") or {},
                "goal": comp.get("goal") or "",
            }
        )
    return {"ok": True, "count": len(items), "simulations": items, "guide": registry.get("widgetGuide")}


async def add_simulation(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    pid = call.page_id
    sim_key = str(args.get("simKey") or "matter-physics").strip()
    entry = find_simulation_entry(sim_key)
    if not entry:
        return {
            "ok": False,
            "error": f"simKey không tồn tại trong registry: {sim_key}. Hãy gọi get_simulation_catalog để xem danh sách hợp lệ.",
        }
    renderer = str(entry.get("renderer") or "iframe")
    widget_key = str(entry.get("widgetKey") or entry.get("id") or sim_key)
    title = str(args.get("title") or entry.get("title") or sim_key)
    default_params = entry.get("defaultParams") if isinstance(entry.get("defaultParams"), dict) else {}
    override_params = args.get("params") if isinstance(args.get("params"), dict) else {}
    sim_params = {**default_params, **override_params}
    content_url = f"native://{widget_key}" if renderer == "native" else str(entry.get("url") or f"native://{widget_key}")
    existing = agent.db.get_elements(pid)
    px, py = agent._place_board_block(existing, 700, 440, context)
    await agent._glide_pointer(px, py, "AI đang chèn mô phỏng…", page_id=pid)
    el = ElementCreate(
        type="simulation",
        author="agent",
        x=px,
        y=py,
        width=700,
        height=440,
        content=content_url,
        meta={
            "title": title,
            "simKey": widget_key if renderer == "native" else str(entry.get("id") or sim_key),
            "registryId": entry.get("id"),
            "renderer": renderer,
            "simParams": sim_params,
        },
        style=ElementStyle(strokeColor="#2563eb", fillColor="#ffffff", strokeWidth=1.5),
    )
    saved = agent.db.add_element(agent.session_id, pid, el)
    ack = await agent._broadcast_element_and_wait(
        "element_added",
        saved,
        tool_name=name,
        context=context,
        timeout=2.5,
    )
    return {"ok": True, "elementId": saved.id, "simKey": entry.get("id"), "renderer": renderer, **ack}


async def set_simulation_params(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    sess = call.session
    pid = call.page_id
    element_id = str(args.get("elementId") or "")
    element = agent.db.get_element(element_id)
    if (not element or element.sessionId != sess.id or element.pageId != pid
            or element.type != "simulation" or element.hidden or element.locked):
        return {"ok": False, "error": "Không thấy mô phỏng này trên trang đang mở."}
    sim_key = str(element.meta.get("simKey") or element.content.removeprefix("native://"))
    entry = find_simulation_entry(str(element.meta.get("registryId") or sim_key))
    if not entry:
        entry = next(
            (candidate for candidate in load_simulation_registry()["components"] if candidate.get("url") == element.content),
            None,
        )
    if entry and not element.meta.get("simKey"):
        sim_key = str(entry.get("widgetKey") or entry["id"])
    if not entry:
        return {"ok": False, "error": "Mô phỏng chưa đăng ký tham số trong danh mục."}
    params = args.get("params")
    allowed = set(entry.get("parameters", ()))
    if not isinstance(params, dict) or not params or not params.keys() <= allowed:
        return {"ok": False, "error": "Tham số không hợp lệ.", "allowed": sorted(allowed)}
    if any(
        type(value) not in (int, float, str, bool)
        or (isinstance(value, float) and not math.isfinite(value))
        or (isinstance(value, str) and len(value) > 120)
        for value in params.values()
    ):
        return {"ok": False, "error": "Giá trị tham số phải là số, chữ hoặc boolean."}
    saved = agent.db.update_element(
        element_id,
        ElementPatch(meta={"simParams": {**(element.meta.get("simParams") or {}), **params}}),
        author="agent",
    )
    await agent.broadcast({
        "type": "simulation_action", "sessionId": sess.id, "pageId": pid,
        "elementId": element_id, "target": sim_key, "params": params,
    })
    ack = await agent._broadcast_element_and_wait("element_updated", saved, tool_name=name, context=context)
    return {"ok": True, "elementId": element_id, "params": params, **ack}


async def add_python_figure(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    name = call.name
    pid = call.page_id
    try:
        image, pixel_width, pixel_height = await asyncio.to_thread(render_python_figure, args)
    except ValueError as error:
        return {"ok": False, "error": str(error)}
    width = 540
    height = width * pixel_height / pixel_width
    anchor = BBox(**context["selectionBox"]) if isinstance(context.get("selectionBox"), dict) else None
    x, y = agent._place_board_block(agent.db.get_elements(pid), width, height, context, anchor)
    filename = f"{new_id('figure')}.png"
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOADS_DIR / filename
    path.write_bytes(image)
    try:
        saved = agent.db.add_element(agent.session_id, pid, ElementCreate(
            pageId=pid, type="image", author="agent", x=x, y=y, width=width, height=height,
            content=f"/files/uploads/{filename}",
            meta={
                "title": args["title"], "description": args["description"], "figureKind": args["kind"],
                "naturalWidth": pixel_width, "naturalHeight": pixel_height,
            },
        ))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    ack = await agent._broadcast_element_and_wait("element_added", saved, tool_name=name, context=context)
    return {"ok": True, "elementId": saved.id, **ack}


HANDLERS = {
    "add_plot": add_plot,
    "get_simulation_catalog": get_simulation_catalog,
    "add_simulation": add_simulation,
    "set_simulation_params": set_simulation_params,
    "add_python_figure": add_python_figure,
}
