"""Regression coverage for the classroom tool loop with an SSE fixture."""

import asyncio
import json

import httpx
import pytest

from whiteboard import openai_agent
from whiteboard.agent.planning import TaskPlan
from whiteboard.agent_policy import available_tools, initial_tool_groups
from whiteboard.db import WhiteboardDB
from whiteboard.models import BBox, ElementCreate
from whiteboard.pedagogy.intent import TeachingIntent, infer_teaching_intent


def test_plan_ignores_unconfirmed_edits_and_replayed_results_after_delete():
    plan = TaskPlan.for_turn("Đổi màu đường cong vừa vẽ.", {"selectedIds": ["graph"]}, TeachingIntent.EDIT_BOARD)
    plan.observe("update_element", "{}", {"ok": True, "elementId": "graph", "changed": False})
    assert plan.remaining
    rendered = {"ok": True, "elementId": "graph", "persisted": True, "rendered": True}
    plan.observe("update_element", "{}", rendered)
    assert not plan.remaining
    plan.observe("delete_element", "{}", {"ok": True, "elementId": "graph", "persisted": True})
    plan.observe("update_element", "{}", {**rendered, "replayed": True})
    assert plan.remaining


def test_reopened_checkpoint_cannot_verify_a_new_widget_revision():
    prompt = "Vẽ đồ thị y=x²."
    plan = TaskPlan.for_turn(prompt, {}, TeachingIntent.VISUALIZE)
    plan.observe("add_simulation", "{}", {
        "ok": True, "elementId": "graph", "persisted": True, "rendered": True, "revision": 3,
    })
    assert not plan.remaining
    resumed = TaskPlan.for_turn(prompt, {"taskEvidence": plan.checkpoint_evidence()}, TeachingIntent.VISUALIZE)
    resumed.check_visual_revisions({"graph": 4})
    assert resumed.remaining
    assert "graph" in resumed.recovery_instruction()


def test_mixed_render_batch_only_requires_repair_of_the_failed_element():
    plan = TaskPlan([])
    plan.observe("add_flowchart", "{}", {
        "ok": True, "persisted": True, "rendered": False, "renderStatus": "failed",
        "elementIds": ["ready", "failed"], "renderResults": [
            {"elementId": "ready", "rendered": True, "renderStatus": "rendered", "revision": 1},
            {"elementId": "failed", "rendered": False, "renderStatus": "failed", "revision": 1},
        ],
    })
    assert plan.visual_element_ids == {"failed"}
    plan.observe("update_element", "{}", {
        "ok": True, "persisted": True, "rendered": True, "elementId": "failed", "revision": 2,
    })
    assert not plan.remaining


def test_pdf_range_checkpoint_preserves_progress_and_ignores_keyword_preview():
    scope = {"documentScope": {"pageStart": 10, "pageEnd": 131}}
    plan = TaskPlan.for_turn("Dạy PDF.", scope, TeachingIntent.NEW_TOPIC)
    plan.observe("search_documents", "{}", {"ok": True, "pages": [
        *({"pageNumber": page, "textAvailable": True, "queryFound": None} for page in range(10, 131)),
        {"pageNumber": 131, "textAvailable": True, "queryFound": False},
    ]})
    assert plan.remaining
    plan = TaskPlan.for_turn("Tiếp tục", {**scope, "taskEvidence": plan.checkpoint_evidence()}, TeachingIntent.CONTINUE_LESSON)
    plan.observe("search_documents", "{}", {"ok": True, "pages": [
        {"pageNumber": 131, "textAvailable": True, "queryFound": None},
    ]})
    assert not plan.remaining


def test_invalid_tool_batch_never_commits_a_prefix_and_changed_arguments_are_not_replay(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "tool-batch.db")
    session = db.ensure_default_session()
    page = session.activePageId

    def call(index, identifier, arguments):
        return {"index": index, "id": identifier, "function": {"name": "add_text", "arguments": arguments}}

    turns = iter([
        {"delta": {"tool_calls": [call(0, "prefix", '{"text":"Dang dở"}'), call(1, "broken", '{"text":')]}, "finish_reason": "tool_calls"},
        {"delta": {"tool_calls": [call(0, "local_0", '{"text":"Một"}')]}, "finish_reason": "tool_calls"},
        {"delta": {"tool_calls": [call(0, "local_0", '{"text":"Hai"}')]}, "finish_reason": "tool_calls"},
        {"delta": {"tool_calls": [call(0, "local_0", '{"text":"Hai"}')]}, "finish_reason": "tool_calls"},
        {"delta": {"content": "Đã ghi hai dòng."}, "finish_reason": "stop"},
    ])

    def stream(_):
        return httpx.Response(200, text=f"data: {json.dumps({'choices': [next(turns)]})}\n\ndata: [DONE]\n\n")

    async def broadcast(_):
        pass

    client = httpx.AsyncClient(transport=httpx.MockTransport(stream))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "adaptiveTools": False})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Viết lên bảng", context={"pageId": page})
        await agent._runner

    asyncio.run(run())
    assert [element.content for element in db.get_elements(page)] == ["Một", "Hai"]
    assert db.list_chat_messages(session.id)[-1]["status"] == "completed"


