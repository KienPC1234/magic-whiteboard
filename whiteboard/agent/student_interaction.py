"""Student prompt pause/resume formatting helpers for the agent runtime."""

from __future__ import annotations

from typing import Any

VALID_RESUME_ACTIONS = ("skip", "answer", "board_submit")


def normalize_prompt_action(action: str | None) -> str:
    return str(action or "answer").strip().lower()


def format_resume_context_lines(context: dict[str, Any]) -> list[str]:
    """Return LLM-only resume context lines without mutating the student's visible chat bubble."""
    if not context.get("resumedFromPromptId"):
        return []
    lines = ["[TIẾP TỤC SAU CÂU HỎI TẠM DỪNG]"]
    if context.get("originalQuestion"):
        lines.append(f"- Câu hỏi trước đó: {context['originalQuestion']}")
    p_action = str(context.get("promptAction") or "answer")
    if p_action == "skip":
        lines.append("- Học sinh đã chọn bỏ qua câu hỏi này. Hãy điều chỉnh nhẹ nhàng, giải thích ngắn gọn gợi ý hoặc bước tiếp theo.")
    elif p_action == "board_submit":
        lines.append("- Học sinh đã nộp bài trực tiếp trên bảng trắng. Hãy đánh giá bài làm của học sinh trước khi tiếp tục.")
    else:
        lines.append("- Hãy đánh giá câu trả lời của học sinh trước khi tiếp tục hướng dẫn bước kế tiếp.")
    return lines


def build_student_resume_payload(
    resolved_prompt: dict[str, Any],
    action: str,
    response: str,
    context: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Build ``(visible_student_prompt, continuation_context)`` for prompt resumption."""
    norm_action = normalize_prompt_action(action)
    clean_response = str(response or "").strip()
    cont_ctx: dict[str, Any] = {
        **(context or {}),
        "pageId": (context or {}).get("pageId") or resolved_prompt["pageId"],
        "resumedFromPromptId": resolved_prompt["id"],
        "promptAction": norm_action,
        "originalQuestion": str(resolved_prompt.get("question") or ""),
    }
    if norm_action == "skip":
        cont_prompt = "Mình xin bỏ qua câu hỏi này."
    elif norm_action == "board_submit":
        cont_prompt = clean_response or "Mình đã nộp bài trên bảng trắng."
    else:
        cont_prompt = clean_response
    return cont_prompt, cont_ctx


def format_pending_prompt_event(
    *,
    prompt_id: str,
    session_id: str,
    page_id: str,
    request_id: str,
    run_id: str,
    question: str,
    hint: str,
    focus_element_ids: list[str],
) -> dict[str, Any]:
    return {
        "type": "student_prompt",
        "promptId": prompt_id,
        "sessionId": session_id,
        "pageId": page_id,
        "requestId": request_id,
        "runId": run_id,
        "question": question,
        "hint": hint,
        "focusElementIds": focus_element_ids,
        "status": "waiting",
    }


def format_prompt_resolved_event(
    *,
    prompt_id: str,
    session_id: str,
    resolved: dict[str, Any],
    status: str,
    action: str,
    student_response: str | None = None,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "type": "student_prompt_resolved",
        "promptId": prompt_id,
        "sessionId": session_id,
        "pageId": resolved["pageId"],
        "requestId": resolved["requestId"],
        "runId": resolved["runId"],
        "status": status,
        "action": action,
    }
    if student_response is not None:
        event["studentResponse"] = student_response
    return event
