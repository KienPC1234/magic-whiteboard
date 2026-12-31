"""Reconstruct page-scoped board history from one consistent SQLite read."""

from __future__ import annotations

from typing import Any

from .db import WhiteboardDB
from .models import BoardElement, merge_element_patch

MAX_REPLAY_EVENTS = 5_000
_METADATA_FIELDS = {"revision", "transactionId", "updatedAt"}


def restored_board_events(db: WhiteboardDB, session_id: str, result: dict[str, Any], reason: str) -> list[dict[str, Any]]:
    return [
        {"type": "page_elements_replaced", "sessionId": session_id, "pageId": page_id,
         "elements": [element.model_dump() for element in db.get_elements(page_id)],
         "reason": reason, "author": result["author"]}
        for page_id in result["affectedPageIds"]
    ]


def page_replay(db: WhiteboardDB, session_id: str, page_id: str) -> dict[str, Any]:
    events, elements = db.read_page_replay(session_id, page_id, MAX_REPLAY_EVENTS + 1)
    final = [element.model_dump() for element in elements]
    if len(events) > MAX_REPLAY_EVENTS:
        return {"frames": [], "elements": final, "status": "limit"}

    state: dict[str, dict[str, Any]] = {}
    frames: list[dict[str, Any]] = []
    incomplete = {"frames": [], "elements": final, "status": "incomplete"}
    for event in events:
        element_id = event.elementId
        payload = event.payload
        if event.eventType == "element_added" and element_id:
            changes = {element_id: BoardElement.model_validate(payload).model_dump()}
        elif event.eventType == "element_deleted" and element_id in state:
            changes = {element_id: None}
        elif event.eventType == "element_updated" and element_id in state:
            previous = state[element_id]
            current = merge_element_patch(previous, payload["patch"])
            current["revision"] = payload.get("revision", previous["revision"] + 1)
            current["updatedAt"] = payload.get("updatedAt", event.createdAt)
            current["transactionId"] = event.transactionId or previous["transactionId"]
            changes = {element_id: current}
        elif event.eventType in ("transaction_undone", "transaction_redone"):
            if "elementChanges" not in payload:
                return incomplete
            changes = payload["elementChanges"]
        else:
            return incomplete

        for key, value in changes.items():
            if value is None:
                state.pop(key, None)
            else:
                state[key] = value

        key = event.transactionId if event.elementId else None
        if key and frames and frames[-1]["transactionId"] == key:
            frames[-1]["changes"].update(changes)
            frames[-1]["count"] += 1
        else:
            frames.append({
                "id": event.id, "transactionId": key, "author": event.author,
                "eventType": event.eventType, "changes": changes, "count": 1,
            })

    def visible_fields(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        return {item["id"]: {k: v for k, v in item.items() if k not in _METADATA_FIELDS} for item in items}

    if visible_fields(list(state.values())) != visible_fields(final):
        return incomplete
    return {"frames": frames, "elements": final, "status": "complete"}