def test_client_retry_after_reopening_database_does_not_execute_again(tmp_path):
    path = tmp_path / "request-retry.db"
    db = WhiteboardDB(path)
    session = db.ensure_default_session()
    original = db.add_chat_message(session.id, "user", "Thêm ghi chú", request_id="browser-retry")
    db.add_chat_message(session.id, "assistant", "Đã thêm", request_id="browser-retry")

    async def broadcast(_):
        pytest.fail("A persisted request ID must not publish a new turn")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, WhiteboardDB(path), broadcast)
        retried = await agent.enqueue_message("Thêm ghi chú", request_id="browser-retry")
        assert retried["deduplicated"] and retried["userMessage"]["id"] == original["id"]
        assert not agent.queue and agent._runner is None

    asyncio.run(run())


def test_timeout_after_commit_leaves_partial_without_executing_more_writes(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "timeout-after-commit.db")
    session = db.ensure_default_session()
    page = session.activePageId
    requests = []

    def stream(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            calls = [
                {"index": index, "id": f"call_{index}", "function": {
                    "name": "add_text", "arguments": json.dumps({"text": name}),
                }}
                for index, name in enumerate(("first", "second"))
            ]
            choice = {"delta": {"tool_calls": calls}, "finish_reason": "tool_calls"}
        else:
            choice = {"delta": {"content": "Cần xác nhận phần đã ghi."}, "finish_reason": "stop"}
        return httpx.Response(200, text=f"data: {json.dumps({'choices': [choice]})}\n\ndata: [DONE]\n\n")

    async def broadcast(_):
        pass

    async def execute(_name, args, _context):
        db.add_element(session.id, page, ElementCreate(type="text", content=args["text"]))
        await asyncio.Event().wait()

    client = httpx.AsyncClient(transport=httpx.MockTransport(stream))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "adaptiveTools": False})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")
    monkeypatch.setattr(openai_agent.ExecutionBudget, "time_left", lambda _budget, cap: 0.01 if cap == 15 else cap)

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        monkeypatch.setattr(agent, "_execute_tool", execute)
        await agent.enqueue_message("Viết lên bảng.", context={"pageId": page})
        await agent._runner

    asyncio.run(run())
    assert [element.content for element in db.get_elements(page)] == ["first"]
    assert db.list_chat_messages(session.id)[-1]["status"] == "partial"
    assert "tools" not in requests[1]


@pytest.mark.parametrize(("prompt", "state", "intent", "groups"), [
    ("Xin chào.", {}, TeachingIntent.QUICK_EXPLANATION, set()),
    ("Đạo hàm là gì?", {}, TeachingIntent.QUICK_EXPLANATION, set()),
    ("Dạy mình đạo hàm từ đầu, có đồ thị, ví dụ và bài tập.", {},
     TeachingIntent.NEW_TOPIC, {"board", "lecture", "simulation", "study"}),
    ("Vẽ y=x².", {}, TeachingIntent.VISUALIZE, {"board", "simulation"}),
    ("Thêm đường tiếp tuyến tại x=2 vào hình vừa rồi.", {}, TeachingIntent.EDIT_BOARD, {"board", "simulation"}),
    ("Tăng gấp đôi.", {"activeSimStates": {"el_test": {"simKey": "matter-scene"}}},
     TeachingIntent.EDIT_BOARD, {"board", "simulation"}),
    ("Mình chưa hiểu chỗ này.", {"lectureId": "lesson"}, TeachingIntent.CONCEPT_DEEP_DIVE, {"lecture"}),
    ("Cho mình gợi ý thôi, đừng giải hết.", {}, TeachingIntent.CONCEPT_DEEP_DIVE, {"lecture"}),
    ("2x.", {"resumedFromPromptId": "prompt"}, TeachingIntent.CONTINUE_LESSON, {"board", "lecture", "study", "compute"}),
])
def test_contextual_tutoring_routes(prompt, state, intent, groups):
    assert infer_teaching_intent(prompt, state) == intent
    assert groups <= initial_tool_groups(prompt, state, intent)


