"""Lecture and lecture step handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from whiteboard.models import ExplanationBlock, LectureStepCreate
from whiteboard.pedagogy.teaching_prompt import title_revision_needed
from whiteboard.teaching import TeachingDirector

if TYPE_CHECKING:
    from .executor import ToolCall


async def create_lecture(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    context = call.turn
    sess = call.session
    pid = call.page_id
    subject = str(args.get("subject") or sess.subject).strip()[:60] or sess.subject
    title = str(args.get("title") or sess.title).strip()[:120] or sess.title
    original_title = context.get("originalBoardTitle")
    proposed_title = " ".join(str(args.get("boardTitle") or title).split()).strip("# \"“”")
    if args.get("title") and title_revision_needed(title):
        return {"ok": False, "error": "Rewrite title to name the lesson topic. Remove promises about speed or memorization."}
    if original_title and args.get("boardTitle") and title_revision_needed(proposed_title):
        return {"ok": False, "error": "Rewrite boardTitle as the specific topic shown in the folder. Remove promotional language."}
    lec = agent.db.create_lecture(
        session_id=agent.session_id,
        page_id=pid,
        title=title,
        subject=subject,
        summary=str(args.get("summary") or ""),
    )
    if context.get("organizeLesson"):
        organized = agent.db.organize_lesson_session(
            agent.session_id, subject, title, original_folder_id=context.get("originalFolderId"),
            folder_id=args.get("folderId"),
        )
        if organized:
            await agent.broadcast({"type": "session_updated", "session": organized.model_dump()})
            await agent.broadcast({"type": "folder_updated", "folderId": organized.folderId})
    if original_title and proposed_title and len(proposed_title) <= 72:
        renamed = agent.db.rename_generated_board(agent.session_id, original_title, proposed_title)
        if renamed:
            await agent.broadcast({"type": "session_updated", "session": renamed.model_dump()})
    await agent.broadcast({"type": "lecture_created", "lecture": lec.model_dump()})
    return {"ok": True, "lectureId": lec.id}


async def add_lecture_step(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    lec_id = str(args.get("lectureId") or "")
    lecture = agent.db.get_lecture(lec_id)
    if lecture.sessionId != agent.session_id:
        return {"ok": False, "error": f"Lecture not found: {lec_id}"}
    if title_revision_needed(args["title"]):
        return {"ok": False, "error": "Rewrite title to name the exact concept, operation, or question explained in narration."}
    highlight_ids = list(dict.fromkeys(args.get("highlightIds") or []))
    requested_ids = list(dict.fromkeys([*(args.get("elementIds") or []), *highlight_ids]))
    valid_ids = {el.id for el in agent.db.get_visible_elements_by_ids(agent.session_id, requested_ids)}
    if len(valid_ids) != len(requested_ids):
        return {"ok": False, "error": "Một số đối tượng không còn trên bảng hoặc không thuộc bài học này."}
    step_payload = LectureStepCreate(
        title=str(args.get("title") or "Bước giảng"),
        narration=str(args.get("narration") or ""),
        formulas=list(args.get("formulas") or []),
        elementIds=requested_ids,
        highlightIds=highlight_ids,
        simulationActions=args.get("simulationActions") or [],
        thinkingQuestion=args.get("thinkingQuestion"),
    )
    step = agent.db.add_lecture_step(lec_id, step_payload)
    await agent.broadcast({"type": "lecture_step_added", "lectureId": lec_id, "step": step.model_dump()})
    await TeachingDirector(agent.db, agent.broadcast).sync_from_lecture(
        agent.session_id,
        lecture.pageId,
        auto_play=True,
    )
    return {"ok": True, "stepId": step.stepId}


async def get_lecture_state(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    pid = call.page_id
    lec = agent.db.get_active_lecture(agent.session_id, pid)
    if not lec:
        return {"lecture": None, "steps": []}
    steps = agent.db.list_lecture_steps(lec.id)
    return {"lecture": lec.model_dump(), "steps": [s.model_dump() for s in steps]}


async def add_lecture_explanation(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    lec_id = str(args.get("lectureId") or "")
    step_id = str(args.get("stepId") or "")
    if agent.db.get_lecture(lec_id).sessionId != agent.session_id:
        return {"ok": False, "error": f"Lecture not found: {lec_id}"}
    block = ExplanationBlock(
        level=str(args.get("level") or "detailed"),
        title=str(args.get("title") or ""),
        content=str(args.get("content") or ""),
    )
    updated = agent.db.append_step_explanation(lec_id, step_id, block)
    await agent.broadcast({"type": "lecture_step_updated", "lectureId": lec_id, "step": updated.model_dump()})
    return {"ok": True, "lectureId": lec_id, "stepId": step_id}


async def link_lecture_elements(call: ToolCall) -> dict[str, Any]:
    agent = call.agent
    args = call.args
    lec_id = str(args.get("lectureId") or "")
    step_id = str(args.get("stepId") or "")
    el_ids = [str(x) for x in (args.get("elementIds") or [])]
    lecture = agent.db.get_lecture(lec_id)
    if lecture.sessionId != agent.session_id:
        return {"ok": False, "error": f"Lecture not found: {lec_id}"}
    live_ids = {el.id for el in agent.db.get_visible_elements_by_ids(agent.session_id, el_ids)}
    if live_ids != set(el_ids):
        return {"ok": False, "error": "Một số đối tượng không còn trên bảng hoặc không thuộc bài học này."}
    updated = agent.db.append_lecture_step_elements(lec_id, step_id, el_ids)
    await agent.broadcast({"type": "lecture_step_updated", "lectureId": lec_id, "step": updated.model_dump()})
    await TeachingDirector(agent.db, agent.broadcast).sync_from_lecture(
        agent.session_id,
        lecture.pageId,
        auto_play=False,
    )
    return {"ok": True, "lectureId": lec_id, "stepId": step_id, "elementIds": updated.elementIds}


HANDLERS = {
    "create_lecture": create_lecture,
    "add_lecture_step": add_lecture_step,
    "get_lecture_state": get_lecture_state,
    "add_lecture_explanation": add_lecture_explanation,
    "link_lecture_elements": link_lecture_elements,
}
