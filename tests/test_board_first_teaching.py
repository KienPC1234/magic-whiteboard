"""Board-first tutoring policy and persistence with an isolated database."""

import asyncio
import json

import httpx
import pytest

from whiteboard import openai_agent
from whiteboard.agent.context_builder import build_context_block
from whiteboard.agent_policy import available_tools, initial_tool_groups
from whiteboard.db import WhiteboardDB
from whiteboard.models import ElementCreate, LectureStepCreate
from whiteboard.pedagogy import (
    TeachingContext,
    TeachingController,
    TeachingMode,
    detect_teaching_mode,
)
from whiteboard.pedagogy.intent import TeachingIntent, infer_teaching_intent


@pytest.mark.parametrize(("request_text", "expected"), [
    ("Số nguyên tố là gì?", TeachingIntent.QUICK_EXPLANATION),
    ("Dạy mình về đạo hàm từ đầu.", TeachingIntent.NEW_TOPIC),
    ("Dạy chi tiết cả chương này.", TeachingIntent.FULL_LESSON),
    ("Tại sao chỗ này lại đổi dấu?", TeachingIntent.WHY_QUESTION),
    ("Tai sao phai lay gioi han?", TeachingIntent.WHY_QUESTION),
    ("Vẽ đồ thị y = x².", TeachingIntent.VISUALIZE),
    ("Vẽ thêm đường tiếp tuyến tại x = 2.", TeachingIntent.EDIT_BOARD),
    ("Giải thích định lý Pythagore bằng hình vẽ.", TeachingIntent.VISUALIZE),
    ("Cho mình một bài thử.", TeachingIntent.PRACTICE),
    ("Cho mình một bài tập.", TeachingIntent.PRACTICE),
    ("Giải giúp mình bài này.", TeachingIntent.SOLVE_PROBLEM),
    ("Mình vẫn chưa hiểu.", TeachingIntent.CONCEPT_DEEP_DIVE),
    ("Cho mình ví dụ thực tế.", TeachingIntent.WORKED_EXAMPLE),
    ("Giải bằng cách khác.", TeachingIntent.WORKED_EXAMPLE),
    ("Giải thích ngắn gọn thôi.", TeachingIntent.QUICK_EXPLANATION),
    ("Mình tính delta đúng chưa?", TeachingIntent.CHECK_ANSWER),
    ("Tiếp tục", TeachingIntent.CONTINUE_LESSON),
])
def test_clear_teaching_requests_route_without_a_model(request_text, expected):
    assert infer_teaching_intent(request_text, {}) == expected
    if expected == TeachingIntent.NEW_TOPIC:
        assert "study" not in initial_tool_groups(request_text, {})


def test_explicit_answer_withholding_stays_in_effect_at_final_hint():
    controller = TeachingController()
    user_prompt = "Đừng cho đáp án."
    assert detect_teaching_mode(user_prompt) == TeachingMode.HINT
    context = TeachingContext(mode=TeachingMode.HINT, hint_level=4, withhold_final_answer=True)
    assert controller.should_withhold_answer(context, user_prompt)
    assert "Withhold the final answer" in controller.build_pedagogy_directive(context)
    assert detect_teaching_mode("Dùng công thức để giải hết.") == TeachingMode.WORKED_EXAMPLE


def test_board_start_accepts_a_bare_topic_without_reclassifying_a_question_or_attachment():
    start_context = {"startLearning": True}
    assert infer_teaching_intent("Đạo hàm", start_context) == TeachingIntent.NEW_TOPIC
    assert infer_teaching_intent("Mình muốn hiểu xác suất có điều kiện.", start_context) == TeachingIntent.NEW_TOPIC
    assert infer_teaching_intent("Số nguyên tố là gì?", start_context) == TeachingIntent.QUICK_EXPLANATION
    assert infer_teaching_intent("Đạo hàm", {**start_context, "attachments": [{"filename": "Mẫu.pdf"}]}) == TeachingIntent.AMBIGUOUS
    assert infer_teaching_intent("Đừng cho mình bài tập.", start_context) == TeachingIntent.AMBIGUOUS


def test_explicit_lesson_workspace_and_folder_creation_use_the_actual_tree(tmp_path):
    assert infer_teaching_intent("Nhịp đảo phách là gì?", {"lessonWorkspace": True}) is TeachingIntent.NEW_TOPIC
    db = WhiteboardDB(tmp_path / "folder-tree.db")
    assert db.latest_session() is None
    first = db.create_session("Nhịp đảo phách")
    placed = db.organize_lesson_session(first.id, "Nhạc lý", first.title, original_folder_id=None, folder_id=None)
    assert placed is not None
    assert db.get_folder_path(placed.folderId) == ["Nhạc lý"]
    second = db.create_session("Đảo phách bằng ví dụ", subject="Nhạc lý", organize=True)
    assert second.folderId == placed.folderId
    manual = db.create_folder("Sổ tay")
    db.update_session(first.id, folder_id=manual.id, set_folder_id=True)
    assert db.organize_lesson_session(
        first.id, "Nhạc lý", first.title, original_folder_id=placed.folderId, folder_id=None,
    ) is None
    assert db.get_session(first.id).folderId == manual.id


