"""Simulation, chart, and scientific figure handlers."""

from __future__ import annotations

import asyncio
import json
import math
from typing import TYPE_CHECKING, Any

from whiteboard.agent.render_wait import broadcast_board_render_events
from whiteboard.db import UPLOADS_DIR
from whiteboard.figure_renderer import render_python_figure
from whiteboard.models import (
    BBox,
    BoardElement,
    ElementCreate,
    ElementStyle,
    new_id,
)
from whiteboard.registry import (
    find_simulation_entry,
    load_simulation_registry,
    simulation_capabilities,
)
from whiteboard.simulation_params import merge_simulation_params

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
    curves = [str(s.get("label") or "").strip() for s in series_in if str(s.get("label") or "").strip()]
    return {"ok": True, "elementId": saved.id, **({"curves": curves} if curves else {}), **ack}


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
    try:
        sim_params = merge_simulation_params(entry, default_params, args.get("params", {}))
    except ValueError as error:
        return {"ok": False, "error": str(error)}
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
    curves = _extract_sim_curves(sim_params)
    return {
        "ok": True, "elementId": saved.id, "simKey": entry.get("id"), "renderer": renderer,
        **({"curves": curves} if curves else {}),
        **ack,
    }


def _extract_sim_curves(sim_params: dict[str, Any]) -> list[str]:
    curves: list[str] = []
    for key in ("data", "curves"):
        items = sim_params.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict) and isinstance(item.get("fn"), str) and item["fn"].strip():
                    curves.append(item["fn"].strip())
    return list(dict.fromkeys(curves))


def _simulation_element(call: ToolCall) -> BoardElement | None:
    element = call.agent.db.get_element(call.args.get("elementId", ""))
    if (element and element.sessionId == call.session.id and element.pageId == call.page_id
            and element.type == "simulation" and not element.hidden):
        return element
    return None


def _saved_simulation_params(element: BoardElement) -> dict[str, Any]:
    params = element.meta.get("simParams")
    if params is None:
        params = element.meta.get("state")
    return params if isinstance(params, dict) else {}


async def get_simulation_state(call: ToolCall) -> dict[str, Any]:
    element = _simulation_element(call)
    if element is None:
        return {"ok": False, "errorCode": "MISSING_ELEMENT", "error": "Không thấy mô phỏng trên trang đang mở."}
    params: dict[str, Any] = {}
    omitted = []
    remaining = 6500
    for key, value in _saved_simulation_params(element).items():
        size = len(json.dumps({key: value}, ensure_ascii=False))
        if size > remaining:
            omitted.append(key)
        else:
            params[key] = value
            remaining -= size
    live = (call.turn.get("activeSimStates") or {}).get(element.id) or {}
    controls = {
        key[:50]: value[:120] if isinstance(value, str) else value for key, value in list(live.items())[:20]
        if not key.startswith("_") and type(value) in (str, bool, int, float)
    }
    sim_key = str(element.meta.get("simKey") or "")
    capabilities = simulation_capabilities(sim_key)
    live_measurements = live.get("measurements") if isinstance(live.get("measurements"), dict) else None
    return {
        "ok": True,
        "elementId": element.id,
        "revision": element.revision,
        "simKey": sim_key,
        "params": params,
        "persistedParams": params,
        "omittedParams": omitted,
        "clientReportedControls": controls,
        "capabilities": capabilities,
        "liveMeasurementsSupported": live_measurements is not None,
        **({"liveMeasurements": live_measurements} if live_measurements is not None else {}),
        "stateNote": (
            "persistedParams là cấu hình đã lưu; clientReportedControls là điều khiển gần nhất trên trình duyệt. "
            "Không tự bịa số đo vật lý trực tiếp nếu liveMeasurementsSupported là false."
        ),
        "locked": element.locked,
    }


async def set_simulation_params(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    element_id = str(args.get("elementId") or "")
    element = _simulation_element(call)
    if not element or element.locked:
        return {"ok": False, "error": "Không thấy mô phỏng này trên trang đang mở."}
    if (expected := args.get("expectedRevision")) is not None and expected != element.revision:
        return {"ok": False, "errorCode": "STALE_REVISION", "revision": element.revision,
                "error": "Mô phỏng vừa thay đổi. Hãy đọc lại trạng thái trước khi sửa."}
    sim_key = str(element.meta.get("simKey") or element.content.removeprefix("native://"))
    entry = find_simulation_entry(str(element.meta.get("registryId") or sim_key))
    if not entry:
        entry = next(
            (candidate for candidate in load_simulation_registry()["components"] if candidate.get("url") == element.content),
            None,
        )
    if not entry:
        return {"ok": False, "error": "Mô phỏng chưa đăng ký tham số trong danh mục."}
    params = args.get("params")
    allowed = set(entry.get("parameters", ()))
    if not params:
        return {"ok": False, "error": "Tham số không hợp lệ.", "allowed": sorted(allowed)}
    try:
        merged = merge_simulation_params(entry, _saved_simulation_params(element), params)
    except ValueError as error:
        return {"ok": False, "error": str(error), "allowed": sorted(allowed)}
    batch = agent.db.apply_batch_atomic(
        agent.session_id, call.page_id, [{
            "op": "update", "id": element_id, "expectedRevision": element.revision,
            "patch": {"meta": {"simParams": merged}},
        }], label="Cập nhật mô phỏng",
    )
    ack = await broadcast_board_render_events(
        agent.hub, agent.broadcast, batch["events"], run_id=context.get("_run_id"), client_id=context.get("clientId"),
    )
    curves = _extract_sim_curves(merged)
    return {
        "ok": True, "elementId": element_id, "revision": batch["results"][0]["element"]["revision"],
        "params": params, **({"curves": curves} if curves else {}), **ack,
    }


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
    "get_simulation_state": get_simulation_state,
    "add_simulation": add_simulation,
    "set_simulation_params": set_simulation_params,
    "add_python_figure": add_python_figure,
}
