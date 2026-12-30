"""OpenAI-compatible streaming agent loop (DeepSeek / OpenAI / OpenRouter / Ollama / vLLM).

Implements a self-contained async tool-calling loop with SSE streaming,
optional DeepSeek `thinking` / `reasoning_effort` parameters, and direct
WhiteboardDB + WebSocket hub execution (no HTTP loopback latency).
"""

from __future__ import annotations

import asyncio
import base64
import json
import math
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx

from .agent import AgentState, AgentStateMachine
from .agent.context_builder import (
    build_context_block,
    compute_board_revision,
    detect_board_revision_change,
)
from .agent.render_wait import (
    register_and_wait_for_render,
    should_wait_for_render,
)
from .agent.streaming import (
    DeltaFlusher,
    SSEStreamAccumulator,
    parse_sse_data_line,
    turn_separator,
)
from .agent.student_interaction import (
    VALID_RESUME_ACTIONS,
    build_student_resume_payload,
    format_pending_prompt_event,
    format_prompt_resolved_event,
    normalize_prompt_action,
)
from .agent_policy import (
    MUTATION_TOOLS,
    TOOL_GROUPS,
    available_tools,
    history_messages,
    initial_tool_groups,
)
from .agent_skills import load_skill_catalog as _load_skill_catalog
from .context import MEMORY_DIR, MEMORY_FILES
from .db import WhiteboardDB
from .layout import (
    bboxes_overlap,
    element_bbox,
    elements_in_bbox,
    estimate_text_box,
    find_free_spot,
    is_arrow_path_clear,
)
from .llm_config import (
    DEFAULT_LLM_CONFIG,
    ENV_FILE_PATH,
    LLM_CONFIG_PATH,
    load_llm_config,
    mask_llm_config,
    resolve_api_key,
    save_llm_config,
)
from .math_sandbox import run_math_sandbox
from .models import (
    BBox,
    ElementCreate,
    ElementPatch,
    ElementStyle,
    ExplanationBlock,
    LectureStepCreate,
    LectureStepPatch,
    TeacherPointer,
    new_id,
    utc_now_iso,
)
from .pedagogy import TeachingContext, TeachingController, detect_teaching_mode
from .registry import (
    find_simulation_entry,
    load_simulation_registry,
)
from .screenshot import render_elements_fallback_png
from .tools import call_dedup_key, get_tool_spec, validate_tool_args

BroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]


__all__ = [
    "DEFAULT_LLM_CONFIG",
    "ENV_FILE_PATH",
    "LLM_CONFIG_PATH",
    "OpenAICompatAgentSession",
    "load_llm_config",
    "mask_llm_config",
    "resolve_api_key",
    "save_llm_config",
]

SYSTEM_PROMPT = """Bạn là giáo viên trong AI Classroom. Xưng mình – bạn, trả lời tiếng Việt rõ và vừa đủ.
- Dùng ngữ cảnh đi kèm trước khi đọc lại bảng. Chat thuần thì trả lời trực tiếp. Nếu có vùng chọn và cần giải thích trên bảng, đặt một ghi chú cạnh vùng bằng annotate_selection. Giữ nét học sinh.
- Chỉ đọc ảnh khi chữ viết tay hoặc hình chưa có mô tả. Với phép tính dài hoặc cần kiểm tra đơn vị, dùng verify_math_python. Nếu cần nhóm công cụ chưa hiện, gọi load_tools đúng nhóm.
- Dạy trên bảng thì gắn nội dung ngắn với bước bài giảng. Ghi công thức thuần LaTeX vào add_formula, dùng $…$ hoặc $$…$$ trong Markdown. Ưu tiên trả lời gọn trong chat khi đã viết đầy đủ trên bảng.
- Chọn mô phỏng có sẵn theo mục tiêu quan sát. Tra danh mục khi chưa biết đúng mã hoặc tham số. Matter.js dùng cho chuyển động 2D, Mafs dùng cho hàm số, vector, dao động và sóng, `code-trace` cho thuật toán từng bước (`code`, `steps`), `flashcard-audio` cho từ vựng và phát âm (`cards`). Chèn một mô phỏng với trạng thái đầu có ý nghĩa. Dùng set_simulation_params để đổi mô phỏng đang có, hoặc simulationActions trong add_lecture_step để tạo nút thử.
- Câu hỏi liên kết sẽ được cập nhật từ câu trả lời cuối. Nếu công cụ lỗi, sửa tham số đúng chỗ hoặc giải thích phần còn thiếu, tránh lặp lệnh giống hệt."""

from .agent_tool_schemas import TOOL_SCHEMAS


@dataclass
class OpenAIPendingRequest:
    request_id: str
    user_msg_id: str
    raw_prompt: str
    full_prompt: str
    context: dict[str, Any]
    attachments: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)


