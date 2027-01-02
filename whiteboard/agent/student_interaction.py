"""Student prompt pause/resume formatting helpers for the agent runtime."""

from __future__ import annotations

from typing import Any

VALID_RESUME_ACTIONS = ("skip", "answer", "board_submit")

_CHECKPOINT_FIELDS = (
    "lectureId", "currentStepId", "lessonWorkspace", "hintLevel", "resumeMode",
    "withholdFinalAnswer", "originalGoal", "subject", "educationalLevel", "remainingRequirements",
    "documentId", "taskEvidence",
    "topic", "additionalRequirements",
)


def teaching_checkpoint(context: dict[str, Any], focus_ids: list[str]) -> dict[str, Any]:
    """Store references and teaching policy without provider messages or images."""
    return {
        "version": 1,
        **{key: context[key] for key in _CHECKPOINT_FIELDS if key in context},
        "selectedIds": [value[:128] for value in focus_ids[:12]],
        "documentScope": context.get("documentScope"),
        "boardRevision": context.get("boardRevision"),
    }


def normalize_prompt_action(action: str | None) -> str:
    return str(action or "answer").strip().lower()


def format_resume_context_lines(context: dict[str, Any]) -> list[str]:
    """Return LLM-only resume context lines without mutating the student's visible chat bubble."""
    if not context.get("resumedFromPromptId"):
        return []
    lines = ["[RESUME AFTER PAUSE]"]
    if context.get("originalQuestion"):
        lines.append(f"- Previous question: {context['originalQuestion']}")
    if context.get("originalGoal"):
        lines.append(f"- Original learning goal: {context['originalGoal']}")
    if context.get("remainingRequirements"):
        lines.append(f"- Unfinished deliverables: {', '.join(context['remainingRequirements'])}")
    p_action = str(context.get("promptAction") or "answer")
    if p_action == "skip":
        lines.append("- The learner skipped the question. Briefly offer a hint or the next step and continue.")
    elif p_action == "board_submit":
        lines.append("- The learner submitted their work on the board. Assess it before continuing.")
    else:
        lines.append("- Assess the learner's answer before guiding them to the next step.")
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
    saved = (resolved_prompt.get("context") or {}).get("checkpoint") or {}
    checkpoint = {key: saved[key] for key in (*_CHECKPOINT_FIELDS, "documentScope") if saved.get(key) is not None}
    live = context or {}
    same_page = live.get("pageId") in (None, resolved_prompt["pageId"])
    live_scope = {
        key: live[key] for key in ("selectedIds", "selectionBox", "viewport", "activeSimStates", "boardRevision")
        if same_page and key in live
    }
    cont_ctx: dict[str, Any] = {
        "selectedIds": saved.get("selectedIds") or resolved_prompt.get("focusElementIds") or [],
        **live_scope,
        **checkpoint,
        **({"clientId": live["clientId"]} if live.get("clientId") else {}),
        "pageId": resolved_prompt["pageId"],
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
