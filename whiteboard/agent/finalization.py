"""Terminal status, partial progress text, and checkpoint helpers for agent runs."""

from __future__ import annotations

from typing import Any

from whiteboard.agent.planning import TaskPlan
from whiteboard.agent.student_interaction import teaching_checkpoint
from whiteboard.pedagogy.intent import TeachingIntent

_LESSON_INTENTS = frozenset({
    TeachingIntent.NEW_TOPIC,
    TeachingIntent.FULL_LESSON,
    TeachingIntent.CONTINUE_LESSON,
})


def determine_terminal_status(
    plan: TaskPlan,
    *,
    hit_step_limit: bool,
    lesson_workspace: bool,
    intent: TeachingIntent,
) -> tuple[bool, str, str]:
    """Return ``(is_partial, db_message_status, chat_done_event_status)``."""
    remaining = plan.remaining
    is_partial = bool(remaining) or (
        hit_step_limit and (lesson_workspace or intent in _LESSON_INTENTS)
    )
    if is_partial:
        return True, "partial", "PARTIAL"
    return False, "completed", "SUCCESS"


def format_progress_label(plan: TaskPlan) -> str | None:
    """Return a concise Vietnamese progress string for multi-part tasks."""
    for step in plan.steps:
        if step.kind == "exercise" and step.expected_count > 1:
            return f"Đã hoàn thành {step.completed_count}/{step.expected_count} bài tập."
        if step.kind == "graph" and step.expected_count > 1:
            return f"Đã hiển thị {step.completed_count}/{step.expected_count} đồ thị."
        if step.kind == "worked_example" and step.expected_count > 1:
            return f"Đã trình bày {step.completed_count}/{step.expected_count} ví dụ."
        if step.kind == "pdf_reading" and step.page_range is not None:
            total = step.page_range[1] - step.page_range[0] + 1
            if total > 1:
                return f"Đã đọc {step.completed_count}/{total} trang tài liệu."
    return None


def build_final_assistant_text(
    active_text_buf: str,
    plan: TaskPlan,
    *,
    hit_step_limit: bool,
) -> str:
    """Compose the persisted assistant text, appending unresolved deliverables truthfully."""
    final_text = active_text_buf.strip()
    if not final_text and hit_step_limit:
        final_text = "Đã lưu phần làm được trên bảng. Bạn có thể gửi “Tiếp tục” để học tiếp."
    remaining = plan.remaining
    if remaining:
        suffix = "\n\nChưa xác nhận được: " + ", ".join(remaining) + "."
        if "Chưa xác nhận được:" not in final_text:
            final_text += suffix
    return final_text


def build_partial_checkpoint(
    tool_context: dict[str, Any],
    *,
    original_goal: str,
    resume_mode: str,
    hint_level: int,
    withhold_final_answer: bool,
    plan: TaskPlan,
    teaching_step: tuple[str, str] | None,
    created_lecture_id: str | None,
) -> dict[str, Any]:
    """Build a versioned checkpoint preserving unfinished deliverables without raw messages."""
    saved_state: dict[str, Any] = {
        **tool_context,
        "originalGoal": original_goal[:500],
        "resumeMode": resume_mode,
        "hintLevel": hint_level,
        "withholdFinalAnswer": withhold_final_answer,
        "remainingRequirements": plan.remaining,
        "taskEvidence": plan.checkpoint_evidence(),
    }
    if teaching_step:
        saved_state["lectureId"], saved_state["currentStepId"] = teaching_step
    elif created_lecture_id:
        saved_state["lectureId"] = created_lecture_id
    checkpoint = teaching_checkpoint(saved_state, saved_state.get("selectedIds") or [])
    checkpoint["pageId"] = tool_context.get("pageId")
    return checkpoint
