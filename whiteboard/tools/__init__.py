"""Tool registry package for the Magic Whiteboard AI agent."""

from __future__ import annotations

from whiteboard.tools.registry import (
    TOOL_REGISTRY,
    DedupPolicy,
    RetryPolicy,
    ToolRegistry,
    ToolSpec,
    call_dedup_key,
    get_tool_spec,
    validate_registry,
    validate_tool_args,
)

__all__ = [
    "TOOL_REGISTRY",
    "DedupPolicy",
    "RetryPolicy",
    "ToolRegistry",
    "ToolSpec",
    "call_dedup_key",
    "get_tool_spec",
    "validate_registry",
    "validate_tool_args",
]
