"""WebSocket realtime synchronization router."""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..context import AppContext, is_local_origin
from ..models import Viewport

logger = logging.getLogger(__name__)


def build_ws_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub

    async def receive(ws: WebSocket) -> None:
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(msg, dict):
                    continue
                mtype = msg.get("type")
                if mtype == "ping":
                    hub.send(ws, {"type": "pong"})
                elif mtype == "element_ack":
                    el_id = str(msg.get("elementId") or msg.get("element_id") or "").strip()
                    if el_id:
                        hub.record_element_ack(
                            el_id,
                            str(msg.get("status") or "rendered"),
                            eventId=msg.get("eventId") or msg.get("event_id"),
                            revision=msg.get("revision"),
                            sessionId=msg.get("sessionId") or msg.get("session_id"),
                            pageId=msg.get("pageId") or msg.get("page_id"),
                            clientId=msg.get("clientId") or msg.get("client_id"),
                            error=msg.get("error"),
                            reason=msg.get("reason"),
                        )
                elif mtype == "laser":
                    await hub.broadcast({"type": "laser", "x": msg.get("x"), "y": msg.get("y"), "pageId": msg.get("pageId")})
                elif mtype == "viewport":
                    sid = msg.get("sessionId")
                    vp = msg.get("viewport")
                    if sid and isinstance(vp, dict):
                        try:
                            db.update_session(sid, viewport=Viewport(**vp))
                        except (ValueError, TypeError, KeyError) as exc:
                            logger.warning("Ignoring malformed viewport update for session %s: %s", sid, exc)
        except (WebSocketDisconnect, RuntimeError, OSError):
            return

    @router.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        if not is_local_origin(ws.headers.get("origin")):
            await ws.close(code=1008)
            return
        sender = await hub.connect(ws)
        hub.send(ws, {"type": "connected", "clients": hub.client_count, "agentStatus": hub.agent_status})
        receiver = asyncio.create_task(receive(ws), name="whiteboard-websocket-receiver")
        try:
            done, _ = await asyncio.wait((sender, receiver), return_when=asyncio.FIRST_COMPLETED)
            if sender in done and receiver not in done:
                with suppress(WebSocketDisconnect, RuntimeError, OSError, TimeoutError), asyncio.timeout(1):
                    await ws.close(code=1013)
        finally:
            hub.disconnect(ws)
            receiver.cancel()
            await asyncio.gather(sender, receiver, return_exceptions=True)

    return router
