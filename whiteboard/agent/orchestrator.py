"""Cohesive turn orchestrator coordinating provider streaming, tools, and recovery."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import httpx

from whiteboard.agent.provider import stream_turn
from whiteboard.agent.streaming import DeltaFlusher, turn_separator
from whiteboard.agent.tool_round import ToolRoundExecutor, ToolRoundState
from whiteboard.agent_policy import available_tools
from whiteboard.agent_tool_schemas import TOOL_SCHEMAS
from whiteboard.models import new_id

if TYPE_CHECKING:
    from whiteboard.openai_agent import OpenAICompatAgentSession


def _ms_since(since: float) -> float:
    return round((time.monotonic() - since) * 1000, 2)


@dataclass
class OrchestrationResult:
    paused_for_student: bool = False
    paused_question: str = ""
    hit_step_limit: bool = False


class AgentOrchestrator:
    """Drives the multi-round streaming + tool execution + bounded recovery loop."""

    def __init__(self, agent: OpenAICompatAgentSession, state: ToolRoundState) -> None:
        self.agent = agent
        self.state = state
        self.round_executor = ToolRoundExecutor(agent, state)

    async def run_turns(
        self,
        *,
        client: httpx.AsyncClient,
        endpoint: str,
        headers: dict[str, str],
        provider_host: str,
        model: str,
        temperature: float,
        max_steps: int,
        adaptive_tools: bool,
        init_page_id: str,
        messages: list[dict[str, Any]],
        flusher: DeltaFlusher,
        publish_delta: Callable[[str], Awaitable[None]],
        check_visual_revisions: Callable[[], None],
    ) -> OrchestrationResult:
        st = self.state
        result = OrchestrationResult()
        finish_next = False
        reason_for_final = ""

        for step_idx in range(max_steps + 1):
            if self.agent.current_task:
                await self.agent.set_status(
                    "PROCESSING", "Đang chuẩn bị phần tiếp theo…",
                    run_id=st.run_id, request_id=st.req.request_id,
                )
            if init_page_id and "board" in st.tool_groups:
                current_revision = self.agent.db.get_student_board_revision(self.agent.session_id, init_page_id)
                if st.student_revision is not None and current_revision != st.student_revision:
                    st.state_revision += 1
                st.student_revision = current_revision

            force_final = finish_next or step_idx == max_steps
            round_tools = available_tools(
                TOOL_SCHEMAS, st.tool_groups, adaptive_tools, intent=st.intent, expanded=st.expanded_groups,
            )
            offered = {tool["function"]["name"] for tool in round_tools}
            payload: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "stream": True,
            }
            if provider_host == "api.openai.com":
                payload["stream_options"] = {"include_usage": True}
            if not force_final:
                payload["tools"] = round_tools
                payload["tool_choice"] = "auto"
            else:
                messages.append({
                    "role": "system",
                    "content": (reason_for_final or "The tool-round limit was reached.")
                    + " Summarize the saved result. If the lesson is unfinished, name the exact concept or worked example to start with next. "
                      "Do not ask the learner to choose the scope again if it is already clear.",
                })
            if st.cfg.get("thinkingEnabled") and "deepseek" in model.lower():
                payload["thinking"] = {"type": "enabled"}
                effort = str(st.cfg.get("reasoningEffort") or "high")
                if effort in ("low", "medium", "high"):
                    payload["reasoning_effort"] = effort
            if step_idx == 0:
                st.metrics["initialToolSchemas"] = len(payload.get("tools", []))
                st.metrics["initialPayloadBytes"] = len(
                    json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                )

            round_has_content = False

            async def publish_token(token: str) -> None:
                nonlocal round_has_content
                if not round_has_content and token.strip():
                    separator = turn_separator(self.agent.active_text_buf, token)
                    self.agent.active_text_buf += separator
                    flusher.push(separator)
                    round_has_content = True
                    if "firstTextMs" not in st.metrics:
                        st.metrics["firstTextMs"] = _ms_since(st.started_at)
                self.agent.active_text_buf += token
                flusher.push(token)
                now = time.monotonic()
                if flusher.should_flush(now):
                    await publish_delta(flusher.take(now))

            async def provider_status(message: str) -> None:
                await self.agent.set_status("PROCESSING", message, run_id=st.run_id, request_id=st.req.request_id)

            async with asyncio.timeout(st.budget.time_left(150)):
                acc = await stream_turn(
                    client, endpoint, headers, payload, tools_allowed=not force_final,
                    budget=st.budget, metrics=st.metrics, on_token=publish_token, on_status=provider_status,
                )

            if messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
                messages[-1]["content"] = "[Ảnh bảng đã cung cấp ở lượt công cụ trước.]"

            trailing_delta = flusher.drain()
            if trailing_delta:
                await publish_delta(trailing_delta)

            prepared_calls = acc.parsed_tool_arguments()
            if force_final or not acc.tool_calls_map:
                check_visual_revisions()
                if acc.content_text:
                    st.plan.observe_assistant_text(self.agent.active_text_buf or acc.content_text)
                if not force_final and step_idx + 1 < max_steps and (recovery := st.plan.recovery_instruction()):
                    messages.extend((
                        {"role": "assistant", "content": acc.content_text},
                        {"role": "system", "content": recovery},
                    ))
                    continue
                if force_final:
                    result.hit_step_limit = True
                break

            assistant_tool_msg: dict[str, Any] = {
                "role": "assistant",
                "content": acc.content_text or "",
                "tool_calls": [],
            }
            if acc.reasoning_parts:
                assistant_tool_msg["reasoning_content"] = acc.reasoning_text

            ordered_tcs = acc.ordered_tool_calls()
            for tc, prepared in zip(ordered_tcs, prepared_calls, strict=True):
                tc["id"] = tc["id"] or new_id("call")
                assistant_tool_msg["tool_calls"].append({
                    "id": tc["id"],
                    "type": "function",
                    "function": {
                        "name": tc["name"],
                        "arguments": "{}" if isinstance(prepared, str) else tc["arguments"] or "{}",
                    },
                })
            messages.append(assistant_tool_msg)

            round_outcome = await self.round_executor.execute_round(
                ordered_tcs, prepared_calls, offered, messages,
            )
            if round_outcome.paused_for_student:
                result.paused_for_student = True
                result.paused_question = round_outcome.paused_question
                break
            if round_outcome.finish_next:
                finish_next = True
                reason_for_final = round_outcome.reason_for_final
            elif not finish_next and (not round_outcome.actionable or st.budget.tools >= st.budget.tool_limit):
                finish_next = True
                reason_for_final = "The tool budget was reached or only duplicate actions remained."

            if round_outcome.pending_vision_images:
                vision_content: list[dict[str, Any]] = [
                    {"type": "text", "text": "Ảnh chụp bảng trắng vừa yêu cầu từ inspect_board_visual:"}
                ]
                for img_url in round_outcome.pending_vision_images[:2]:
                    vision_content.append({"type": "image_url", "image_url": {"url": img_url}})
                messages.append({"role": "user", "content": vision_content})

            await self.agent._glide_pointer(0, 0, "", page_id="", visible=False, pause=0.0)

        return result
