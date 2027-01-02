"""SSE streaming accumulation and turn-boundary formatting helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

MAX_TOOL_ARGUMENT_CHARS = 256_000


class ProviderStreamError(RuntimeError):
    """A provider response cannot be used as an assistant turn."""


def collect_token_usage(usage: dict[str, Any]) -> dict[str, int]:
    metrics = {
        target: usage[source]
        for source, target in (
            ("prompt_tokens", "inputTokens"),
            ("completion_tokens", "outputTokens"),
            ("prompt_cache_hit_tokens", "cachedInputTokens"),
            ("prompt_cache_miss_tokens", "uncachedInputTokens"),
        )
        if isinstance(usage.get(source), int) and usage[source] >= 0
    }
    details = usage.get("prompt_tokens_details")
    cached = details.get("cached_tokens") if isinstance(details, dict) else None
    if isinstance(cached, int) and cached >= 0 and "cachedInputTokens" not in metrics:
        metrics["cachedInputTokens"] = cached
        if "inputTokens" in metrics:
            metrics["uncachedInputTokens"] = max(0, metrics["inputTokens"] - cached)
    return metrics


def needs_turn_separator(prev_text: str, next_text: str) -> bool:
    """Return True when a separator is needed between two assistant turns.

    Only invoke this at the boundary between separate assistant turns or
    tool-call rounds, never between tokens within the same turn.
    """
    return bool(turn_separator(prev_text, next_text))


def turn_separator(prev_text: str, next_text: str) -> str:
    """Return the exact separator to insert between consecutive assistant turns.

    Guarantees at least a paragraph break (``\\n\\n``) between non-empty text
    from separate tool-call rounds without doubling existing blank lines.
    """
    if not prev_text or not next_text:
        return ""
    if not prev_text.strip() or not next_text.strip():
        return ""
    if prev_text.endswith("\n\n") or next_text.startswith("\n\n"):
        return ""
    prev_has_nl = prev_text.endswith("\n")
    next_has_nl = next_text.startswith("\n")
    if prev_has_nl and next_has_nl:
        return ""
    if prev_has_nl or next_has_nl:
        return "\n"
    return "\n\n"


def parse_sse_data_line(line: str) -> tuple[bool, dict[str, Any] | None]:
    """Parse one SSE line into ``(is_done, payload_dict_or_none)``."""
    if not line or not line.startswith("data:"):
        return False, None
    data_str = line[5:].strip()
    if data_str == "[DONE]":
        return True, None
    try:
        chunk = json.loads(data_str)
    except json.JSONDecodeError:
        return False, None
    return False, chunk if isinstance(chunk, dict) else None


@dataclass
class SSEStreamAccumulator:
    """Accumulates streamed OpenAI-compatible SSE deltas for a single round."""

    content_parts: list[str] = field(default_factory=list)
    reasoning_parts: list[str] = field(default_factory=list)
    tool_calls_map: dict[int, dict[str, str]] = field(default_factory=dict)
    finish_reason: str | None = None
    stream_done: bool = False
    emitted_before_error: bool = False

    def ingest_event(self, line: str) -> dict[str, Any] | None:
        done, chunk = parse_sse_data_line(line)
        if done:
            self.stream_done = True
        elif line.startswith("data:") and chunk is None:
            raise ProviderStreamError("API gửi dữ liệu SSE không hợp lệ.")
        if chunk is not None and chunk.get("error") is not None:
            raise ProviderStreamError("API báo lỗi trong luồng phản hồi.")
        return chunk

    def validate_outcome(self, *, tools_allowed: bool) -> None:
        reason = self.finish_reason
        if reason == "content_filter":
            raise ProviderStreamError("Nhà cung cấp đã lọc phản hồi.")
        if reason not in (None, "stop", "tool_calls", "length"):
            raise ProviderStreamError("API trả trạng thái kết thúc không được hỗ trợ.")
        if reason == "length" and (not tools_allowed or not self.tool_calls_map):
            raise ProviderStreamError("Model đã chạm giới hạn độ dài phản hồi.")
        if self.tool_calls_map:
            if not tools_allowed or any(not call["name"].strip() for call in self.tool_calls_map.values()):
                raise ProviderStreamError("API trả lệnh công cụ không hợp lệ cho lượt này.")
            ids = [call["id"] for call in self.tool_calls_map.values() if call["id"]]
            if len(ids) != len(set(ids)):
                raise ProviderStreamError("API trả ID lệnh công cụ trùng lặp.")
        elif reason == "tool_calls" or not self.content_text.strip():
            raise ProviderStreamError("API không trả nội dung hoặc lệnh công cụ hợp lệ.")

    def reset(self) -> None:
        self.content_parts.clear()
        self.reasoning_parts.clear()
        self.tool_calls_map.clear()
        self.finish_reason = None
        self.stream_done = False
        self.emitted_before_error = False

    def ingest_choice(self, choice: dict[str, Any]) -> tuple[str | None, str | None, bool]:
        """Ingest ``choices[0]`` and return ``(content_tok, reasoning_tok, first_reasoning)``."""
        if choice.get("finish_reason"):
            self.finish_reason = str(choice["finish_reason"])
        delta = choice.get("delta") or {}
        if not isinstance(delta, dict):
            raise ProviderStreamError("API trả delta không hợp lệ.")

        r_tok = delta.get("reasoning_content")
        c_tok = delta.get("content")
        if any(token is not None and not isinstance(token, str) for token in (c_tok, r_tok)):
            raise ProviderStreamError("API trả nội dung delta không hợp lệ.")
        first_reasoning = False
        if r_tok:
            self.reasoning_parts.append(r_tok)
            first_reasoning = len(self.reasoning_parts) == 1

        if c_tok:
            self.emitted_before_error = True
            self.content_parts.append(c_tok)

        calls = delta.get("tool_calls") or []
        if not isinstance(calls, list):
            raise ProviderStreamError("API trả danh sách lệnh công cụ không hợp lệ.")
        for tc in calls:
            idx = tc.get("index", 0) if isinstance(tc, dict) else None
            if type(idx) is not int or not 0 <= idx < 128:
                raise ProviderStreamError("API trả chỉ số lệnh công cụ không hợp lệ.")
            entry = self.tool_calls_map.setdefault(idx, {"id": "", "name": "", "arguments": ""})
            fn = tc.get("function") or {}
            if (not isinstance(fn, dict) or any(
                value is not None and not isinstance(value, str)
                for value in (tc.get("id"), fn.get("name"), fn.get("arguments"))
            )):
                raise ProviderStreamError("API trả dữ liệu lệnh công cụ không hợp lệ.")
            if tc.get("id"):
                entry["id"] = tc["id"]
            if fn.get("name"):
                entry["name"] += fn["name"]
            if fn.get("arguments"):
                entry["arguments"] += fn["arguments"]
                if len(entry["arguments"]) > MAX_TOOL_ARGUMENT_CHARS:
                    raise ProviderStreamError("Tham số lệnh công cụ vượt giới hạn kích thước.")

        return (c_tok or None), (r_tok or None), first_reasoning

    @property
    def content_text(self) -> str:
        return "".join(self.content_parts)

    @property
    def reasoning_text(self) -> str:
        return "".join(self.reasoning_parts)

    def ordered_tool_calls(self) -> list[dict[str, str]]:
        return [self.tool_calls_map[k] for k in sorted(self.tool_calls_map)]

    def parsed_tool_arguments(self) -> list[dict[str, Any] | str]:
        """Reject a truncated tool round before any of its operations can commit."""
        calls = self.ordered_tool_calls()
        if self.finish_reason == "length":
            return ["Lượt sinh lệnh bị cắt. Hãy thử từng lệnh ngắn hơn."] * len(calls)
        parsed = []
        for call in calls:
            try:
                arguments = json.loads(call["arguments"] or "{}")
            except (ValueError, RecursionError):
                return ["Tham số JSON của lượt công cụ chưa hoàn chỉnh. Hãy gửi lại lượt này."] * len(calls)
            if not isinstance(arguments, dict):
                return ["Tham số của mỗi công cụ phải là đối tượng JSON."] * len(calls)
            parsed.append(arguments)
        return parsed


class DeltaFlusher:
    """Coalesces streamed tokens to avoid flooding WebSocket clients."""

    def __init__(self, interval_seconds: float = 0.075) -> None:
        self.interval_seconds = interval_seconds
        self.pending_delta = ""
        self.last_delta_at = 0.0
        self.sequence = 0

    def event_fields(self, delta: str, content: str, *, compact: bool) -> dict[str, Any]:
        self.sequence += 1
        if not compact or self.sequence % 8 == 1:
            return {"delta": delta, "content": content, "sequence": self.sequence}
        return {"delta": delta, "sequence": self.sequence}

    def push(self, token: str) -> None:
        self.pending_delta += token

    def should_flush(self, now: float) -> bool:
        return bool(self.pending_delta) and (now - self.last_delta_at >= self.interval_seconds)

    def take(self, now: float) -> str:
        chunk = self.pending_delta
        self.pending_delta = ""
        self.last_delta_at = now
        return chunk

    def drain(self) -> str:
        chunk = self.pending_delta
        self.pending_delta = ""
        return chunk
