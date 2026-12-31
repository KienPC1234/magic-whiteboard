"""One OpenAI-compatible provider turn, including safe transport retries."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from .budget import ExecutionBudget
from .streaming import ProviderStreamError, SSEStreamAccumulator, collect_token_usage

_TRANSIENT_HTTP = {429, 500, 502, 503, 504}


async def stream_turn(
    client: httpx.AsyncClient,
    endpoint: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    *,
    tools_allowed: bool,
    budget: ExecutionBudget,
    metrics: dict[str, Any],
    on_token: Callable[[str], Awaitable[None]],
    on_status: Callable[[str], Awaitable[None]],
) -> SSEStreamAccumulator:
    acc = SSEStreamAccumulator()
    for attempt in range(3):
        acc.reset()
        usage_metrics: dict[str, int] = {}
        metrics["llmRequests"] += 1
        delay = 0.8 * (2**attempt)
        try:
            async with client.stream("POST", endpoint, headers=headers, json=payload) as response:
                if response.status_code in _TRANSIENT_HTTP and attempt < 2 and budget.can_retry(delay):
                    status = f"API tạm bận (HTTP {response.status_code}), đang thử lại…"
                elif response.status_code >= 400:
                    raise ProviderStreamError(f"API trả về HTTP {response.status_code}.")
                else:
                    async for line in response.aiter_lines():
                        chunk = acc.ingest_event(line)
                        if acc.stream_done:
                            break
                        if chunk is None:
                            continue
                        if isinstance(usage := chunk.get("usage"), dict):
                            usage_metrics.update(collect_token_usage(usage))
                        choices = chunk.get("choices")
                        if choices is None or choices == []:
                            continue
                        if not isinstance(choices, list) or not isinstance(choices[0], dict):
                            raise ProviderStreamError("API trả danh sách lựa chọn không hợp lệ.")
                        token, _, first_reasoning = acc.ingest_choice(choices[0])
                        if first_reasoning:
                            await on_status("Đang tìm cách giải thích…")
                        if token:
                            await on_token(token)
                    if not acc.stream_done and acc.finish_reason is None:
                        raise httpx.RemoteProtocolError("Luồng phản hồi kết thúc trước khi hoàn tất.")
                    acc.validate_outcome(tools_allowed=tools_allowed)
                    return acc
        except httpx.TransportError as error:
            if acc.emitted_before_error or attempt >= 2 or not budget.can_retry(delay):
                if isinstance(error, httpx.TimeoutException):
                    raise ProviderStreamError("API phản hồi quá thời gian chờ.") from error
                raise ProviderStreamError("Kết nối API kết thúc trước khi phản hồi hoàn tất.") from error
            status = "Mất kết nối tạm thời, đang thử lại…"
        finally:
            for key, value in usage_metrics.items():
                metrics[key] = metrics.get(key, 0) + value
        await on_status(status)
        await asyncio.sleep(delay)
    raise AssertionError("Provider retry loop must return or raise")
