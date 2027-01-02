"""Compare identical mock-provider tutor journeys against two source trees."""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import httpx

CASES = {
    "definition": ("Số nguyên tố là gì?", []),
    "contextual_why": ("Tại sao chỗ này lại đổi dấu?", []),
    "selected_formula": ("Giải thích công thức này.", []),
    "graph": ("Vẽ đồ thị y = x².", ["add_plot"]),
    "lesson": ("Dạy mình về đạo hàm từ đầu.", ["create_lecture", "add_lecture_step", "add_formula"]),
    "lesson_follow_up": ("Mình vẫn chưa hiểu.", []),
    "answer_check": ("Kiểm tra đáp án giúp mình: 1/2 + 1/4 = 3/4.", ["verify_math_python"]),
    "pdf_region": ("Giải thích vùng PDF được khoanh.", ["search_documents"]),
}
TOOL_GROUPS = {
    "add_plot": "simulation", "create_lecture": "lecture", "add_lecture_step": "lecture",
    "add_formula": "board", "verify_math_python": "compute", "search_documents": "board",
}


def tool_arguments(name, results):
    if name == "add_lecture_step":
        return {"lectureId": results["create_lecture"]["lectureId"], "title": "Độ dốc tức thời", "narration": "Từ tốc độ trung bình tới tốc độ tại một điểm."}
    return {
        "add_plot": {"title": "Parabol", "x": [-2, -1, 0, 1, 2], "series": [{"label": "y = x²", "values": [4, 1, 0, 1, 4]}]},
        "create_lecture": {"title": "Đạo hàm"},
        "add_formula": {"latex": r"f'(x)=\lim_{h\to 0}\frac{f(x+h)-f(x)}{h}"},
        "verify_math_python": {"code": "from fractions import Fraction\nresult = str(Fraction(1, 2) + Fraction(1, 4))"},
        "search_documents": {"query": "đạo hàm"},
    }[name]


def seconds_to_ms(duration):
    return round(duration * 1000, 3)