def test_visual_goal_remains_partial_with_reusable_checkpoint(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "goals.sqlite")
    session = db.ensure_default_session()
    page_id = session.activePageId
    request_payloads = []

    async def broadcast(_):
        pass

    def stream(request):
        request_payloads.append(json.loads(request.content))
        if len(request_payloads) == 1:
            choice = {"delta": {"tool_calls": [{"index": 0, "id": "create", "function": {
                "name": "add_simulation", "arguments": '{"simKey":"function-plot"}',
            }}]}, "finish_reason": "tool_calls"}
        else:
            choice = {"delta": {"content": "Mình đã lưu đồ thị."}, "finish_reason": "stop"}
        return httpx.Response(200, text=f"data: {json.dumps({'choices': [choice]})}\n\ndata: [DONE]\n\n")

    client = httpx.AsyncClient(transport=httpx.MockTransport(stream))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock"})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Vẽ đồ thị y=x².", context={"pageId": page_id})
        await agent._runner

    asyncio.run(run())
    assert len(request_payloads) == 2
    element, = db.get_elements(page_id)
    message = db.list_chat_messages(session.id)[-1]
    assert message["status"] == "partial"
    followup = db.add_chat_message(session.id, "user", "Tiếp tục", request_id="next")
    restored = WhiteboardDB(db.db_path).get_partial_checkpoint(session.id, page_id, followup["id"])
    assert restored["originalGoal"] == "Vẽ đồ thị y=x²."
    evidence, = restored["taskEvidence"].values()
    assert evidence["persistedElements"] == [element.id]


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


def test_pdf_lesson_saves_partial_progress_and_continues_on_the_same_lecture(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "lesson.db")
    session = db.create_session("Nguyên hàm, tích phân")
    page_id = session.activePageId
    assert page_id is not None
    db.save_document_meta("doc_math", session.id, "sgk.pdf", str(tmp_path / "sgk.pdf"), "application/pdf", 2,
                          ["Nguyên hàm của f trên một khoảng.", "Tích phân và định lý Newton–Leibniz."])
    requests = []
    events = []

    async def broadcast(event):
        events.append(event)

    def stream(mock_request):
        payload = json.loads(mock_request.content)
        requests.append(payload)
        number = len(requests)
        tool = None
        if number == 1:
            tool = ("create_lecture", {"title": "Nguyên hàm và tích phân"})
        elif number in {2, 4}:
            lecture = db.get_active_lecture(session.id, page_id)
            assert lecture is not None
            tool = ("add_lecture_step", {
                "lectureId": lecture.id,
                "title": "Ví dụ nguyên hàm" if number == 2 else "Tích phân xác định",
                "narration": "Lấy đạo hàm để kiểm tra." if number == 2 else "Lấy hiệu hai giá trị của nguyên hàm.",
            })
        if tool:
            choice = {"delta": {"tool_calls": [{"index": 0, "id": f"call_{number}", "function": {
                "name": tool[0], "arguments": json.dumps(tool[1], ensure_ascii=False),
            }}]}, "finish_reason": "tool_calls"}
        else:
            content = "Phần kế tiếp là tích phân xác định." if number == 3 else "Đã nối sang tích phân."
            choice = {"delta": {"content": content}, "finish_reason": "stop"}
        return httpx.Response(200, text=f"data: {json.dumps({'choices': [choice]})}\n\ndata: [DONE]\n\n")

    new_client = httpx.AsyncClient
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: new_client(transport=httpx.MockTransport(stream)))
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "maxSteps": 2, "adaptiveTools": True})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Tôi muốn học nguyên hàm, tích phân", context={
            "pageId": page_id, "lessonWorkspace": True, "topic": "Nguyên hàm, tích phân", "documentId": "doc_math",
        })
        await agent._runner
        lecture = db.get_active_lecture(session.id, page_id)
        assert lecture is not None
        assert db.list_chat_messages(session.id)[-1]["status"] == "partial"
        assert "Ví dụ nguyên hàm" in [step.title for step in db.list_lecture_steps(lecture.id)]
        await agent.enqueue_message("Tiếp tục", context={"pageId": page_id, "lectureId": lecture.id})
        await agent._runner
        assert db.list_chat_messages(session.id)[-1]["status"] == "completed"
        assert [step.title for step in db.list_lecture_steps(lecture.id)] == ["Ví dụ nguyên hàm", "Tích phân xác định"]

    asyncio.run(run())
    assert "PDF page 2 (indexed excerpt)" in requests[0]["messages"][-1]["content"]
    assert "tools" not in requests[2]
    assert any(event.get("status") == "PARTIAL" for event in events if event["type"] == "chat_done")
    assert "Latest saved steps" in requests[3]["messages"][-1]["content"]
    assert any(message["content"] == "Phần kế tiếp là tích phân xác định." for message in requests[3]["messages"])


