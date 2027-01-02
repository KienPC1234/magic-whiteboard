"""Learning memory, exercises, mastery, and student prompt handlers."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from whiteboard.agent.student_interaction import (
    format_pending_prompt_event,
    teaching_checkpoint,
)
from whiteboard.context import MEMORY_FILES
from whiteboard.learning_sync import read_memory, sync_memory_markdown, write_memory
from whiteboard.models import new_id

if TYPE_CHECKING:
    from .executor import ToolCall


async def memory_get(call: ToolCall) -> dict[str, Any]:
    args = call.args
    allowed = dict(MEMORY_FILES)
    target = str(args.get("filename") or "").strip()
    if target:
        if target not in allowed:
            return {"ok": False, "error": f"Invalid memory file: {target}"}
        content = await asyncio.to_thread(read_memory, target) or ""
        return {"ok": True, "filename": target, "title": allowed[target], "content": content}
    items = []
    for fname, label in MEMORY_FILES:
        content = await asyncio.to_thread(read_memory, fname)
        if content is not None:
            items.append({"filename": fname, "title": label, "content": content[:2000]})
    return {"ok": True, "items": items}


async def memory_update(call: ToolCall) -> dict[str, Any]:
    args = call.args
    allowed = dict(MEMORY_FILES)
    fname = str(args.get("filename") or "").strip()
    if fname not in allowed:
        return {"ok": False, "error": f"Invalid memory file: {fname}"}
    content = str(args.get("content") or "")
    if len(content) > 200_000:
        return {"ok": False, "error": "Memory file content too large"}
    await asyncio.to_thread(write_memory, fname, content)
    return {"ok": True, "filename": fname, "title": allowed[fname]}


async def create_exercise(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    sess = call.session
    prompt_md = str(args.get("promptMd") or "").strip()
    if not prompt_md:
        return {"ok": False, "error": "promptMd không được để trống."}
    ex = agent.db.create_exercise(
        session_id=agent.session_id,
        prompt_md=prompt_md,
        subject=sess.subject or "Toán học",
        topic=str(args.get("topic") or sess.title),
        bloom_level=str(args.get("bloomLevel") or "apply"),
        hints=[str(h) for h in (args.get("hints") or [])],
        expected_solution=str(args.get("expectedSolution") or ""),
        verify_code=str(args.get("verifyCode") or ""),
    )
    await agent.broadcast({"type": "exercise_created", "sessionId": agent.session_id, "exercise": ex})
    return {"ok": True, "exerciseId": ex["id"]}


async def record_mastery(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    sess = call.session
    level = int(args.get("level") or 0)
    evidence = str(args.get("evidence") or "").strip()
    if level > 0 and not evidence:
        return {"ok": False, "error": "Cần ghi rõ bằng chứng từ câu trả lời hoặc bài làm của người học."}
    if level >= 3:
        low = evidence.casefold()
        has_passive_marker = any(
            phrase in low
            for phrase in (
                "đã giảng", "da giang", "đã giải thích", "da giai thich",
                "đã xem", "da xem", "đã nhớ", "da nho",
                "ai explained", "explained the concept", "watched simulation",
                "tổng kết", "tong ket",
            )
        )
        has_independent_proof = any(
            proof in low
            for proof in (
                "độc lập", "doc lap", "tự làm", "tu lam", "tự giải", "tu giai",
                "bài tập", "bai tap", "trả lời đúng", "tra loi dung",
                "solved independently", "verified", "independent",
            )
        )
        weak_only = (
            len(evidence) < 12
            or (has_passive_marker and not has_independent_proof)
            or (not has_independent_proof and low in {"correct", "đúng", "dung", "ok"})
        )
        if weak_only:
            return {
                "ok": False,
                "error": (
                    "Không thể đánh dấu mức thành thạo >= 3 chỉ dựa trên việc AI đã giảng, tổng kết hay tự báo cáo. "
                    "Cần bằng chứng người học tự giải đúng độc lập."
                ),
            }

    item = agent.db.upsert_topic_mastery(
        subject=str(args.get("subject") or sess.subject or "Toán học"),
        topic=str(args.get("topic") or sess.title),
        level=level,
        evidence=evidence[:2000],
        last_session_id=agent.session_id,
    )
    await asyncio.to_thread(sync_memory_markdown, agent.db)
    return {"ok": True, "mastery": item}


async def ask_student(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    pid = call.page_id
    question = str(args.get("question") or "").strip()
    if not question:
        return {"ok": False, "error": "question must not be empty."}
    hint = str(args.get("hint") or "").strip()
    focus_ids = [str(x) for x in (args.get("focusElementIds") or []) if x]
    run_id = str(context.get("_run_id") or new_id("run"))
    req_id = str(
        context.get("_request_id")
        or (agent.active_request.request_id if agent.active_request else new_id("req"))
    )
    prompt_id = new_id("prm")
    prompt_ctx = {
        "checkpoint": teaching_checkpoint(context, focus_ids or context.get("selectedIds") or []),
        "skipped_tools": context.get("_skipped_tools") or [],
    }
    agent.db.create_pending_prompt(
        session_id=agent.session_id,
        page_id=pid,
        request_id=req_id,
        run_id=run_id,
        question=question,
        hint=hint,
        focus_element_ids=focus_ids,
        context=prompt_ctx,
        prompt_id=prompt_id,
    )
    await agent.set_status("WAITING_FOR_STUDENT", question, run_id=run_id, request_id=req_id)
    await agent.broadcast(
        format_pending_prompt_event(
            prompt_id=prompt_id,
            session_id=agent.session_id,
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


HANDLERS = {
    "memory_get": memory_get,
    "memory_update": memory_update,
    "create_exercise": create_exercise,
    "record_mastery": record_mastery,
    "ask_student": ask_student,
}
