"""WebSocket realtime synchronization router."""

from __future__ import annotations

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..context import AppContext, is_local_origin
from ..models import Viewport


def build_ws_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    @router.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        if not is_local_origin(ws.headers.get("origin")):
            await ws.close(code=1008)
            return
        await hub.connect(ws)
        try:
            await ws.send_text(json.dumps({"type": "connected", "clients": hub.client_count, "agentStatus": hub.agent_status}))
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                mtype = msg.get("type")
                if mtype == "ping":
                    await ws.send_text(json.dumps({"type": "pong"}))
                elif mtype == "element_ack":
                    el_id = str(msg.get("elementId") or "").strip()
                    if el_id:
                        hub.record_element_ack(el_id, str(msg.get("status") or "rendered"))
                elif mtype == "laser":
                    await hub.broadcast({"type": "laser", "x": msg.get("x"), "y": msg.get("y"), "pageId": msg.get("pageId")})
                elif mtype == "viewport":
                    sid = msg.get("sessionId")
                    vp = msg.get("viewport")
                    if sid and isinstance(vp, dict):
                        db.update_session(sid, viewport=Viewport(**vp))
        except WebSocketDisconnect:
            hub.disconnect(ws)
        except (RuntimeError, OSError):
            hub.disconnect(ws)

    return router