class OpenAICompatAgentSession:
    """Async streaming OpenAI-compatible agent loop with direct Whiteboard tool execution."""

    def __init__(
        self,
        session_id: str,
        db: WhiteboardDB,
        broadcast: BroadcastFn,
        hub: Any | None = None,
    ) -> None:
        self.session_id = session_id
        self.db = db
        self.broadcast = broadcast
        self.hub = hub
        self.state_machine = AgentStateMachine()
        self.status: str = AgentState.IDLE.value
        self.status_message: str = "Sẵn sàng."
        self.active_request: OpenAIPendingRequest | None = None
        self.active_assistant_msg_id: str | None = None
        self.active_text_buf: str = ""
        self.queue: deque[OpenAIPendingRequest] = deque()
        self.seen_request_ids: OrderedDict[str, None] = OrderedDict()
        self.last_activity: str = utc_now_iso()
        self.last_error: str | None = None
        self.current_task: dict[str, Any] | None = None
        self._runner: asyncio.Task[None] | None = None

    def snapshot(self) -> dict[str, Any]:
        cfg = load_llm_config()
        active_prompt = self.db.get_active_pending_prompt(self.session_id)
        return {
            "sessionId": self.session_id,
            "provider": "openai_compat",
            "model": cfg.get("model"),
            "baseUrl": cfg.get("baseUrl"),
            "hasApiKey": bool(resolve_api_key(cfg)),
            "conversationId": None,
            "workspacePath": "",
            "pid": None,
            "running": bool(resolve_api_key(cfg)),
            "status": self.status,
            "state": self.state_machine.current_state.value,
            "statusMessage": self.status_message,
            "activeRequestId": self.active_request.request_id if self.active_request else None,
            "activeRunId": self.state_machine.active_run_id,
            "activePrompt": active_prompt,
            "queueLength": len(self.queue),
            "queuedRequests": [{"requestId": q.request_id, "prompt": q.raw_prompt[:120]} for q in list(self.queue)],
            "lastActivity": self.last_activity,
            "lastError": self.last_error,
            "currentTask": self.current_task,
        }

    async def set_status(
        self,
        status: str,
        message: str | None = None,
        task: dict[str, Any] | None = None,
        *,
        run_id: str | None = None,
        request_id: str | None = None,
        force: bool = False,
    ) -> bool:
        applied = self.state_machine.transition(
            status,
            run_id=run_id,
            request_id=request_id,
            force=force,
        )
        if not applied:
            return False
        self.status = status
        self.status_message = message or status
        self.last_activity = utc_now_iso()
        if task is not None:
            self.current_task = task
        elif status in ("IDLE", "READY", "COMPLETED", "CANCELLED"):
            self.current_task = None
        await self.broadcast({"type": "classroom_status", "agent": self.snapshot()})
        return True

    async def ensure_started(self, resume: bool = True) -> bool:
        del resume
        cfg = load_llm_config()
        if not resolve_api_key(cfg):
            self.last_error = "Chưa có API Key. Hãy mở Cài đặt AI để nhập API Key (hoặc đặt biến môi trường DEEPSEEK_API_KEY)."
            await self.set_status("ERROR", self.last_error)
            return False
        self.last_error = None
        await self.set_status("READY", f"Sẵn sàng ({cfg.get('model')}).")
        return True

    def _build_context_block(self, user_prompt: str, context: dict[str, Any]) -> str:
        return build_context_block(self.db, self.session_id, user_prompt, context)

    async def enqueue_message(
        self,
        raw_prompt: str,
        *,
        request_id: str | None = None,
        context: dict[str, Any] | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        rid = request_id or new_id("req")
        if rid in self.seen_request_ids:
            return {"ok": True, "deduplicated": True, "requestId": rid, "agent": self.snapshot()}
        self.seen_request_ids[rid] = None
        if len(self.seen_request_ids) > 500:
            self.seen_request_ids.popitem(last=False)

        ctx = dict(context or {})
        atts = list(attachments or [])
        if atts and "attachments" not in ctx:
            ctx["attachments"] = atts
        user_msg = self.db.add_chat_message(
            self.session_id,
            role="user",
            content=raw_prompt,
            request_id=rid,
            status="completed",
            context=ctx,
            attachments=atts,
        )
        await self.broadcast({"type": "chat_message", "sessionId": self.session_id, "message": user_msg})

        req = OpenAIPendingRequest(
            request_id=rid,
            user_msg_id=user_msg["id"],
            raw_prompt=raw_prompt,
            full_prompt=self._build_context_block(raw_prompt, ctx),
            context=ctx,
            attachments=attachments or [],
        )
        self.queue.append(req)
        if self.status == "WAITING_FOR_STUDENT" or self.state_machine.current_state == AgentState.WAITING_FOR_STUDENT:
            await self.broadcast({"type": "classroom_status", "agent": self.snapshot()})
        elif not self._runner or self._runner.done():
            self._runner = asyncio.create_task(self._pump_queue())
        else:
            await self.set_status(self.status, f"Đã xếp hàng ({len(self.queue)} chờ)…")
        return {"ok": True, "requestId": rid, "userMessage": user_msg, "agent": self.snapshot()}

    async def _pump_queue(self) -> None:
        while self.queue:
            if self.status == "WAITING_FOR_STUDENT" or self.state_machine.current_state == AgentState.WAITING_FOR_STUDENT:
                break
            req = self.queue.popleft()
            await self._run_request(req)
            if self.status == "WAITING_FOR_STUDENT" or self.state_machine.current_state == AgentState.WAITING_FOR_STUDENT:
                break

    async def _run_request(self, req: OpenAIPendingRequest) -> None:
        cfg = load_llm_config()
        api_key = resolve_api_key(cfg)
        base_url = str(cfg.get("baseUrl") or "https://api.deepseek.com").rstrip("/")
        model = str(cfg.get("model") or "deepseek-flash")
        run_id = new_id("run")

        if self.status == "WAITING_FOR_STUDENT" or self.state_machine.current_state == AgentState.WAITING_FOR_STUDENT:
            self.queue.appendleft(req)
            return

        self.active_request = req
        self.active_text_buf = ""
        assistant_msg = self.db.add_chat_message(
            self.session_id,
            role="assistant",
            content="",
            request_id=req.request_id,
            status="streaming",
            context=req.context,
        )
        self.active_assistant_msg_id = assistant_msg["id"]
        paused_for_student = False
        paused_question = ""
        try:
            await self.broadcast({"type": "chat_message", "sessionId": self.session_id, "message": assistant_msg})

            if not api_key:
                err = "Chưa cấu hình API Key. Hãy bấm biểu tượng Cài đặt AI để nhập key (hoặc đặt DEEPSEEK_API_KEY)."
                self.db.update_chat_message(assistant_msg["id"], status="error", error=err)
                await self.broadcast(
                    {
                        "type": "chat_error",
                        "sessionId": self.session_id,
                        "messageId": assistant_msg["id"],
                        "requestId": req.request_id,
                        "error": err,
                    }
                )
                self.last_error = err
                self.active_request = None
                self.active_assistant_msg_id = None
                await self.set_status("ERROR", err, run_id=run_id, request_id=req.request_id)
                return

            max_steps = max(1, min(int(cfg.get("maxSteps") or 10), 20))
            started_at = time.monotonic()
            await self.set_status("PROCESSING", f"Đang gọi {model}…", run_id=run_id, request_id=req.request_id)

            adaptive_tools = cfg.get("adaptiveTools", True) is not False
            tool_context = {**req.context, "_agentSupportsVision": bool(cfg.get("supportsVision"))}
            tool_groups = initial_tool_groups(req.raw_prompt, req.context)
            turns = self.db.get_chat_history_before(self.session_id, req.user_msg_id)
            teaching_mode = detect_teaching_mode(
                req.raw_prompt,
                has_pending_prompt=bool(req.context.get("pendingPromptId")),
                has_selection=bool(req.context.get("selectionBox") or req.context.get("selectedIds")),
            )
            teaching_ctrl = TeachingController()
            teaching_ctx = TeachingContext(
                mode=teaching_mode,
                current_step=str(req.context.get("currentStepId") or ""),
                relevant_element_ids=[str(x) for x in (req.context.get("selectedIds") or []) if x][:12],
                pending_question=str(req.context.get("originalQuestion") or ""),
                hint_level=int(req.context.get("hintLevel") or 0),
                allow_full_solution=teaching_ctrl.is_explicit_full_solution_request(req.raw_prompt),
            )
            pedagogy_directive = teaching_ctrl.build_pedagogy_directive(teaching_ctx)
            system_content = f"{SYSTEM_PROMPT}\n\n{pedagogy_directive}" if pedagogy_directive else SYSTEM_PROMPT
            messages: list[dict[str, Any]] = [
                {"role": "system", "content": system_content},
                *history_messages(turns),
                {"role": "user", "content": req.full_prompt},
            ]

            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }
            endpoint = f"{base_url}/chat/completions"
            temperature = float(cfg["temperature"]) if cfg.get("temperature") is not None else 0.3
            answered_qids: set[str] = set()
            completed_calls: dict[tuple[str, str, int], str] = {}
            state_revision = 0
            executed_tools = 0
            tool_budget = min(24, max_steps * 4)
            finish_next = False
            reason_for_final = ""
            flusher = DeltaFlusher(interval_seconds=0.075)
            init_page_id = str(req.context.get("pageId") or "")
            initial_board_rev = (
                compute_board_revision(self.db.get_elements(init_page_id), page_id=init_page_id)
                if init_page_id
                else None
            )
            transient_statuses = {429, 502, 503, 504}
            hit_step_limit = False

            async with httpx.AsyncClient(timeout=120.0) as client:
                for step_idx in range(max_steps + 1):
                    if step_idx > 0 and init_page_id and initial_board_rev is not None:
                        current_board_rev = compute_board_revision(
                            self.db.get_elements(init_page_id), page_id=init_page_id
                        )
                        drift = detect_board_revision_change(initial_board_rev, current_board_rev)
                        if drift["changed"]:
                            initial_board_rev = current_board_rev
                            messages.append(
                                {
                                    "role": "system",
                                    "content": (
                                        f"Bảng trắng vừa được cập nhật (boardRevision: {current_board_rev}). "
                                        "Hãy cân nhắc gọi get_board_state nếu cần xem thay đổi mới của học sinh."
                                    ),
                                }
                            )
                    force_final = finish_next or step_idx == max_steps
                    round_tools = available_tools(TOOL_SCHEMAS, tool_groups, adaptive_tools)
                    offered = {tool["function"]["name"] for tool in round_tools}
                    payload: dict[str, Any] = {
                        "model": model,
                        "messages": messages,
                        "temperature": temperature,
                        "stream": True,
                    }
                    if not force_final:
                        payload["tools"] = round_tools
                        payload["tool_choice"] = "auto"
                    else:
                        messages.append(
                            {
                                "role": "system",
                                "content": (reason_for_final or "Đã đạt giới hạn bước gọi công cụ.") + " Hãy tổng hợp kết quả hiện có và nêu phần chưa làm được.",
                            }
                        )
                    if cfg.get("thinkingEnabled") and "deepseek" in model.lower():
                        payload["thinking"] = {"type": "enabled"}
                        effort = str(cfg.get("reasoningEffort") or "high")
                        if effort in ("low", "medium", "high"):
                            payload["reasoning_effort"] = effort

                    acc = SSEStreamAccumulator()
                    round_has_content = False

                    for attempt in range(3):
                        acc.reset()
                        round_has_content = False
                        try:
                            async with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
                                if resp.status_code in transient_statuses and attempt < 2:
                                    await resp.aread()
                                    await self.set_status("PROCESSING", f"API tạm bận (HTTP {resp.status_code}), đang thử lại…")
                                    await asyncio.sleep(0.8 * (2**attempt))
                                    continue
                                if resp.status_code >= 400:
                                    body = (await resp.aread()).decode("utf-8", errors="replace")[:400]
                                    raise RuntimeError(f"API trả về HTTP {resp.status_code}: {body}")

                                async for line in resp.aiter_lines():
                                    is_done, chunk = parse_sse_data_line(line)
                                    if is_done:
                                        acc.stream_done = True
                                        break
                                    if not chunk:
                                        continue
                                    choices = chunk.get("choices") or []
                                    if not choices:
                                        continue
                                    c_tok, _r_tok, first_reasoning = acc.ingest_choice(choices[0])
                                    if first_reasoning:
                                        await self.set_status("PROCESSING", f"Đang suy luận ({model})…")

                                    if c_tok:
                                        if not round_has_content:
                                            sep = turn_separator(self.active_text_buf, c_tok)
                                            if sep:
                                                self.active_text_buf += sep
                                                flusher.push(sep)
                                            if c_tok.strip():
                                                round_has_content = True
                                        self.active_text_buf += c_tok
                                        flusher.push(c_tok)
                                        now = time.monotonic()
                                        if flusher.should_flush(now):
                                            await self.broadcast({
                                                "type": "chat_delta",
                                                "sessionId": self.session_id,
                                                "messageId": assistant_msg["id"],
                                                "requestId": req.request_id,
                                                "delta": flusher.take(now),
                                                "content": self.active_text_buf,
                                            })
                            if not acc.stream_done and acc.finish_reason is None:
                                raise httpx.RemoteProtocolError("Luồng phản hồi kết thúc trước khi hoàn tất.")
                            break
                        except httpx.TransportError:
                            if acc.emitted_before_error or attempt >= 2:
                                raise
                            await self.set_status("PROCESSING", "Mất kết nối tạm thời, đang thử lại…")
                            await asyncio.sleep(0.8 * (2**attempt))

                    if messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
                        messages[-1]["content"] = "[Ảnh bảng đã cung cấp ở lượt công cụ trước.]"

                    trailing_delta = flusher.drain()
                    if trailing_delta:
                        await self.broadcast({
                            "type": "chat_delta",
                            "sessionId": self.session_id,
                            "messageId": assistant_msg["id"],
                            "requestId": req.request_id,
                            "delta": trailing_delta,
                            "content": self.active_text_buf,
                        })

                    finish_reason = acc.finish_reason
                    if finish_reason == "length" and (force_final or not acc.tool_calls_map):
                        raise RuntimeError("Model đã chạm giới hạn độ dài phản hồi.")
                    if force_final or not acc.tool_calls_map:
                        if force_final:
                            hit_step_limit = True
                        break

                    # Execute requested tool calls and continue agent loop
                    assistant_tool_msg: dict[str, Any] = {
                        "role": "assistant",
                        "content": acc.content_text or "",
                        "tool_calls": [],
                    }
                    if acc.reasoning_parts:
                        assistant_tool_msg["reasoning_content"] = acc.reasoning_text

                    ordered_tcs = acc.ordered_tool_calls()
                    for tc in ordered_tcs:
                        tc["id"] = tc["id"] or new_id("call")
                        tc_id = tc["id"]
                        assistant_tool_msg["tool_calls"].append(
                            {
                                "id": tc_id,
                                "type": "function",
                                "function": {"name": tc["name"], "arguments": tc["arguments"] or "{}"},
                            }
                        )
                    messages.append(assistant_tool_msg)

                    pending_vision_images: list[str] = []
                    actionable = False
                    for tc_idx, tc in enumerate(ordered_tcs):
                        tc_name = tc["name"]
                        status_code = "RUNNING_PYTHON" if tc_name == "verify_math_python" else "WRITING"
                        await self.set_status(
                            status_code,
                            f"Đang thực thi {tc_name} (bước {step_idx + 1}/{max_steps})…",
                            run_id=run_id,
                            request_id=req.request_id,
                        )
                        try:
                            if finish_reason == "length":
                                raise ValueError("Lượt sinh lệnh bị cắt. Hãy thử từng lệnh ngắn hơn.")
                            args = json.loads(tc["arguments"] or "{}")
                            if not isinstance(args, dict):
                                raise TypeError("Tool arguments must be a JSON object")
                        except (json.JSONDecodeError, TypeError, ValueError) as exc:
                            actionable = True
                            result = {"ok": False, "error": f"Chưa thực thi {tc_name}: {exc}"}
                        else:
                            spec = get_tool_spec(tc_name)
                            dedup_key = call_dedup_key(tc_name, args, state_revision)
                            if tc_name not in offered:
                                result = {"ok": False, "error": "Công cụ chưa được mở trong lượt này. Gọi load_tools nếu cần."}
                                actionable = True
                            elif tc_name == "load_tools":
                                group = args.get("group")
                                if not isinstance(group, str) or group not in TOOL_GROUPS:
                                    result = {"ok": False, "error": "Nhóm công cụ không hợp lệ."}
                                    actionable = True
                                elif group in tool_groups:
                                    result = {"ok": True, "note": "Nhóm này đã được mở."}
                                else:
                                    tool_groups.add(group)
                                    result = {"ok": True, "tools": TOOL_GROUPS[group]}
                                    actionable = True
                            elif dedup_key is not None and dedup_key in completed_calls:
                                result = {
                                    "ok": True,
                                    "note": "Lệnh đã thành công, dùng kết quả trước đó.",
                                    "previousToolCallId": completed_calls[dedup_key],
                                }
                            elif executed_tools >= tool_budget:
                                result = {"ok": False, "error": "Đã đạt giới hạn số lệnh công cụ cho câu hỏi này."}
                            else:
                                valid, validation_err = validate_tool_args(tc_name, args)
                                if not valid:
                                    result = {"ok": False, "error": validation_err}
                                    actionable = True
                                else:
                                    executed_tools += 1
                                    actionable = True
                                    exec_context = dict(tool_context)
                                    exec_context["_run_id"] = run_id
                                    if spec is not None and spec.pauses_execution:
                                        skipped_tools = [
                                            {"id": s["id"], "name": s["name"]}
                                            for s in ordered_tcs[tc_idx + 1 :]
                                        ]
                                        exec_context["_request_id"] = req.request_id
                                        exec_context["_tool_call_id"] = tc["id"]
                                        exec_context["_skipped_tools"] = skipped_tools
                                        exec_context["_messages_tail"] = messages[-6:]
                                    result = await self._execute_tool(tc_name, args, exec_context)
                                    if result.get("ok", "error" not in result):
                                        if dedup_key is not None:
                                            completed_calls[dedup_key] = tc["id"]
                                        if tc_name in MUTATION_TOOLS:
                                            state_revision += 1
                                            if init_page_id:
                                                initial_board_rev = compute_board_revision(
                                                    self.db.get_elements(init_page_id), page_id=init_page_id
                                                )
                                    if tc_name == "answer_question" and result.get("ok") and args.get("questionId"):
                                        answered_qids.add(str(args["questionId"]))
                                    if result.get("_visionImageDataUrl"):
                                        img_url = result.pop("_visionImageDataUrl")
                                        if cfg.get("supportsVision"):
                                            pending_vision_images.append(img_url)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                        })
                        if (
                            result.get("ok")
                            and get_tool_spec(tc_name) is not None
                            and get_tool_spec(tc_name).pauses_execution
                        ):
                            paused_for_student = True
                            paused_question = str(result.get("question") or args.get("question") or "").strip()
                            for skipped_tc in ordered_tcs[tc_idx + 1 :]:
                                messages.append({
                                    "role": "tool",
                                    "tool_call_id": skipped_tc["id"],
                                    "content": json.dumps(
                                        {"ok": False, "skipped": True, "reason": "paused_for_student"},
                                        ensure_ascii=False,
                                        separators=(",", ":"),
                                    ),
                                })
                            break
                    if paused_for_student:
                        break
                    if not actionable or executed_tools >= tool_budget:
                        finish_next = True
                        reason_for_final = "Đã tới giới hạn lệnh hoặc chỉ còn thao tác lặp lại."
                    if pending_vision_images:
                        vision_content: list[dict[str, Any]] = [
                            {"type": "text", "text": "Ảnh chụp bảng trắng vừa yêu cầu từ inspect_board_visual:"}
                        ]
                        for img_url in pending_vision_images[:2]:
                            vision_content.append({"type": "image_url", "image_url": {"url": img_url}})
                        messages.append({"role": "user", "content": vision_content})
                    await self._glide_pointer(0, 0, "", page_id="", visible=False, pause=0.0)

            dur = round(time.monotonic() - started_at, 2)
            if paused_for_student:
                final_text = self.active_text_buf.strip() or paused_question or "Đang chờ câu trả lời của bạn."
                row = self.db.update_chat_message(
                    assistant_msg["id"],
                    content=final_text,
                    status="completed",
                    duration_seconds=dur,
                )
                await self.broadcast(
                    {
                        "type": "chat_done",
                        "sessionId": self.session_id,
                        "message": row,
                        "requestId": req.request_id,
                        "status": "WAITING_FOR_STUDENT",
                        "durationSeconds": dur,
                    }
                )
                self.last_error = None
                return

            final_text = self.active_text_buf.strip()
            if not final_text and hit_step_limit:
                final_text = "Đã đạt giới hạn bước gọi công cụ. Bạn hãy kiểm tra kết quả đã cập nhật trên bảng."
            row = self.db.update_chat_message(
                assistant_msg["id"],
                content=final_text or "Đã hoàn thành.",
                status="completed",
                duration_seconds=dur,
            )
            await self.broadcast(
                {
                    "type": "chat_done",
                    "sessionId": self.session_id,
                    "message": row,
                    "requestId": req.request_id,
                    "status": "SUCCESS",
                    "durationSeconds": dur,
                }
            )
            req_qid = str(req.context["questionId"]) if req.context.get("questionId") else None
            if req_qid and req_qid not in answered_qids and final_text:
                await self._answer_question(req_qid, final_text)
            self.last_error = None
            await self.set_status("IDLE", "Sẵn sàng.", run_id=run_id, request_id=req.request_id)
        except asyncio.CancelledError:
            self.db.update_chat_message(assistant_msg["id"], status="cancelled", content=self.active_text_buf)
            await self.broadcast(
                {
                    "type": "chat_cancelled",
                    "sessionId": self.session_id,
                    "messageId": assistant_msg["id"],
                    "requestId": req.request_id,
                }
            )
            await self.set_status("CANCELLED", "Đã hủy tác vụ.", run_id=run_id, request_id=req.request_id, force=True)
            raise
        except Exception as exc:  # noqa: BLE001 - Top-level request boundary surfaces failure to chat UI
            err_msg = str(exc)
            self.last_error = err_msg
            self.db.update_chat_message(
                assistant_msg["id"],
                status="error",
                content=self.active_text_buf,
                error=err_msg,
            )
            await self.broadcast(
                {
                    "type": "chat_error",
                    "sessionId": self.session_id,
                    "messageId": assistant_msg["id"],
                    "requestId": req.request_id,
                    "error": err_msg,
                }
            )
            await self.set_status("ERROR", err_msg[:180], run_id=run_id, request_id=req.request_id)
        finally:
            self.active_request = None
            self.active_assistant_msg_id = None
            self.active_text_buf = ""
            await self._glide_pointer(0, 0, "", page_id=str(req.context.get("pageId") or ""), visible=False, pause=0.0)

    async def _glide_pointer(
        self,
        x: float,
        y: float,
        label: str,
        *,
        page_id: str = "",
        visible: bool = True,
        pause: float = 0.12,
    ) -> None:
        ptr = TeacherPointer(pageId=page_id, x=x, y=y, visible=visible, label=label, color="#2563eb")
        await self.broadcast({"type": "teacher_pointer", "pointer": ptr.model_dump()})
        if visible and pause > 0:
            await asyncio.sleep(pause)

    async def _execute_tool(self, name: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        sess = self.db.get_session(self.session_id)
        pid = context.get("pageId") or sess.activePageId
        if not pid:
            pages = self.db.list_pages(sess.id)
            pid = pages[0].id if pages else self.db.create_page(sess.id).id

        try:
            if name == "get_board_state":
                limit = max(1, min(40, int(args.get("limit") or 16)))
                selected = set(context.get("selectedIds") or ())
                elements = [el for el in self.db.get_elements(pid) if not el.hidden]
                if args.get("kind"):
                    elements = [el for el in elements if el.type == args["kind"]]
                elements.sort(key=lambda el: (el.id in selected, el.updatedAt), reverse=True)
                return {
                    "pageId": pid,
                    "count": len(elements),
                    "truncated": len(elements) > limit,
                    "elements": [
                        {
                            "id": el.id, "type": el.type, "x": round(el.x), "y": round(el.y),
                            "content": str(el.mathSource or el.meta.get("title") or el.content)[:140],
                            **({"simKey": el.meta.get("simKey")} if el.type == "simulation" else {}),
                        }
                        for el in elements[:limit]
                    ],
                }

            if name in ("add_formula", "add_text", "add_sticky"):
                existing = self.db.get_elements(pid)
                if name == "add_formula":
                    src = str(args.get("latex") or "")
                    w, h = 420.0, 88.0
                    el_type = "formula"
                    stroke = str(args.get("strokeColor") or "#7c3aed")
                    fill = str(args.get("fillColor") or "transparent")
                    fsize = float(args.get("fontSize") or 22.0)
                    math_src: str | None = src
                elif name == "add_text":
                    src = str(args.get("text") or "")
                    w, h = estimate_text_box(src, float(args.get("fontSize") or 18.0))
                    el_type = "text"
                    stroke = str(args.get("strokeColor") or "#0f172a")
                    fill = "transparent"
                    fsize = float(args.get("fontSize") or 18.0)
                    math_src = None
                else:
                    src = str(args.get("text") or "")
                    w = 390.0
                    lines = max(3, sum(max(1, len(ln) // 36 + 1) for ln in src.splitlines()) or 3)
                    h = float(min(380, max(124, lines * 30 + 48)))
                    el_type = "sticky"
                    stroke = str(args.get("strokeColor") or "#2563eb")
                    fill = str(args.get("fillColor") or "#eff6ff")
                    fsize = 15.0
                    math_src = None

                if args.get("x") is not None and args.get("y") is not None:
                    req_x, req_y = float(args["x"]), float(args["y"])
                    trial = BBox(x=req_x, y=req_y, width=w, height=h)
                    obstacles = [element_bbox(e) for e in existing if not e.hidden and e.type != "pdf_page"]
                    if any(bboxes_overlap(trial, b, padding=20.0) for b in obstacles):
                        px, py = find_free_spot(existing, w, h, anchor=trial, padding=34.0)
                    else:
                        px, py = req_x, req_y
                else:
                    anchor_raw = args.get("autoPlaceNear") or context.get("selectionBox")
                    anchor = BBox(**anchor_raw) if isinstance(anchor_raw, dict) else None
                    if anchor is None:
                        sel_ids = set(context.get("selectedIds", sess.selectionIds))
                        sel_els = [e for e in existing if e.id in sel_ids]
                        if sel_els:
                            anchor = element_bbox(sel_els[0])
                    px, py = find_free_spot(existing, w, h, anchor=anchor, padding=34.0)

                label_map = {
                    "add_formula": "AI đang viết công thức…",
                    "add_text": "AI đang viết bài…",
                    "add_sticky": "AI đang tạo ghi chú…",
                }
                await self._glide_pointer(px, py, label_map.get(name, "AI đang viết…"), page_id=pid)
                el = ElementCreate(
                    type=el_type,
                    author="agent",
                    x=px,
                    y=py,
                    width=w,
                    height=h,
                    content=src,
                    mathSource=math_src,
                    style=ElementStyle(strokeColor=stroke, fillColor=fill, strokeWidth=2.0, fontSize=fsize),
                )
                saved = self.db.add_element(self.session_id, pid, el)
                ack = await self._broadcast_element_and_wait(
                    "element_added",
                    saved,
                    tool_name=name,
                    context=context,
                )
                return {"ok": True, "elementId": saved.id, "x": px, "y": py, **ack}

            if name == "annotate_selection":
                existing = self.db.get_elements(pid)
                note_text = str(args.get("noteText") or "").strip()
                if not note_text:
                    return {"ok": False, "error": "noteText không được để trống."}
                sel_ids = set(context.get("selectedIds", sess.selectionIds))
                anchor_raw = context.get("selectionBox")
                anchor = BBox(**anchor_raw) if isinstance(anchor_raw, dict) else None
                if anchor is None:
                    sel_els = [e for e in existing if e.id in sel_ids]
                    if sel_els:
                        min_x = min(e.x for e in sel_els)
                        min_y = min(e.y for e in sel_els)
                        max_x = max(e.x + max(e.width, 80.0) for e in sel_els)
                        max_y = max(e.y + max(e.height, 40.0) for e in sel_els)
                        anchor = BBox(x=min_x, y=min_y, width=max_x - min_x, height=max_y - min_y)

                formula_latex = str(args.get("formulaLatex") or "").strip()
                w = 390.0
                lines = max(3, sum(max(1, len(ln) // 36 + 1) for ln in note_text.splitlines()) or 3)
                h = float(min(380, max(126, lines * 30 + 52)))
                total_h = h + (88.0 if formula_latex else 0.0)
                px, py = find_free_spot(existing, w, total_h, anchor=anchor, padding=36.0)

                await self._glide_pointer(px, py, "AI đang ghi chú giải thích…", page_id=pid)
                sticky_el = ElementCreate(
                    pageId=pid,
                    type="sticky",
                    author="agent",
                    x=px,
                    y=py,
                    width=w,
                    height=h,
                    content=note_text,
                    style=ElementStyle(
                        strokeColor="#0284c7",
                        fillColor=str(args.get("fillColor") or "#f0f9ff"),
                        strokeWidth=2.0,
                        fontSize=14.5,
                    ),
                )
                saved_note = self.db.add_element(self.session_id, pid, sticky_el)
                await self.broadcast({"type": "element_added", "element": saved_note.model_dump()})
                created_ids = [saved_note.id]

                if args.get("drawArrow", True) and anchor is not None:
                    # Connect nearest edge of anchor to nearest edge of note only when short & unobstructed
                    if px >= anchor.x + anchor.width:
                        x1, y1 = anchor.x + anchor.width + 6, anchor.y + anchor.height / 2
                        x2, y2 = px - 6, py + min(h / 2, 70.0)
                    elif px + w <= anchor.x:
                        x1, y1 = anchor.x - 6, anchor.y + anchor.height / 2
                        x2, y2 = px + w + 6, py + min(h / 2, 70.0)
                    elif py >= anchor.y + anchor.height:
                        x1, y1 = anchor.x + anchor.width / 2, anchor.y + anchor.height + 6
                        x2, y2 = px + w / 2, py - 6
                    else:
                        x1, y1 = anchor.x + anchor.width / 2, anchor.y - 6
                        x2, y2 = px + w / 2, py + h + 6

                    dist = math.hypot(x2 - x1, y2 - y1)
                    ignore = sel_ids | {saved_note.id}
                    if dist <= 360.0 and is_arrow_path_clear(x1, y1, x2, y2, existing, ignore_ids=ignore):
                        await self._glide_pointer(x2, y2, "AI đang nối mũi tên…", page_id=pid, pause=0.2)
                        arrow_el = ElementCreate(
                            pageId=pid,
                            type="arrow",
                            author="agent",
                            x=min(x1, x2),
                            y=min(y1, y2),
                            width=max(abs(x2 - x1), 8.0),
                            height=max(abs(y2 - y1), 8.0),
                            points=[[x1, y1], [x2, y2]],
                            style=ElementStyle(strokeColor="#ea580c", strokeWidth=2.2),
                        )
                        saved_arrow = self.db.add_element(self.session_id, pid, arrow_el)
                        await self.broadcast({"type": "element_added", "element": saved_arrow.model_dump()})
                        created_ids.append(saved_arrow.id)

                if formula_latex:
                    fx, fy = px, py + h + 14
                    await self._glide_pointer(fx, fy, "AI đang viết công thức…", page_id=pid, pause=0.2)
                    f_el = ElementCreate(
                        pageId=pid,
                        type="formula",
                        author="agent",
                        x=fx,
                        y=fy,
                        width=w,
                        height=70.0,
                        content=formula_latex,
                        mathSource=formula_latex,
                        style=ElementStyle(strokeColor="#1d4ed8", fillColor="#eff6ff", strokeWidth=1.5, fontSize=18.0),
                    )
                    saved_f = self.db.add_element(self.session_id, pid, f_el)
                    await self.broadcast({"type": "element_added", "element": saved_f.model_dump()})
                    created_ids.append(saved_f.id)

                return {"ok": True, "elementIds": created_ids, "noteId": saved_note.id, "x": px, "y": py}

            if name == "add_plot":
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
                existing = self.db.get_elements(pid)
                px, py = find_free_spot(existing, 600, 380)
                await self._glide_pointer(px, py, "AI đang dựng đồ thị…", page_id=pid)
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
                saved = self.db.add_element(self.session_id, pid, el)
                await self.broadcast({"type": "element_added", "element": saved.model_dump()})
                return {"ok": True, "elementId": saved.id}

            if name == "get_simulation_catalog":
                registry = load_simulation_registry()
                subj_filter = str(args.get("subject") or "").strip().lower()
                items = []
                for comp in registry.get("components") or []:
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
                            "defaultParams": comp.get("defaultParams") or {},
                            "goal": comp.get("goal") or "",
                        }
                    )
                return {"ok": True, "count": len(items), "simulations": items}

            if name == "verify_math_python":
                code = str(args.get("code") or "")
                res = await run_math_sandbox(code)
                if args.get("purpose"):
                    res["purpose"] = str(args["purpose"])
                return res

            if name == "inspect_board_visual":
                elements = self.db.get_elements(pid)
                region_box: BBox | None = None
                if all(k in args and args[k] is not None for k in ("x", "y", "width", "height")):
                    region_box = BBox(
                        x=float(args["x"]),
                        y=float(args["y"]),
                        width=max(float(args["width"]), 20.0),
                        height=max(float(args["height"]), 20.0),
                    )
                elif isinstance(context.get("selectionBox"), dict):
                    sb = context["selectionBox"]
                    region_box = BBox(
                        x=float(sb["x"]),
                        y=float(sb["y"]),
                        width=max(float(sb["width"]), 20.0),
                        height=max(float(sb["height"]), 20.0),
                    )
                scoped = elements_in_bbox(elements, region_box, margin=12.0) if region_box else elements
                visual: dict[str, str] = {}
                if context.get("_agentSupportsVision"):
                    def render_image() -> str:
                        with TemporaryDirectory(prefix="whiteboard-vision-") as directory:
                            path = render_elements_fallback_png(
                                elements, region_box, width=960, height=540, output_path=Path(directory) / "region.png"
                            )
                            return base64.b64encode(path.read_bytes()).decode("ascii")

                    b64 = await asyncio.to_thread(render_image)
                    visual["_visionImageDataUrl"] = f"data:image/png;base64,{b64}"
                else:
                    visual["imageNote"] = "Model này nhận dữ liệu chữ của bảng. Ảnh chỉ dùng với model hỗ trợ ảnh."
                pdf_text = ""
                pages = self.db.list_pages(self.session_id)
                cur_page = next((p for p in pages if p.id == pid), None)
                if cur_page and cur_page.documentId:
                    doc = self.db.get_document(cur_page.documentId)
                    if doc and doc.get("extractedText") and cur_page.documentPage:
                        idx = cur_page.documentPage - 1
                        if 0 <= idx < len(doc["extractedText"]):
                            pdf_text = str(doc["extractedText"][idx])[:1500]
                return {
                    "ok": True,
                    "pageId": pid,
                    "region": region_box.model_dump() if region_box else None,
                    "elementCount": len(scoped),
                    "strokeCount": sum(1 for e in scoped if e.type in ("stroke", "highlight")),
                    "elements": [
                        {
                            "id": e.id,
                            "type": e.type,
                            "x": round(e.x, 1),
                            "y": round(e.y, 1),
                            "content": (e.mathSource or e.content)[:220],
                        }
                        for e in scoped[:30]
                    ],
                    "pdfPageText": pdf_text,
                    **visual,
                }

            if name == "add_simulation":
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
                existing = self.db.get_elements(pid)
                px, py = find_free_spot(existing, 700, 440)
                await self._glide_pointer(px, py, "AI đang chèn mô phỏng…", page_id=pid)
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
                saved = self.db.add_element(self.session_id, pid, el)
                ack = await self._broadcast_element_and_wait(
                    "element_added",
                    saved,
                    tool_name=name,
                    context=context,
                    timeout=2.5,
                )
                return {"ok": True, "elementId": saved.id, "simKey": entry.get("id"), "renderer": renderer, **ack}

            if name == "set_simulation_params":
                element_id = str(args.get("elementId") or "")
                element = self.db.get_element(element_id)
                if not element or element.sessionId != sess.id or element.pageId != pid or element.type != "simulation":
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
                saved = self.db.update_element(
                    element_id,
                    ElementPatch(meta={"simParams": {**(element.meta.get("simParams") or {}), **params}}),
                    author="agent",
                )
                await self.broadcast({"type": "element_updated", "element": saved.model_dump()})
                await self.broadcast({
                    "type": "simulation_action", "sessionId": sess.id, "pageId": pid,
                    "elementId": element_id, "target": sim_key, "params": params,
                })
                return {"ok": True, "elementId": element_id, "params": params}

            if name == "update_element":
                eid = str(args.get("elementId") or "")
                existing_el = self.db.get_element(eid)
                if not existing_el or existing_el.sessionId != self.session_id or existing_el.pageId != pid:
                    return {"ok": False, "error": f"Element not found: {eid}"}
                patch = {k: args[k] for k in ("content", "mathSource", "x", "y") if k in args}
                updated = self.db.update_element(eid, ElementPatch(**patch), author="agent")
                if updated:
                    await self.broadcast({"type": "element_updated", "element": updated.model_dump()})
                return {"ok": True, "elementId": eid}

            if name == "delete_element":
                eid = str(args.get("elementId") or "")
                existing_el = self.db.get_element(eid)
                if not existing_el or existing_el.sessionId != self.session_id or existing_el.pageId != pid:
                    return {"ok": False, "error": f"Element not found: {eid}"}
                deleted = self.db.delete_element(eid, author="agent")
                if deleted:
                    await self.broadcast({"type": "element_deleted", "id": eid, "pageId": pid})
                return {"ok": bool(deleted), "elementId": eid}

            if name == "create_lecture":
                lec = self.db.create_lecture(
                    session_id=self.session_id,
                    page_id=pid,
                    title=str(args.get("title") or "Bài giảng mới"),
                    subject=str(args.get("subject") or sess.subject or "Toán học"),
                    summary=str(args.get("summary") or ""),
                )
                await self.broadcast({"type": "lecture_created", "lecture": lec.model_dump()})
                return {"ok": True, "lectureId": lec.id}

            if name == "add_lecture_step":
                lec_id = str(args.get("lectureId") or "")
                lecture = self.db.get_lecture(lec_id)
                if lecture.sessionId != self.session_id or lecture.pageId != pid:
                    return {"ok": False, "error": f"Lecture not found: {lec_id}"}
                step_payload = LectureStepCreate(
                    title=str(args.get("title") or "Bước giảng"),
                    narration=str(args.get("narration") or ""),
                    formulas=list(args.get("formulas") or []),
                    elementIds=list(args.get("elementIds") or []),
                    simulationActions=args.get("simulationActions") or [],
                    thinkingQuestion=args.get("thinkingQuestion"),
                )
                step = self.db.add_lecture_step(lec_id, step_payload)
                await self.broadcast({"type": "lecture_step_added", "lectureId": lec_id, "step": step.model_dump()})
                return {"ok": True, "stepId": step.stepId}

            if name == "list_skills":
                catalog = _load_skill_catalog()
                return {
                    "skills": [
                        {"name": s["name"], "description": s["description"]}
                        for s in catalog.values()
                    ]
                }

            if name == "read_skill":
                skill_name = str(args.get("name") or "").strip()
                catalog = _load_skill_catalog()
                sk = catalog.get(skill_name)
                if not sk:
                    return {"ok": False, "error": f"Skill not found: {skill_name}"}
                return {"ok": True, "name": sk["name"], "content": sk["body"][:4000]}

            if name == "answer_question":
                return await self._answer_question(str(args.get("questionId") or ""), str(args.get("response") or ""))

            if name == "get_selection":
                elements = self.db.get_elements(pid)
                selection_ids = context.get("selectedIds", sess.selectionIds)
                raw_box = context.get("selectionBox", sess.selectionBox)
                box = BBox(**raw_box) if isinstance(raw_box, dict) else raw_box
                selected = [e for e in elements if e.id in set(selection_ids) and not e.hidden]
                if box and not selected:
                    selected = elements_in_bbox(elements, box, margin=10.0)
                anchor = box or (element_bbox(selected[0]) if selected else None)
                return {
                    "pageId": pid,
                    "selectionIds": selection_ids,
                    "selectionBox": box.model_dump() if box else None,
                    "selectedElements": [
                        {"id": e.id, "type": e.type, "x": e.x, "y": e.y, "content": (e.mathSource or e.content)[:220]}
                        for e in selected[:20]
                    ],
                    "freeSpotRight": find_free_spot(elements, 280, 120, anchor=anchor),
                }

            if name == "get_pending_questions":
                qs = self.db.list_questions(self.session_id, status="pending")
                return {"count": len(qs), "questions": [q.model_dump() for q in qs[:20]]}

            if name == "add_arrow":
                x1, y1 = float(args["x1"]), float(args["y1"])
                x2, y2 = float(args["x2"]), float(args["y2"])
                await self._glide_pointer(x2, y2, "AI đang vẽ mũi tên…", page_id=pid)
                el = ElementCreate(
                    pageId=pid,
                    type="arrow",
                    author="agent",
                    x=min(x1, x2),
                    y=min(y1, y2),
                    width=max(abs(x2 - x1), 8.0),
                    height=max(abs(y2 - y1), 8.0),
                    points=[[x1, y1], [x2, y2]],
                    style=ElementStyle(
                        strokeColor=str(args.get("strokeColor") or "#ea580c"),
                        strokeWidth=float(args.get("strokeWidth") or 2.5),
                    ),
                )
                saved = self.db.add_element(self.session_id, pid, el)
                await self.broadcast({"type": "element_added", "element": saved.model_dump()})
                return {"ok": True, "elementId": saved.id}

            if name == "add_shape":
                shape_type = str(args.get("shapeType") or "rect")
                w = float(args.get("width") or 180.0)
                h = float(args.get("height") or 100.0)
                if args.get("x") is not None and args.get("y") is not None:
                    px, py = float(args["x"]), float(args["y"])
                else:
                    existing = self.db.get_elements(pid)
                    anchor = BBox(**context["selectionBox"]) if isinstance(context.get("selectionBox"), dict) else None
                    px, py = find_free_spot(existing, w, h, anchor=anchor)
                await self._glide_pointer(px, py, "AI đang vẽ sơ đồ…", page_id=pid)
                el = ElementCreate(
                    pageId=pid,
                    type="shape",
                    shapeType=shape_type,
                    author="agent",
                    x=px,
                    y=py,
                    width=w,
                    height=h,
                    content=str(args.get("content") or ""),
                    style=ElementStyle(
                        strokeColor=str(args.get("strokeColor") or "#2563eb"),
                        fillColor=str(args.get("fillColor") or "rgba(37, 99, 235, 0.08)"),
                        strokeWidth=2.0,
                        rounded=(shape_type == "rect"),
                    ),
                )
                saved = self.db.add_element(self.session_id, pid, el)
                ack = await self._broadcast_element_and_wait(
                    "element_added",
                    saved,
                    tool_name=name,
                    context=context,
                )
                return {"ok": True, "elementId": saved.id, "x": px, "y": py, **ack}

            if name == "highlight_region":
                hx, hy = float(args["x"]), float(args["y"])
                hw, hh = float(args["width"]), float(args["height"])
                await self._glide_pointer(hx, hy, "AI đang đánh dấu…", page_id=pid)
                el = ElementCreate(
                    pageId=pid,
                    type="shape",
                    shapeType="rect",
                    author="agent",
                    x=hx,
                    y=hy,
                    width=hw,
                    height=hh,
                    style=ElementStyle(
                        strokeColor="#ea580c",
                        fillColor="rgba(251, 146, 60, 0.22)",
                        strokeWidth=2.0,
                        opacity=0.9,
                        rounded=True,
                    ),
                    meta={"isHighlightBox": True},
                )
                saved = self.db.add_element(self.session_id, pid, el)
                await self.broadcast({"type": "element_added", "element": saved.model_dump()})
                return {"ok": True, "elementId": saved.id}

            if name == "focus_region":
                bbox = {
                    "x": float(args["x"]),
                    "y": float(args["y"]),
                    "width": float(args["width"]),
                    "height": float(args["height"]),
                }
                await self.broadcast({"type": "focus_region", "pageId": pid, "bbox": bbox})
                return {"ok": True, "bbox": bbox}

            if name == "move_pointer":
                ptr = TeacherPointer(
                    x=float(args["x"]),
                    y=float(args["y"]),
                    label=str(args.get("label") or ""),
                    visible=bool(args.get("visible", True)),
                    pageId=pid,
                )
                await self.broadcast({"type": "teacher_pointer", "pointer": ptr.model_dump()})
                return {"ok": True, "pointer": ptr.model_dump()}

            if name == "undo_agent_action":
                res = self.db.undo_last(self.session_id, author="agent", page_id=pid)
                if not res:
                    return {"ok": False, "message": "Không còn thao tác AI để hoàn tác"}
                elements = [e.model_dump() for e in self.db.get_elements(res["pageId"])]
                await self.broadcast(
                    {
                        "type": "page_elements_replaced",
                        "pageId": res["pageId"],
                        "elements": elements,
                        "reason": "undo",
                        "author": res["author"],
                    }
                )
                return {"ok": True, **res}

            if name == "get_lecture_state":
                lec = self.db.get_active_lecture(self.session_id, pid)
                if not lec:
                    return {"lecture": None, "steps": []}
                steps = self.db.list_lecture_steps(lec.id)
                return {"lecture": lec.model_dump(), "steps": [s.model_dump() for s in steps]}

            if name == "add_lecture_explanation":
                lec_id = str(args.get("lectureId") or "")
                step_id = str(args.get("stepId") or "")
                block = ExplanationBlock(
                    level=str(args.get("level") or "detailed"),
                    title=str(args.get("title") or ""),
                    content=str(args.get("content") or ""),
                )
                updated = self.db.append_step_explanation(lec_id, step_id, block)
                await self.broadcast({"type": "lecture_step_updated", "lectureId": lec_id, "step": updated.model_dump()})
                return {"ok": True, "lectureId": lec_id, "stepId": step_id}

            if name == "link_lecture_elements":
                lec_id = str(args.get("lectureId") or "")
                step_id = str(args.get("stepId") or "")
                el_ids = [str(x) for x in (args.get("elementIds") or [])]
                updated = self.db.update_lecture_step(lec_id, step_id, LectureStepPatch(elementIds=el_ids))
                await self.broadcast({"type": "lecture_step_updated", "lectureId": lec_id, "step": updated.model_dump()})
                return {"ok": True, "lectureId": lec_id, "stepId": step_id, "elementIds": el_ids}

            if name == "list_pages":
                pages = self.db.list_pages(self.session_id)
                return {"activePageId": sess.activePageId, "pages": [p.model_dump() for p in pages]}

            if name == "create_page":
                activate = bool(args.get("activate", True))
                page = self.db.create_page(
                    self.session_id,
                    title=args.get("title"),
                    background=str(args.get("background") or "grid"),
                    activate=activate,
                )
                await self.broadcast({"type": "page_created", "page": page.model_dump(), "activate": activate})
                return {"ok": True, "page": page.model_dump()}

            if name == "memory_get":
                allowed = dict(MEMORY_FILES)
                target = str(args.get("filename") or "").strip()
                if target:
                    if target not in allowed:
                        return {"ok": False, "error": f"Invalid memory file: {target}"}
                    path = MEMORY_DIR / target
                    content = path.read_text(encoding="utf-8") if path.is_file() else ""
                    return {"ok": True, "filename": target, "title": allowed[target], "content": content}
                items = []
                for fname, label in MEMORY_FILES:
                    path = MEMORY_DIR / fname
                    if path.is_file():
                        items.append({"filename": fname, "title": label, "content": path.read_text(encoding="utf-8")[:2000]})
                return {"ok": True, "items": items}

            if name == "memory_update":
                allowed = dict(MEMORY_FILES)
                fname = str(args.get("filename") or "").strip()
                if fname not in allowed:
                    return {"ok": False, "error": f"Invalid memory file: {fname}"}
                content = str(args.get("content") or "")
                if len(content) > 200_000:
                    return {"ok": False, "error": "Memory file content too large"}
                MEMORY_DIR.mkdir(parents=True, exist_ok=True)
                (MEMORY_DIR / fname).write_text(content, encoding="utf-8")
                return {"ok": True, "filename": fname, "title": allowed[fname]}

            if name == "create_exercise":
                prompt_md = str(args.get("promptMd") or "").strip()
                if not prompt_md:
                    return {"ok": False, "error": "promptMd không được để trống."}
                ex = self.db.create_exercise(
                    session_id=self.session_id,
                    prompt_md=prompt_md,
                    subject=sess.subject or "Toán học",
                    topic=str(args.get("topic") or sess.title),
                    bloom_level=str(args.get("bloomLevel") or "apply"),
                    hints=[str(h) for h in (args.get("hints") or [])],
                    expected_solution=str(args.get("expectedSolution") or ""),
                    verify_code=str(args.get("verifyCode") or ""),
                )
                await self.broadcast({"type": "exercise_created", "sessionId": self.session_id, "exercise": ex})
                return {"ok": True, "exerciseId": ex["id"]}

            if name == "record_mastery":
                from .learning_sync import sync_memory_markdown

                item = self.db.upsert_topic_mastery(
                    subject=str(args.get("subject") or sess.subject or "Toán học"),
                    topic=str(args.get("topic") or sess.title),
                    level=int(args.get("level") or 0),
                    evidence=str(args.get("evidence") or ""),
                    last_session_id=self.session_id,
                )
                sync_memory_markdown(self.db)
                return {"ok": True, "mastery": item}

            if name == "ask_student":
                question = str(args.get("question") or "").strip()
                if not question:
                    return {"ok": False, "error": "question must not be empty."}
                hint = str(args.get("hint") or "").strip()
                focus_ids = [str(x) for x in (args.get("focusElementIds") or []) if x]
                run_id = str(context.get("_run_id") or new_id("run"))
                req_id = str(
                    context.get("_request_id")
                    or (self.active_request.request_id if self.active_request else new_id("req"))
                )
                prompt_id = new_id("prm")
                prompt_ctx = {
                    "messages_tail": context.get("_messages_tail") or [],
                    "tool_call_id": context.get("_tool_call_id") or "",
                    "skipped_tools": context.get("_skipped_tools") or [],
                }
                self.db.create_pending_prompt(
                    session_id=self.session_id,
                    page_id=pid,
                    request_id=req_id,
                    run_id=run_id,
                    question=question,
                    hint=hint,
                    focus_element_ids=focus_ids,
                    context=prompt_ctx,
                    prompt_id=prompt_id,
                )
                await self.set_status("WAITING_FOR_STUDENT", question, run_id=run_id, request_id=req_id)
                await self.broadcast(
                    format_pending_prompt_event(
                        prompt_id=prompt_id,
                        session_id=self.session_id,
                        page_id=pid,
                        request_id=req_id,
                        run_id=run_id,
                        question=question,
                        hint=hint,
                        focus_element_ids=focus_ids,
                    )
                )
                return {
                    "ok": True,
                    "promptId": prompt_id,
                    "question": question,
                    "status": "WAITING_FOR_STUDENT",
                    "instruction": "Pause here and wait for the student's reply or board edit before solving further.",
                }

            if name == "list_documents":
                docs = self.db.list_documents(self.session_id)
                return {"ok": True, "documents": docs}

            if name == "search_documents":
                query = str(args.get("query") or "").strip()
                if not query:
                    return {"ok": False, "error": "query không được để trống."}
                results = self.db.search_documents(self.session_id, query)
                return {"ok": True, "query": query, "results": results[:12]}

            return {"ok": False, "error": f"Unknown tool: {name}"}
        except Exception as exc:  # noqa: BLE001 - Tool boundary returns structured error to model instead of crashing loop
            return {"ok": False, "error": str(exc)}

    async def _answer_question(self, question_id: str, response: str) -> dict[str, Any]:
        try:
            question = self.db.update_question(question_id, "answered", response, session_id=self.session_id)
        except KeyError:
            return {"ok": False, "error": f"Question not found: {question_id}"}
        await self.broadcast({"type": "question_updated", "question": question.model_dump()})
        return {"ok": True, "questionId": question.id}

    async def respond_to_prompt(
        self,
        prompt_id: str,
        *,
        action: str = "answer",
        response: str = "",
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        norm_action = normalize_prompt_action(action)
        clean_response = str(response or "").strip()

        if norm_action == "hint":
            prompt = self.db.get_pending_prompt(prompt_id)
            if not prompt or prompt["sessionId"] != self.session_id or prompt["status"] != "waiting":
                return {"ok": False, "ignored": True, "reason": "prompt_not_active"}
            return {"ok": True, "action": "hint", "hint": prompt.get("hint", ""), "prompt": prompt}

        if norm_action == "cancel":
            resolved = self.db.resolve_pending_prompt(
                prompt_id,
                "cancelled",
                clean_response or None,
                session_id=self.session_id,
            )
            if resolved is None:
                return {"ok": False, "ignored": True, "reason": "prompt_not_active"}
            await self.broadcast(
                format_prompt_resolved_event(
                    prompt_id=prompt_id,
                    session_id=self.session_id,
                    resolved=resolved,
                    status="cancelled",
                    action="cancel",
                )
            )
            await self.set_status("CANCELLED", "Đã hủy câu hỏi đang chờ.", force=True)
            await self.set_status("IDLE", "Sẵn sàng.", force=True)
            return {"ok": True, "action": "cancel", "prompt": resolved, "agent": self.snapshot()}

        if norm_action not in VALID_RESUME_ACTIONS:
            return {"ok": False, "error": f"Unknown prompt action: {norm_action}"}

        new_status = "skipped" if norm_action == "skip" else "answered"
        resolved = self.db.resolve_pending_prompt(
            prompt_id,
            new_status,
            clean_response or None,
            session_id=self.session_id,
        )
        if resolved is None:
            return {"ok": False, "ignored": True, "reason": "prompt_not_active"}

        await self.broadcast(
            format_prompt_resolved_event(
                prompt_id=prompt_id,
                session_id=self.session_id,
                resolved=resolved,
                status=new_status,
                action=norm_action,
                student_response=clean_response,
            )
        )

        cont_req_id = new_id("req")
        await self.set_status("EVALUATING_RESPONSE", "Đang đánh giá câu trả lời của học sinh…", force=True)
        # Bind continuation request id so the upcoming _run_request passes stale-request checks cleanly.
        self.state_machine.bind_run(run_id=None, request_id=cont_req_id)

        cont_prompt, cont_ctx = build_student_resume_payload(resolved, norm_action, clean_response, context)
        enqueued = await self.enqueue_message(cont_prompt, request_id=cont_req_id, context=cont_ctx)
        return {
            "ok": True,
            "action": norm_action,
            "prompt": resolved,
            "continuationRequestId": enqueued["requestId"],
            "agent": self.snapshot(),
        }

    async def _broadcast_element_and_wait(
        self,
        event_type: str,
        saved: Any,
        *,
        tool_name: str,
        context: dict[str, Any],
        timeout: float = 1.5,
    ) -> dict[str, Any]:
        message = {"type": event_type, "element": saved.model_dump()}
        if self.hub is None or not should_wait_for_render(tool_name, getattr(saved, "type", None)):
            await self.broadcast(message)
            return {}
        if getattr(self.hub, "client_count", 0) <= 0:
            await self.broadcast(message)
            return {"persisted": True, "rendered": False, "renderStatus": "skipped", "renderReason": "no_clients"}
        ack = await register_and_wait_for_render(
            self.hub,
            saved.id,
            broadcast_fn=lambda: self.broadcast(message),
            expected_revision=getattr(saved, "revision", None),
            session_id=getattr(saved, "sessionId", self.session_id),
            page_id=getattr(saved, "pageId", None),
            run_id=context.get("_run_id"),
            timeout=timeout,
            persisted=True,
        )
        out: dict[str, Any] = {
            "persisted": True,
            "rendered": bool(ack.get("rendered")),
            "renderStatus": ack.get("renderStatus") or ack.get("status"),
        }
        if ack.get("renderError"):
            out["renderError"] = ack["renderError"]
        if ack.get("reason"):
            out["renderReason"] = ack["reason"]
        return out

    async def cancel_active(self) -> dict[str, Any]:
        active_run_id = self.state_machine.active_run_id
        if self.hub is not None and active_run_id and hasattr(self.hub, "cancel_waiters_for_run"):
            self.hub.cancel_waiters_for_run(active_run_id, reason="run_cancelled")
        active_prompt = self.db.get_active_pending_prompt(self.session_id)
        cancelled_prompt: dict[str, Any] | None = None
        if active_prompt:
            cancelled_prompt = self.db.resolve_pending_prompt(
                active_prompt["id"],
                "cancelled",
                session_id=self.session_id,
            )
            if cancelled_prompt:
                await self.broadcast(
                    format_prompt_resolved_event(
                        prompt_id=cancelled_prompt["id"],
                        session_id=self.session_id,
                        resolved=cancelled_prompt,
                        status="cancelled",
                        action="cancel",
                    )
                )
        pending = list(self.queue)
        self.queue.clear()
        running = self._runner and not self._runner.done()
        if running:
            self._runner.cancel()
            try:
                await self._runner
            except asyncio.CancelledError:
                pass
        for request in pending:
            self.db.update_chat_message(request.user_msg_id, status="cancelled")
            await self.broadcast({
                "type": "chat_cancelled", "sessionId": self.session_id, "messageId": request.user_msg_id
            })
        if running or pending or cancelled_prompt is not None:
            await self.set_status("CANCELLED", "Đã hủy tác vụ.", force=True)
            return {"ok": True, "agent": self.snapshot()}
        return {"ok": False, "message": "Không có tác vụ đang chạy."}

    async def stop(self) -> None:
        await self.cancel_active()
        await self.set_status("IDLE", "Sẵn sàng.")