def test_queue_waits_for_user_message_before_starting_its_response(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "published-queue.db")
    session = db.ensure_default_session()

    async def run():
        first_active = asyncio.Event()
        finish_first = asyncio.Event()
        broadcasting_second = asyncio.Event()
        finish_broadcast = asyncio.Event()
        order = []

        async def broadcast(event):
            message = event.get("message", {})
            if message.get("requestId") == "second":
                broadcasting_second.set()
                await finish_broadcast.wait()
                order.append("second-published")

        async def run_request(request):
            order.append(request.request_id)
            if request.request_id == "first":
                first_active.set()
                await finish_first.wait()

        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        monkeypatch.setattr(agent, "_run_request", run_request)
        await agent.enqueue_message("Câu hỏi đầu", request_id="first")
        await first_active.wait()
        second = asyncio.create_task(agent.enqueue_message("Câu hỏi tiếp", request_id="second"))
        await broadcasting_second.wait()
        finish_first.set()
        await agent._runner
        assert order == ["first"]
        finish_broadcast.set()
        await second
        await agent._runner
        assert order == ["first", "second-published", "second"]

    asyncio.run(asyncio.wait_for(run(), timeout=5))


def test_simulation_calls_need_only_relevant_tool_groups():
    groups = initial_tool_groups("Chèn mô phỏng parabol và viết bước bài giảng", {})
    names = {tool["function"]["name"] for tool in available_tools(openai_agent.TOOL_SCHEMAS, groups, True)}
    assert {"add_simulation", "set_simulation_params", "add_lecture_step"} <= names
    assert "memory_update" not in names


def test_explicit_layout_places_headings_and_moves_blocks_in_one_undoable_turn(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "explicit-layout.db")
    session = db.ensure_default_session()
    pid = session.activePageId
    model = db.add_element(session.id, pid, ElementCreate(type="text", author="agent", x=200, y=600, content="Mẫu"))
    student = db.add_element(session.id, pid, ElementCreate(type="text", x=1500, y=500, content="Ghi chú"))
    requests = []
    args = {"moves": [{"elementId": model.id, "x": 620, "y": 250, "width": 570}],
            "labels": [{"text": "Đọc và đối chiếu", "x": 100, "y": 100, "heading": True}]}
    async def broadcast(_):
        pass

    def stream(request):
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            assert "apply_board_layout" in {tool["function"]["name"] for tool in body["tools"]}
            choice = {"delta": {"tool_calls": [{"index": 0, "id": "layout", "function": {
                "name": "apply_board_layout", "arguments": json.dumps(args)
            }}]}, "finish_reason": "tool_calls"}
        else:
            result = json.loads(body["messages"][-1]["content"])
            assert result["ok"] and result["changed"] == 2
            choice = {"delta": {"content": "Đã chuyển bài mẫu và thêm tiêu đề."}, "finish_reason": "stop"}
        return httpx.Response(200, text=f"data: {json.dumps({'choices': [choice]})}\n\ndata: [DONE]\n\n")

    client = httpx.AsyncClient(transport=httpx.MockTransport(stream))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_: client)
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "adaptiveTools": True})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Thiết kế lại bảng hiện tại", context={"pageId": pid})
        await agent._runner
        result = await agent._execute_tool("apply_board_layout", {
            "moves": [{"elementId": model.id, "x": 1500, "y": 500}],
            "labels": [{"text": "Không được tạo", "x": 100, "y": 300}],
        }, {"pageId": pid})
        assert not result["ok"] and "protected" in result["error"]

    asyncio.run(run())
    rows = {el.content: el for el in db.get_elements(pid)}
    assert (rows["Mẫu"].x, rows["Mẫu"].y, rows["Mẫu"].width) == (620, 250, 570)
    assert (rows["Đọc và đối chiếu"].x, rows["Đọc và đối chiếu"].y) == (100, 100)
    assert rows["Ghi chú"].revision == student.revision and "Không được tạo" not in rows
    db.undo_last(session.id, author="agent", page_id=pid)
    assert {el.content: el.y for el in db.get_elements(pid)} == {"Mẫu": 600, "Ghi chú": 500}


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
