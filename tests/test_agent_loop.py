"""Regression coverage for the classroom tool loop with an SSE fixture."""

import asyncio
import json

import httpx

from whiteboard import openai_agent
from whiteboard.agent_policy import available_tools, initial_tool_groups
from whiteboard.db import WhiteboardDB
from whiteboard.models import BBox, ElementCreate


def test_adaptive_tools_expand_and_repeated_write_executes(tmp_path, monkeypatch):
    requests = []
    db = WhiteboardDB(tmp_path / "agent.db")
    session = db.ensure_default_session()
    events = []

    async def broadcast(event):
        events.append(event)

    def stream(mock_request):
        payload = json.loads(mock_request.content)
        requests.append(payload)
        choices = [
            {"delta": {"tool_calls": [{"index": 0, "id": "call1", "function": {
                "name": "load_tools", "arguments": '{"group":"board"}'
            }}]}, "finish_reason": "tool_calls"},
            {"delta": {"tool_calls": [{"index": 0, "id": "truncated", "function": {
                "name": "add_text", "arguments": '{"text":"Lệnh bị cắt"}'
            }}]}, "finish_reason": "length"},
            {"delta": {"tool_calls": [{"index": 0, "id": "call2", "function": {
                "name": "add_text", "arguments": '{"text":"Một ghi chú"}'
            }}]}, "finish_reason": "tool_calls"},
            {"delta": {"tool_calls": [{"index": 0, "id": "call3", "function": {
                "name": "add_text", "arguments": '{"text":"Một ghi chú"}'
            }}]}, "finish_reason": "tool_calls"},
            {"delta": {"content": "Mình đã ghi hai lần."}, "finish_reason": "stop"},
        ]
        return httpx.Response(200, text=f"data: {json.dumps({'choices': [choices[len(requests)-1]]})}\n\ndata: [DONE]\n\n")

    client = httpx.AsyncClient(transport=httpx.MockTransport(stream))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "maxSteps": 6, "adaptiveTools": True})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Xin chào", context={"pageId": session.activePageId})
        await agent._runner

    asyncio.run(run())
    assert len(requests) == 5
    assert [tool["function"]["name"] for tool in requests[0]["tools"]] == ["load_tools"]
    assert "add_text" in {tool["function"]["name"] for tool in requests[1]["tools"]}
    # Mutable writes are never silently deduplicated solely by arguments
    assert [element.content for element in db.get_elements(session.activePageId)] == ["Một ghi chú", "Một ghi chú"]
    assert db.list_chat_messages(session.id)[-1]["content"] == "Mình đã ghi hai lần."


def test_earlier_completed_turn_survives_a_burst_of_queued_user_messages(tmp_path):
    db = WhiteboardDB(tmp_path / "history.db")
    session_id = db.ensure_default_session().id
    db.add_chat_message(session_id, "user", "Câu đầu", request_id="first")
    current = db.add_chat_message(session_id, "user", "Câu tiếp theo", request_id="current")
    for number in range(25):
        db.add_chat_message(session_id, "user", "Đang chờ", request_id=f"queued-{number}")
    db.add_chat_message(session_id, "assistant", "Kết quả đầu", request_id="first")
    assert db.get_chat_history_before(session_id, current["id"]) == [("Câu đầu", "Kết quả đầu")]


def test_simulation_calls_need_only_relevant_tool_groups():
    groups = initial_tool_groups("Chèn mô phỏng parabol và viết bước bài giảng", {})
    names = {tool["function"]["name"] for tool in available_tools(openai_agent.TOOL_SCHEMAS, groups, True)}
    assert {"add_simulation", "set_simulation_params", "add_lecture_step"} <= names
    assert "memory_update" not in names


def test_contextual_question_reads_the_selection_at_send_time(tmp_path):
    db = WhiteboardDB(tmp_path / "selection.db")
    session = db.ensure_default_session()
    original = db.add_element(session.id, session.activePageId, ElementCreate(type="text", content="Original"))
    later = db.add_element(session.id, session.activePageId, ElementCreate(type="text", content="Later"))
    original_box = BBox(x=25, y=30, width=200, height=80)
    db.update_session(session.id, selection_ids=[later.id], selection_box=BBox(x=400, y=0, width=150, height=80))

    async def broadcast(_):
        pass

    agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
    result = asyncio.run(agent._execute_tool("get_selection", {}, {
        "pageId": session.activePageId,
        "selectedIds": [original.id],
        "selectionBox": original_box.model_dump(),
    }))
    assert result["selectionIds"] == [original.id]
    assert result["selectionBox"] == original_box.model_dump()
    assert [element["content"] for element in result["selectedElements"]] == ["Original"]