def test_practice_actions_and_targeted_schemas_keep_expansion_available():
    assert infer_teaching_intent("Bài tương tự", {"actionType": "practice"}) == TeachingIntent.PRACTICE
    assert infer_teaching_intent("Trình bày trên bảng", {"actionType": "solve_problem"}) == TeachingIntent.SOLVE_PROBLEM
    initial = available_tools(openai_agent.TOOL_SCHEMAS, {"board"}, True, intent=TeachingIntent.WHY_QUESTION)
    expanded = available_tools(openai_agent.TOOL_SCHEMAS, {"board"}, True, intent=TeachingIntent.WHY_QUESTION, expanded={"board"})
    assert {tool["function"]["name"] for tool in initial} == {
        "get_selection", "inspect_board_visual", "list_documents", "search_documents", "load_tools",
    }
    assert "annotate_selection" in {tool["function"]["name"] for tool in expanded}


def test_context_uses_explicit_relationship_and_previous_step_without_page_scan(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "context.db")
    session = db.ensure_default_session()
    page_id = session.activePageId
    first = db.add_element(session.id, page_id, ElementCreate(type="formula", mathSource="x - 2"))
    second = db.add_element(session.id, page_id, ElementCreate(type="formula", mathSource="x - 2 = 0"))
    lecture = db.create_lecture(session.id, page_id, "Phương trình")
    first_step = db.add_lecture_step(lecture.id, LectureStepCreate(
        title="Điều kiện đầu", narration="Chuyển vế ngay sau khi khai triển.", elementIds=[first.id],
    ))
    second_step = db.add_lecture_step(lecture.id, LectureStepCreate(
        title="Phép biến đổi", narration="Hạng tử có hệ số âm.", elementIds=[second.id],
    ))
    db.add_lecture_step(lecture.id, LectureStepCreate(title="Ghi chú không liên quan", narration="Ví dụ khác."))

    def reject_page_scan(*_args, **_kwargs):
        pytest.fail("A selected why question should read by element ID")

    monkeypatch.setattr(db, "get_elements", reject_page_scan)
    context = build_context_block(db, session.id, "Tại sao lại đổi dấu?", {
        "pageId": page_id, "lectureId": lecture.id, "currentStepId": first_step.stepId, "selectedIds": [second.id],
    }, intent=TeachingIntent.WHY_QUESTION)
    assert f"Step linked to selection: {second_step.stepId}" in context
    assert f"Previous step: {first_step.stepId}" in context
    assert f"({second.id}, formula, revision 1): x - 2 = 0" in context
    assert "Ghi chú không liên quan" not in context


def test_runtime_links_visuals_and_tracks_request_cost(tmp_path, monkeypatch):
    db = WhiteboardDB(tmp_path / "teaching.db")
    session = db.ensure_default_session()
    requests = []

    async def broadcast(_event):
        pass

    def stream(mock_request):
        payload = json.loads(mock_request.content)
        requests.append(payload)
        results = [json.loads(message["content"]) for message in payload["messages"] if message["role"] == "tool"]
        tools = {
            1: [("create_lecture", {"title": "Độ dốc"})],
            2: [("add_formula", {"latex": "m = 2"})],
            3: [
                ("add_lecture_step", {"lectureId": results[0]["lectureId"], "title": "Hệ số góc", "narration": "Độ dốc."}),
                ("add_formula", {"latex": "y = 2x"}),
            ] if results else [],
        }.get(len(requests))
        if tools:
            delta = {"tool_calls": [
                {"index": index, "id": f"call-{len(requests)}-{index}", "function": {
                    "name": name, "arguments": json.dumps(arguments),
                }} for index, (name, arguments) in enumerate(tools)
            ]}
            finish = "tool_calls"
        else:
            delta = {"content": "Độ dốc cho biết y tăng bao nhiêu khi x tăng một đơn vị."}
            finish = "stop"
        return httpx.Response(200, text=f"data: {json.dumps({'choices': [{'delta': delta, 'finish_reason': finish}]})}\n\ndata: [DONE]\n\n")

    client = httpx.AsyncClient(transport=httpx.MockTransport(stream))
    monkeypatch.setattr(openai_agent.httpx, "AsyncClient", lambda **_kwargs: client)
    monkeypatch.setattr(openai_agent, "load_llm_config", lambda: {"apiKey": "mock", "maxSteps": 6})
    monkeypatch.setattr(openai_agent, "resolve_api_key", lambda _cfg: "mock")

    async def run():
        agent = openai_agent.OpenAICompatAgentSession(session.id, db, broadcast)
        await agent.enqueue_message("Dạy mình về độ dốc từ đầu.", context={"pageId": session.activePageId})
        await agent._runner
        return agent.last_run_metrics

    metrics = asyncio.run(run())
    lecture = db.get_active_lecture(session.id)
    step, = db.list_lecture_steps(lecture.id)
    assert step.elementIds == [element.id for element in db.get_elements(session.activePageId)]
    assert len(step.elementIds) == 2
    assert metrics["llmRequests"] == 4
    assert metrics["toolsExecuted"] == 4
    assert metrics["firstBoardResultMs"] <= metrics["firstTextMs"] <= metrics["durationMs"]
    assert metrics["intent"] == TeachingIntent.NEW_TOPIC
    assert not {"create_exercise", "ask_student"} & {tool["function"]["name"] for tool in requests[0]["tools"]}