async def measure(runtime, database, models, db_path, case):
    prompt, plan = CASES[case]
    db = database.WhiteboardDB(db_path)
    session = db.ensure_default_session()
    page = session.activePageId
    selection = {}
    if case != "lesson":
        for i in range(120):
            db.add_element(session.id, page, models.ElementCreate(
                type="stroke", x=i, y=i * 3, points=[[i + j, i * 3 + j % 7] for j in range(40)],
            ))
        lecture = db.create_lecture(session.id, page, "Biến đổi phương trình")
        formula = db.add_element(session.id, page, models.ElementCreate(type="formula", mathSource="x^2 - 5x + 6 = 0"))
        db.add_lecture_step(lecture.id, models.LectureStepCreate(title="Thu gọn", narration="Trừ cùng một số khỏi hai vế."))
        step = db.add_lecture_step(lecture.id, models.LectureStepCreate(
            title="Chuyển vế", narration="Xét quan hệ giữa hai vế của phương trình.", elementIds=[formula.id],
        ))
        if case in {"contextual_why", "selected_formula"}:
            selection = {"selectedIds": [formula.id], "inlineBoard": True}
        elif case == "pdf_region":
            document = db.add_element(session.id, page, models.ElementCreate(type="pdf_page", content="Mẫu sách giáo khoa.pdf"))
            db.save_document_meta("fixture-doc", session.id, "Mẫu sách giáo khoa.pdf", "unused.pdf",
                                  "application/pdf", 1, ["Định nghĩa: đạo hàm đo tốc độ thay đổi tức thời."])
            selection = {"selectedIds": [document.id], "selectedDocument": True, "selectedVisual": True, "inlineBoard": True}
    else:
        lecture, step = None, None

    requests = []
    calls = []
    results = {}
    tool_ms = 0.0
    context_ms = 0.0
    page_reads = 0
    page_ms = 0.0
    first_text_ms = None
    first_board_ms = None
    status = None

    def stream(http_request):
        payload = json.loads(http_request.content)
        model_tools = {tool["function"]["name"] for tool in payload.get("tools", [])}
        requests.append((len(http_request.content), len(model_tools), len(payload["messages"][-1]["content"].encode("utf-8"))))
        next_tool = next((name for name in plan if name not in results), None)
        if next_tool:
            if next_tool not in model_tools:
                name, arguments = "load_tools", {"group": TOOL_GROUPS[next_tool]}
            else:
                name, arguments = next_tool, tool_arguments(next_tool, results)
            calls.append((name, json.dumps(arguments, sort_keys=True, ensure_ascii=False)))
            delta = {"tool_calls": [{"index": 0, "id": f"call-{len(requests)}", "function": {
                "name": name, "arguments": json.dumps(arguments, ensure_ascii=False),
            }}]}
            finish_reason = "tool_calls"
        else:
            delta = {"content": "Phản hồi xác định từ nhà cung cấp mô phỏng."}
            finish_reason = "stop"
        item = {"choices": [{"delta": delta, "finish_reason": finish_reason}]}
        return httpx.Response(200, text=f"data: {json.dumps(item)}\n\ndata: [DONE]\n\n")

    started = perf_counter()

    async def broadcast(event):
        nonlocal first_text_ms, first_board_ms, status
        if event["type"] == "chat_delta" and first_text_ms is None:
            first_text_ms = seconds_to_ms(perf_counter() - started)
        elif event["type"] == "element_added" and first_board_ms is None:
            first_board_ms = seconds_to_ms(perf_counter() - started)
        elif event["type"] in {"chat_done", "chat_error"}:
            status = event.get("status") or event.get("error")

    agent = runtime.OpenAICompatAgentSession(session.id, db, broadcast)
    context = {"pageId": page, **selection}
    if lecture and step:
        context.update({"lectureId": lecture.id, "currentStepId": step.stepId})
    get_elements = db.get_elements
    build_context = agent._build_context_block
    execute = agent._execute_tool

    def measured_page_read(*args, **kwargs):
        nonlocal page_reads, page_ms
        start = perf_counter()
        try:
            return get_elements(*args, **kwargs)
        finally:
            page_reads += 1
            page_ms += seconds_to_ms(perf_counter() - start)

    def measured_context(*args, **kwargs):
        nonlocal context_ms
        start = perf_counter()
        try:
            return build_context(*args, **kwargs)
        finally:
            context_ms += seconds_to_ms(perf_counter() - start)

    async def measured_execute(name, arguments, tool_context):
        nonlocal tool_ms
        start = perf_counter()
        try:
            result = await execute(name, arguments, tool_context)
            if not result.get("ok", "error" not in result):
                raise RuntimeError(f"{name}: {result}")
            results[name] = result
            return result
        finally:
            tool_ms += seconds_to_ms(perf_counter() - start)

    client = httpx.AsyncClient(transport=httpx.MockTransport(stream))
    with (
        patch.object(runtime.httpx, "AsyncClient", return_value=client),
        patch.object(runtime, "load_llm_config", return_value={"apiKey": "mock", "maxSteps": 10}),
        patch.object(runtime, "resolve_api_key", return_value="mock"),
        patch.object(db, "get_elements", measured_page_read),
        patch.object(agent, "_build_context_block", measured_context),
        patch.object(agent, "_execute_tool", measured_execute),
    ):
        started = perf_counter()
        await agent.enqueue_message(prompt, context=context)
        await agent._runner
        completed_ms = seconds_to_ms(perf_counter() - started)
    accepted = {"SUCCESS", "PARTIAL"} if case == "graph" else {"SUCCESS"}
    if status not in accepted or set(results) != set(plan):
        raise RuntimeError(f"{case} completed with {status}; expected {plan}, received {list(results)}")
    return {
        "llmRequests": len(requests), "toolCalls": len(calls), "toolExecutions": len(results),
        "duplicateToolCalls": len(calls) - len(set(calls)), "firstPayloadBytes": requests[0][0],
        "firstToolSchemas": requests[0][1], "firstContextBytes": requests[0][2], "pageReads": page_reads,
        "pageReadsMs": page_ms, "contextMs": context_ms, "toolMs": tool_ms, "firstTextMs": first_text_ms,
        "firstPersistedBoardEventMs": first_board_ms, "completedMs": completed_ms,
        "fullyCompleted": int(status == "SUCCESS"),
    }


async def run(source_tree, repeat):
    sys.path.insert(0, str(source_tree))
    runtime = importlib.import_module("whiteboard.openai_agent")
    database = importlib.import_module("whiteboard.db")
    models = importlib.import_module("whiteboard.models")
    output = {}
    with TemporaryDirectory(prefix="magicboard-benchmark-") as temp:
        for case in CASES:
            measurements = [await measure(runtime, database, models, Path(temp) / f"{case}-{i}.db", case) for i in range(repeat)]
            output[case] = {
                key: median(row[key] for row in measurements) if value is not None else None
                for key, value in measurements[0].items()
            }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--repeat", type=int, default=3, choices=range(1, 11))
    args = parser.parse_args()
    source_tree = args.tree.resolve()
    if not (source_tree / "whiteboard" / "openai_agent.py").is_file():
        parser.error(f"Agent runtime not found in {source_tree}")
    results = asyncio.run(run(source_tree, args.repeat))
    print(json.dumps({"provider": "in-process mock SSE", "browser": False, "runsPerCase": args.repeat, "cases": results}, indent=2))


if __name__ == "__main__":
    main()
