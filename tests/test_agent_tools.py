"""Unit tests for OpenAI-compatible agent whiteboard/lecture/memory tools and MCP parity."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from whiteboard import mcp_server
from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate
from whiteboard.openai_agent import TOOL_SCHEMAS, OpenAICompatAgentSession


def test_openai_agent_tools_execute_end_to_end(tmp_path: Path) -> None:
    db = WhiteboardDB(tmp_path / "test.db")
    sess = db.ensure_default_session()
    events: list[dict[str, Any]] = []

    async def broadcast(ev: dict[str, Any]) -> None:
        events.append(ev)

    agent = OpenAICompatAgentSession(sess.id, db, broadcast)
    ctx = {"pageId": sess.activePageId}

    async def run() -> None:
        sel = await agent._execute_tool("get_selection", {}, ctx)
        assert sel["pageId"] == sess.activePageId
        assert isinstance(sel["freeSpotRight"], tuple) and len(sel["freeSpotRight"]) == 2

        arrow = await agent._execute_tool("add_arrow", {"x1": 10, "y1": 20, "x2": 110, "y2": 80}, ctx)
        assert arrow["ok"] is True

        shape = await agent._execute_tool("add_shape", {"shapeType": "rect", "content": "Hộp"}, ctx)
        assert shape["ok"] is True

        hl = await agent._execute_tool("highlight_region", {"x": 50, "y": 50, "width": 100, "height": 40}, ctx)
        assert hl["ok"] is True

        ptr = await agent._execute_tool("move_pointer", {"x": 120, "y": 130, "label": "Xem chỗ này"}, ctx)
        assert ptr["ok"] is True

        foc = await agent._execute_tool("focus_region", {"x": 0, "y": 0, "width": 400, "height": 300}, ctx)
        assert foc["ok"] is True

        lec = await agent._execute_tool("create_lecture", {"title": "Bài thử nghiệm"}, ctx)
        assert lec["ok"] is True
        step = await agent._execute_tool(
            "add_lecture_step",
            {"lectureId": lec["lectureId"], "title": "Bước 1", "narration": "Nội dung"},
            ctx,
        )
        assert step["ok"] is True
        exp = await agent._execute_tool(
            "add_lecture_explanation",
            {"lectureId": lec["lectureId"], "stepId": step["stepId"], "content": "Giải thích sâu", "level": "proof"},
            ctx,
        )
        assert exp["ok"] is True
        linked = await agent._execute_tool(
            "link_lecture_elements",
            {"lectureId": lec["lectureId"], "stepId": step["stepId"], "elementIds": [arrow["elementId"]]},
            ctx,
        )
        assert linked["ok"] is True
        lstate = await agent._execute_tool("get_lecture_state", {}, ctx)
        assert lstate["lecture"]["id"] == lec["lectureId"]
        assert len(lstate["steps"][0]["explanations"]) == 1

        pages_before = await agent._execute_tool("list_pages", {}, ctx)
        assert len(pages_before["pages"]) == 1
        new_pg = await agent._execute_tool("create_page", {"title": "Trang 2", "background": "blank"}, ctx)
        assert new_pg["ok"] is True

        undo = await agent._execute_tool("undo_agent_action", {}, ctx)
        assert undo["ok"] is True

        mem_err = await agent._execute_tool("memory_update", {"filename": "../secret.md", "content": "x"}, ctx)
        assert mem_err["ok"] is False

    asyncio.run(run())
    event_types = {e["type"] for e in events}
    assert {"element_added", "teacher_pointer", "focus_region", "lecture_step_updated", "page_created"}.issubset(
        event_types
    )


def test_agent_edits_report_real_changes_and_respect_revision(tmp_path: Path) -> None:
    db = WhiteboardDB(tmp_path / "edit.db")
    session = db.ensure_default_session()
    pid = session.activePageId
    formula = db.add_element(session.id, pid, ElementCreate(
        type="formula", author="agent", content="x", mathSource="x",
    ))
    student = db.add_element(session.id, pid, ElementCreate(type="text", content="Ghi chú"))
    locked = db.add_element(session.id, pid, ElementCreate(type="text", author="agent", locked=True))
    events = []

    async def broadcast(event):
        events.append(event)

    async def run() -> None:
        agent = OpenAICompatAgentSession(session.id, db, broadcast)
        context = {"pageId": pid}
        args = {"elementId": formula.id, "content": "x^2", "width": 360, "strokeColor": "#2563eb"}
        reply = await agent._execute_tool("update_element", args, context)
        assert reply["ok"] and reply["changed"]
        assert not (await agent._execute_tool("update_element", args, context))["changed"]
        stale = await agent._execute_tool("delete_element", {
            "elementId": formula.id, "expectedRevision": formula.revision,
        }, context)
        assert not stale["ok"]
        for element in (student, locked):
            assert not (await agent._execute_tool("delete_element", {"elementId": element.id}, context))["ok"]
        saved = db.get_element(formula.id)
        assert saved and (saved.mathSource, saved.width, saved.style.strokeColor) == ("x^2", 360, "#2563eb")
        assert (await agent._execute_tool("delete_element", {
            "elementId": formula.id, "expectedRevision": reply["revision"],
        }, context))["ok"]
        deleted = [event for event in events if event.get("type") == "element_deleted"]
        assert len(deleted) == 1 and deleted[0]["elementId"] == formula.id
        assert formula.id not in {item.id for item in db.get_elements(pid)}
        assert not (await agent._execute_tool("update_element", args, context))["ok"]

    asyncio.run(run())


def test_tool_schemas_and_mcp_new_tools() -> None:
    names = {t["function"]["name"] for t in TOOL_SCHEMAS}
    expected = {
        "get_selection",
        "get_pending_questions",
        "add_arrow",
        "add_shape",
        "highlight_region",
        "focus_region",
        "move_pointer",
        "undo_agent_action",
        "get_lecture_state",
        "add_lecture_explanation",
        "link_lecture_elements",
        "list_pages",
        "create_page",
        "memory_get",
        "memory_update",
    }
    assert expected.issubset(names)

    for attr in (
        "whiteboard_move_pointer",
        "whiteboard_add_shape",
        "whiteboard_add_sticky",
        "whiteboard_list_pages",
        "whiteboard_create_page",
        "memory_get",
        "memory_update",
    ):
        assert callable(getattr(mcp_server, attr))
