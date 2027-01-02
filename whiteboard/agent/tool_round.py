"""Cohesive single-round tool call executor for the classroom agent loop."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from whiteboard.agent.budget import ExecutionBudget
from whiteboard.agent.finalization import format_progress_label
from whiteboard.agent.planning import TaskPlan
from whiteboard.agent_policy import (
    MUTATION_TOOLS,
    TEACHING_VISUALS,
    TOOL_GROUPS,
    VISUAL_MUTATIONS,
    scoped_tool_group,
)
from whiteboard.pedagogy import TeachingContext, TeachingMode
from whiteboard.pedagogy.intent import TeachingIntent
from whiteboard.tools import call_dedup_key, get_tool_spec, validate_tool_args

if TYPE_CHECKING:
    from whiteboard.openai_agent import OpenAICompatAgentSession, OpenAIPendingRequest

STEP_VISUALS = TEACHING_VISUALS | {"annotate_selection", "highlight_region"}

TOOL_ACTIVITY: dict[str, str] = {
    "apply_board_layout": "Đang thiết kế lại bố cục…",
    "reflow_board": "Đang sắp xếp lại bảng…",
    "search_web": "Đang tìm nguồn trên web…",
    "fetch_web": "Đang đọc trang web…",
    "search_documents": "Đang tìm trong tài liệu…",
    "get_board_state": "Đang xem nội dung bảng…",
    "inspect_board_visual": "Đang xem bố cục bảng…",
    "create_lecture": "Đang tạo bài giảng…",
    "add_lecture_step": "Đang biên soạn một phần bài giảng…",
    "add_lecture_explanation": "Đang bổ sung lời giải thích…",
    "add_formula": "Đang viết công thức…",
    "add_text": "Đang viết lên bảng…",
    "add_sticky": "Đang tạo ghi chú…",
    "add_mermaid_diagram": "Đang dựng sơ đồ Mermaid…",
    "add_flowchart": "Đang dựng sơ đồ quy trình…",
    "add_plot": "Đang vẽ đồ thị…",
    "add_python_figure": "Đang tạo hình minh họa…",
    "add_simulation": "Đang tạo mô phỏng…",
    "set_simulation_params": "Đang cập nhật mô phỏng…",
    "create_exercise": "Đang soạn bài tập…",
    "verify_math_python": "Đang kiểm tra kết quả tính toán…",
}


def _ms_since(since: float) -> float:
    return round((time.monotonic() - since) * 1000, 2)


@dataclass
class ToolRoundState:
    """Mutable turn state shared cleanly across tool rounds within one request."""

    run_id: str
    req: OpenAIPendingRequest
    cfg: dict[str, Any]
    intent: TeachingIntent
    teaching_mode: TeachingMode
    teaching_ctx: TeachingContext
    hint_level: int
    plan: TaskPlan
    budget: ExecutionBudget
    metrics: dict[str, Any]
    started_at: float
    tool_context: dict[str, Any]
    tool_groups: set[str]
    expanded_groups: set[str] = field(default_factory=set)
    answered_qids: set[str] = field(default_factory=set)
    completed_calls: dict[tuple[str, str, int], str] = field(default_factory=dict)
    completed_operations: dict[tuple[str, str, str, str], dict[str, Any]] = field(default_factory=dict)
    state_revision: int = 0
    student_revision: int | None = None
    teaching_step: tuple[str, str] | None = None
    created_lecture_id: str | None = None
    authored_steps: list[str] = field(default_factory=list)
    pending_teaching_visuals: list[str] = field(default_factory=list)


@dataclass
class ToolRoundOutcome:
    actionable: bool = False
    paused_for_student: bool = False
    paused_question: str = ""
    finish_next: bool = False
    reason_for_final: str = ""
    pending_vision_images: list[str] = field(default_factory=list)


class ToolRoundExecutor:
    """Validates, executes, records, and formats one model tool-call round."""

    def __init__(self, agent: OpenAICompatAgentSession, state: ToolRoundState) -> None:
        self.agent = agent
        self.state = state

    def _resolve_visual_step(
        self,
        tc_name: str,
        args: dict[str, Any],
        exec_context: dict[str, Any],
    ) -> tuple[tuple[str, str] | None, str | None]:
        st = self.state
        visual_step = st.teaching_step
        if tc_name not in STEP_VISUALS:
            return visual_step, None
        if target_step_id := args.get("lectureStepId"):
            target_lecture = st.created_lecture_id or (
                st.teaching_step[0] if st.teaching_step else st.req.context.get("lectureId")
            )
            try:
                if not target_lecture or self.agent.db.get_lecture(target_lecture).sessionId != self.agent.session_id:
                    raise KeyError(target_step_id)
                item = self.agent.db.get_lecture_step(target_lecture, target_step_id)
                visual_step = (target_lecture, item.stepId)
            except KeyError:
                return visual_step, "lectureStepId không thuộc bài giảng đang mở."
        elif len(st.authored_steps) > 1:
            return visual_step, "Chọn lectureStepId phù hợp trước khi vẽ khối: " + ", ".join(st.authored_steps)
        if (
            visual_step
            and (st.authored_steps or args.get("lectureStepId") or st.intent == TeachingIntent.CONTINUE_LESSON)
            and st.intent != TeachingIntent.EDIT_BOARD
            and not (exec_context.get("selectionBox") or exec_context.get("selectedIds"))
        ):
            exec_context["_layout_step"] = visual_step
        return visual_step, None

    async def _handle_post_success(
        self,
        tc_name: str,
        tc_id: str,
        args: dict[str, Any],
        result: dict[str, Any],
        dedup_key: tuple[str, str, int] | None,
        visual_step: tuple[str, str] | None,
    ) -> None:
        st = self.state
        if dedup_key is not None:
            st.completed_calls[dedup_key] = tc_id
        if tc_name in MUTATION_TOOLS:
            st.state_revision += 1
        if tc_name in VISUAL_MUTATIONS and "firstBoardResultMs" not in st.metrics:
            st.metrics["firstBoardResultMs"] = _ms_since(st.started_at)
        if result.get("rendered") and "firstRenderAcknowledgedMs" not in st.metrics:
            st.metrics["firstRenderAcknowledgedMs"] = _ms_since(st.started_at)
        if tc_name == "create_page" and result.get("activated"):
            st.tool_context["pageId"] = result["page"]["id"]
            for key in ("selectionBox", "selectedIds", "selectedContent", "activeSimStates"):
                st.tool_context.pop(key, None)
            st.created_lecture_id = None
            st.authored_steps.clear()
            st.pending_teaching_visuals.clear()
            st.teaching_step = None
        elif tc_name == "create_lecture":
            st.created_lecture_id = str(result["lectureId"])
            st.authored_steps.clear()
            st.teaching_step = None
        elif tc_name == "add_lecture_step":
            st.teaching_step = (args["lectureId"], result["stepId"])
            st.authored_steps.append(result["stepId"])
            if st.pending_teaching_visuals:
                await self.agent._associate_teaching_visuals(st.teaching_step, st.pending_teaching_visuals)
                st.pending_teaching_visuals.clear()
        elif tc_name in STEP_VISUALS:
            visual_ids = result.get("elementIds") or ([result["elementId"]] if result.get("elementId") else [])
            if visual_ids and visual_step:
                await self.agent._associate_teaching_visuals(visual_step, visual_ids)
            elif st.intent in {TeachingIntent.NEW_TOPIC, TeachingIntent.FULL_LESSON}:
                st.pending_teaching_visuals.extend(visual_ids)

    async def execute_round(
        self,
        ordered_tcs: list[dict[str, str]],
        prepared_calls: list[dict[str, Any] | str],
        offered: set[str],
        messages: list[dict[str, Any]],
    ) -> ToolRoundOutcome:
        st = self.state
        outcome = ToolRoundOutcome()

        for tc_idx, (tc, prepared) in enumerate(zip(ordered_tcs, prepared_calls, strict=True)):
            tc_name = tc["name"]
            call_arguments = tc["arguments"]
            st.metrics["toolCalls"] += 1
            args: dict[str, Any] = {}

            if isinstance(prepared, str):
                outcome.actionable = True
                result: dict[str, Any] = {"ok": False, "error": f"Chưa thực thi {tc_name}: {prepared}"}
            else:
                args = prepared
                call_arguments = json.dumps(args, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                spec = get_tool_spec(tc_name)
                dedup_key = call_dedup_key(tc_name, args, st.state_revision)
                operation = (tc["id"], tc_name, call_arguments, str(st.tool_context.get("pageId") or ""))

                if operation in st.completed_operations:
                    st.metrics["duplicateToolCalls"] += 1
                    result = {**st.completed_operations[operation], "replayed": True}
                elif st.plan.failures.get((tc_name, call_arguments), 0) >= 2:
                    result = {"ok": False, "error": "Lệnh này đã thất bại hai lần. Hãy đổi cách xử lý."}
                elif tc_name in {"create_lecture", "create_exercise"} and st.intent in {
                    TeachingIntent.QUICK_EXPLANATION, TeachingIntent.WHY_QUESTION,
                }:
                    result = {"ok": False, "error": "Hãy giải thích trực tiếp trong lượt này."}
                    outcome.actionable = True
                elif tc_name not in offered:
                    result = {"ok": False, "error": "Công cụ chưa được mở trong lượt này. Gọi load_tools nếu cần."}
                    outcome.actionable = True
                elif tc_name == "load_tools":
                    await self.agent.set_status(
                        "WRITING", "Đang chọn công cụ…", {"tool": tc_name},
                        run_id=st.run_id, request_id=st.req.request_id,
                    )
                    group = args.get("group")
                    if not isinstance(group, str) or group not in TOOL_GROUPS:
                        result = {"ok": False, "error": "Nhóm công cụ không hợp lệ."}
                        outcome.actionable = True
                    elif group in st.expanded_groups or (
                        group in st.tool_groups and scoped_tool_group(group, st.intent) is None
                    ):
                        result = {"ok": True, "note": "Nhóm này đã được mở."}
                    else:
                        st.tool_groups.add(group)
                        st.expanded_groups.add(group)
                        result = {"ok": True, "tools": TOOL_GROUPS[group]}
                        outcome.actionable = True
                elif dedup_key is not None and dedup_key in st.completed_calls:
                    st.metrics["duplicateToolCalls"] += 1
                    result = {
                        "ok": True,
                        "note": "Lệnh đã thành công, dùng kết quả trước đó.",
                        "previousToolCallId": st.completed_calls[dedup_key],
                    }
                elif st.budget.tools >= st.budget.tool_limit:
                    result = {
                        "ok": False,
                        "errorCode": "BUDGET_EXHAUSTED",
                        "error": "Đã đạt giới hạn số lệnh công cụ cho câu hỏi này.",
                    }
                else:
                    valid, validation_err = validate_tool_args(tc_name, args)
                    if not valid:
                        result = {"ok": False, "error": validation_err}
                        outcome.actionable = True
                    else:
                        st.budget.tools += 1
                        st.metrics["toolsExecuted"] = st.budget.tools
                        outcome.actionable = True
                        exec_context = dict(st.tool_context)
                        exec_context["_run_id"] = st.run_id
                        exec_context["_allow_student_element_edit"] = st.intent == TeachingIntent.EDIT_BOARD
                        if spec is not None and spec.pauses_execution:
                            skipped_tools = [
                                {"id": s["id"], "name": s["name"]}
                                for s in ordered_tcs[tc_idx + 1 :]
                            ]
                            exec_context["_request_id"] = st.req.request_id
                            exec_context["_skipped_tools"] = skipped_tools
                            if st.teaching_step:
                                exec_context["lectureId"], exec_context["currentStepId"] = st.teaching_step
                            elif st.created_lecture_id:
                                exec_context["lectureId"] = st.created_lecture_id
                                exec_context.pop("currentStepId", None)
                            exec_context.update({
                                "hintLevel": st.hint_level,
                                "resumeMode": st.teaching_mode.value,
                                "withholdFinalAnswer": st.teaching_ctx.withhold_final_answer,
                                "originalGoal": str(st.req.context.get("originalGoal") or st.req.raw_prompt)[:500],
                                "boardRevision": st.student_revision,
                                "remainingRequirements": st.plan.remaining,
                                "taskEvidence": st.plan.checkpoint_evidence(),
                            })
                        tool_started_at = time.monotonic()
                        visual_step, step_error = self._resolve_visual_step(tc_name, args, exec_context)
                        if step_error:
                            result = {"ok": False, "error": step_error}
                        else:
                            await self.agent.set_status(
                                "RUNNING_PYTHON" if tc_name == "verify_math_python" else "WRITING",
                                TOOL_ACTIVITY.get(tc_name, "Đang dùng công cụ…"),
                                {"tool": tc_name},
                                run_id=st.run_id, request_id=st.req.request_id,
                            )
                            try:
                                async with asyncio.timeout(st.budget.time_left(spec.timeout_seconds if spec else 15)):
                                    result = await self.agent._execute_tool(tc_name, args, exec_context)
                            except TimeoutError:
                                result = {
                                    "ok": False,
                                    "errorCode": "TOOL_TIMEOUT",
                                    "error": "Công cụ quá thời gian chờ. Kiểm tra trạng thái trước khi thử lại.",
                                }
                                if tc_name in MUTATION_TOOLS:
                                    st.plan.uncertain_mutation = True
                            if tc_name in MUTATION_TOOLS and (
                                result.get("ok") or result.get("persisted") or result.get("errorCode") == "TOOL_TIMEOUT"
                            ):
                                st.completed_operations[operation] = {
                                    key: value for key, value in result.items() if not key.startswith("_")
                                }
                        st.metrics["toolExecutionMs"] += _ms_since(tool_started_at)
                        st.metrics["renderWaitMs"] += float(result.get("renderWaitMs") or 0)
                        if tc_name == "search_documents" and result.get("documentId") and not st.tool_context.get("documentId"):
                            st.tool_context["documentId"] = result["documentId"]
                        if result.get("ok", "error" not in result) or result.get("persisted"):
                            await self._handle_post_success(tc_name, tc["id"], args, result, dedup_key, visual_step)
                        if tc_name == "answer_question" and result.get("ok") and args.get("questionId"):
                            st.answered_qids.add(str(args["questionId"]))
                        if result.get("_visionImageDataUrl"):
                            img_url = result.pop("_visionImageDataUrl")
                            if st.cfg.get("supportsVision"):
                                outcome.pending_vision_images.append(img_url)

            st.plan.observe(tc_name, call_arguments, result)
            if progress_label := format_progress_label(st.plan):
                await self.agent.set_status(
                    "WRITING", progress_label, {"tool": tc_name},
                    run_id=st.run_id, request_id=st.req.request_id,
                )

            model_result = result
            if tc_name == "set_simulation_params" and "params" in result:
                model_result = {key: value for key, value in result.items() if key != "params"}
                model_result["changedParams"] = sorted(result["params"])
            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(model_result, ensure_ascii=False, separators=(",", ":")),
            })

            if st.plan.uncertain_mutation:
                for skipped in ordered_tcs[tc_idx + 1 :]:
                    messages.append({
                        "role": "tool",
                        "tool_call_id": skipped["id"],
                        "content": '{"ok":false,"reason":"uncertain_mutation"}',
                    })
                outcome.finish_next = True
                outcome.reason_for_final = "A write timed out and may have persisted. Report it as unconfirmed."
                break

            if (
                result.get("ok")
                and get_tool_spec(tc_name) is not None
                and get_tool_spec(tc_name).pauses_execution
            ):
                outcome.paused_for_student = True
                outcome.paused_question = str(result.get("question") or args.get("question") or "").strip()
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

        return outcome
