"""Persistent AI Classroom and bidirectional agent session routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..agent_protocol import AgentQueueFull
from ..context import AppContext
from ..llm_config import (
    RESPONSE_LANGUAGES,
    load_llm_config,
    mask_llm_config,
    save_llm_config,
)
from ..models import BBox, new_id
from ..teaching import TeachingDirector


class ChatRequest(BaseModel):
    sessionId: str | None = None
    pageId: str | None = None
    prompt: str
    requestId: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    attachments: list[dict[str, Any]] = Field(default_factory=list)


class PromptRespondRequest(BaseModel):
    sessionId: str | None = None
    action: str
    response: str = ""
    pageId: str | None = None
    clientId: str | None = Field(default=None, max_length=128)
    selectedIds: list[str] | None = Field(default=None, max_length=12)
    selectionBox: BBox | None = None


_PROMPT_ACTION_STATUS: dict[str, str] = {
    "answer": "answered",
    "board_submit": "answered",
    "hint": "waiting",
    "skip": "skipped",
    "cancel": "cancelled",
}


def build_classroom_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    db = ctx.db
    hub = ctx.hub
    agent_mgr = ctx.agent_mgr

    def get_session(session_id: str | None):
        try:
            return db.get_session(session_id)
        except KeyError as exc:
            raise HTTPException(404, "Không tìm thấy bài học.") from exc

    @router.get("/api/classroom/llm-config")
    async def get_llm_config() -> dict[str, Any]:
        return {"ok": True, "config": mask_llm_config(load_llm_config())}

    @router.post("/api/classroom/llm-config")
    async def update_llm_config(payload: dict[str, Any]) -> dict[str, Any]:
        if "responseLanguage" in payload and payload["responseLanguage"] not in RESPONSE_LANGUAGES:
            raise HTTPException(422, "Ngôn ngữ trả lời không hợp lệ.")
        async with agent_mgr.lifecycle_lock:
            prev_provider = load_llm_config().get("provider")
            saved = save_llm_config(payload)
            if saved.get("provider") != prev_provider:
                await agent_mgr.reset_all()
        await hub.broadcast({"type": "llm_config_updated", "config": mask_llm_config(saved)})
        return {"ok": True, "config": mask_llm_config(saved)}

    @router.get("/api/classroom/status")
    async def classroom_status(session_id: str | None = None) -> dict[str, Any]:
        async with agent_mgr.lifecycle_lock:
            sess = get_session(session_id) if session_id else db.latest_session()
            if not sess:
                return {"ok": True, "sessionId": None, "agent": None}
            agent = agent_mgr.get(sess.id)
            return {"ok": True, "sessionId": sess.id, "agent": agent.snapshot()}

    @router.post("/api/classroom/start")
    async def classroom_start(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        async with agent_mgr.lifecycle_lock:
            data = payload or {}
            session_id = data.get("sessionId")
            sess = get_session(session_id) if session_id else db.latest_session()
            if not sess:
                return {"ok": True, "agent": None}
            agent = agent_mgr.get(sess.id)
            ok = await agent.ensure_started(resume=bool(data.get("resume", True)))
            return {"ok": ok, "agent": agent.snapshot()}

    @router.post("/api/classroom/stop")
    async def classroom_stop(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        async with agent_mgr.lifecycle_lock:
            data = payload or {}
            session_id = data.get("sessionId")
            sess = get_session(session_id) if session_id else db.latest_session()
            if not sess:
                return {"ok": True, "agent": None}
            agent = agent_mgr.get(sess.id)
            await agent.stop()
            return {"ok": True, "agent": agent.snapshot()}

    @router.post("/api/classroom/cancel")
    async def classroom_cancel(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        async with agent_mgr.lifecycle_lock:
            data = payload or {}
            sess = get_session(data.get("sessionId"))
            agent = agent_mgr.get(sess.id)
            request_id = data.get("requestId")
            if request_id is not None and (not isinstance(request_id, str) or not request_id.strip()):
                raise HTTPException(422, "ID câu hỏi không hợp lệ.")
            return await agent.cancel_active(request_id)

    @router.get("/api/classroom/messages")
    async def classroom_messages(session_id: str | None = None, limit: int = 120) -> dict[str, Any]:
        async with agent_mgr.lifecycle_lock:
            sess = get_session(session_id)
            msgs = db.list_chat_messages(sess.id, limit=max(1, min(limit, 500)))
            agent = agent_mgr.get(sess.id)
            if hasattr(agent, "chat_snapshot"):
                msgs = agent.chat_snapshot(msgs)
            return {"sessionId": sess.id, "messages": msgs, "agent": agent.snapshot()}

    @router.delete("/api/classroom/messages")
    async def clear_classroom_messages(
        session_id: str | None = None,
        reset_agent: bool = True,
    ) -> dict[str, Any]:
        async with agent_mgr.lifecycle_lock:
            sess = get_session(session_id)
            if reset_agent:
                await agent_mgr.remove(sess.id)
                db.clear_classroom_agent(sess.id)
            agent = agent_mgr.get(sess.id).snapshot()
            if agent["activeRequestId"] or agent["queueLength"] or db.get_active_pending_prompt(sess.id):
                raise HTTPException(409, "Hãy dừng phản hồi trước khi xóa lịch sử chat.")
            deleted = db.clear_chat_messages(sess.id)
            await hub.broadcast({"type": "chat_cleared", "sessionId": sess.id, "deleted": deleted, "agent": agent})
            return {"ok": True, "sessionId": sess.id, "deleted": deleted, "agentReset": reset_agent}

    @router.post("/api/classroom/chat")
    async def classroom_chat(payload: ChatRequest) -> dict[str, Any]:
        prompt = payload.prompt.strip()
        if not prompt:
            raise HTTPException(400, "Câu hỏi đang trống.")
        async with agent_mgr.lifecycle_lock:
            sess = get_session(payload.sessionId)
            pid = payload.pageId or sess.activePageId
            if pid and not any(page.id == pid for page in db.list_pages(sess.id)):
                raise HTTPException(404, "Trang không thuộc bài học này.")

            context = {**payload.context, "pageId": pid}
            for key in (
                "taskEvidence", "taskCheckpoint", "originalGoal", "resumeMode", "documentScope",
                "remainingRequirements", "withholdFinalAnswer", "resumedFromPromptId", "promptAction", "originalQuestion",
            ):
                context.pop(key, None)
            context["originalBoardTitle"] = sess.title if context.get("lessonWorkspace") and context.get("automaticTitle") is True else None
            context["folderPath"] = db.get_folder_path(sess.folderId) if context.get("lessonWorkspace") else []
            context.pop("lessonFolders", None)
            context.pop("originalFolderId", None)
            if context.get("lessonWorkspace") and context.get("organizeLesson") is True:
                context["originalFolderId"] = sess.folderId
                context["lessonFolders"] = db.lesson_folder_paths()
            else:
                context.pop("organizeLesson", None)
            context.pop("selectedContent", None)
            box = context.get("selectionBox")
            if box is not None:
                try:
                    context["selectionBox"] = BBox.model_validate(box).model_dump()
                except ValueError as exc:
                    raise HTTPException(422, "Vùng chọn không hợp lệ.") from exc
            selected = context.get("selectedIds", sess.selectionIds)
            if not isinstance(selected, list) or not all(isinstance(item, str) for item in selected):
                raise HTTPException(422, "Danh sách đối tượng đã chọn không hợp lệ.")
            context["selectedIds"] = []
            context.pop("selectedVisual", None)
            context.pop("selectedDocument", None)
            if pid and selected:
                elements = db.get_visible_elements_by_ids(sess.id, selected[:32], pid)
                context["selectedIds"] = [element.id for element in elements]
                context["selectedContent"] = [
                    {"id": element.id, "type": element.type, "text": (element.content or "")[:240]}
                    for element in elements
                    if element.type in {"text", "sticky", "shape"} and element.content
                ][:6]
                if any(element.type in {"stroke", "image", "pdf_page", "shape", "arrow"} for element in elements):
                    context["selectedVisual"] = True
                if any(element.type == "pdf_page" for element in elements):
                    context["selectedDocument"] = True
                if elements and not context.get("mathSources"):
                    context["mathSources"] = [element.mathSource for element in elements if element.mathSource]
                if elements and "selectionBox" not in context and sess.selectionBox:
                    context["selectionBox"] = sess.selectionBox.model_dump()
            if pid and not payload.attachments:
                director = TeachingDirector(db, hub.broadcast)
                interruption = await director.handle_student_message(sess.id, pid, prompt)
                if interruption.get("handledDirectly"):
                    rid = payload.requestId or new_id("req")
                    user_msg = db.add_chat_message(
                        sess.id,
                        role="user",
                        content=prompt,
                        request_id=rid,
                        status="completed",
                        context={"pageId": pid, "interruptionKind": interruption["interruptionKind"]},
                    )
                    reply_msg = db.add_chat_message(
                        sess.id,
                        role="assistant",
                        content=str(interruption.get("assistantReply") or "Đã cập nhật trạng thái bài giảng."),
                        request_id=rid,
                        status="completed",
                        context={"pageId": pid, "interruptionKind": interruption["interruptionKind"]},
                    )
                    await hub.broadcast({"type": "chat_message", "sessionId": sess.id, "message": user_msg})
                    await hub.broadcast({"type": "chat_message", "sessionId": sess.id, "message": reply_msg})
                    return {
                        "ok": True,
                        "requestId": rid,
                        "handledDirectly": True,
                        "interruptionKind": interruption["interruptionKind"],
                        "userMessage": user_msg,
                        "assistantMessage": reply_msg,
                        "timeline": interruption.get("timeline"),
                        "agent": agent_mgr.get(sess.id).snapshot(),
                    }
                if interruption.get("presentationContext"):
                    context["presentationContext"] = interruption["presentationContext"]
            try:
                return await agent_mgr.get(sess.id).enqueue_message(
                    prompt,
                    request_id=payload.requestId,
                    context=context,
                    attachments=payload.attachments,
                )
            except AgentQueueFull as exc:
                raise HTTPException(429, "Hàng đợi AI đã đầy. Vui lòng đợi một câu hỏi hoàn tất rồi thử lại.") from exc

    @router.post("/api/classroom/status")
    async def classroom_set_status_api(payload: dict[str, Any]) -> dict[str, Any]:
        async with agent_mgr.lifecycle_lock:
            sess = get_session(payload.get("sessionId"))
            agent = agent_mgr.get(sess.id)
            snapshot = agent.snapshot()
            if snapshot.get("provider") == "openai_compat" and (
                snapshot.get("activeRequestId") or snapshot.get("activePrompt") or snapshot.get("queueLength")
            ):
                raise HTTPException(409, "Giáo viên AI đang điều phối lượt hiện tại.")
            status = str(payload.get("status") or "PROCESSING").upper()
            await agent.set_status(status, message=payload.get("message"), task=payload.get("task"))
            return {"ok": True, "agent": agent.snapshot()}

    @router.get("/api/classroom/prompts")
    async def list_classroom_prompts(session_id: str | None = None) -> dict[str, Any]:
        sess = get_session(session_id)
        return {
            "ok": True,
            "sessionId": sess.id,
            "activePrompt": db.get_active_pending_prompt(sess.id),
            "prompts": db.list_pending_prompts(sess.id),
        }

    @router.post("/api/classroom/prompts/{prompt_id}/respond")
    async def respond_classroom_prompt(prompt_id: str, payload: PromptRespondRequest) -> dict[str, Any]:
        action = payload.action.strip()
        if action not in _PROMPT_ACTION_STATUS:
            raise HTTPException(
                400,
                f"Invalid action '{action}'. Allowed: {', '.join(sorted(_PROMPT_ACTION_STATUS))}",
            )
        async with agent_mgr.lifecycle_lock:
            sess = get_session(payload.sessionId)
            response_context: dict[str, Any] = {"pageId": payload.pageId, "clientId": payload.clientId}
            if action == "board_submit" and payload.pageId and payload.selectedIds is not None:
                response_context["selectedIds"] = [
                    element.id for element in db.get_visible_elements_by_ids(sess.id, payload.selectedIds, payload.pageId)
                ]
                if payload.selectionBox:
                    response_context["selectionBox"] = payload.selectionBox.model_dump()
            res = await agent_mgr.get(sess.id).respond_to_prompt(
                prompt_id, action=action, response=payload.response, context=response_context,
            )
            if not (res.get("ignored") and res.get("reason") == "unsupported_backend"):
                if res.get("reason") == "prompt_not_active":
                    raise HTTPException(404, "Không tìm thấy câu hỏi đang chờ hoặc câu hỏi đã được xử lý.")
                if not res.get("ok") and res.get("error"):
                    raise HTTPException(422, res["error"])
                return res
            if action == "hint":
                prompt = db.get_pending_prompt(prompt_id)
                if not prompt or prompt["sessionId"] != sess.id or prompt["status"] != "waiting":
                    raise HTTPException(404, "Không tìm thấy câu hỏi đang chờ hoặc câu hỏi đã được xử lý.")
                return {"ok": True, "action": "hint", "hint": prompt["hint"], "prompt": prompt}
            resolved = db.resolve_pending_prompt(
                prompt_id,
                _PROMPT_ACTION_STATUS[action],
                payload.response,
                session_id=sess.id,
            )
        if resolved is None:
            raise HTTPException(404, "Không tìm thấy câu hỏi đang chờ hoặc câu hỏi đã được xử lý.")
        await hub.broadcast(
            {
                "type": "student_prompt_resolved",
                "promptId": prompt_id,
                "sessionId": sess.id,
                "pageId": resolved["pageId"],
                "requestId": resolved["requestId"],
                "runId": resolved["runId"],
                "status": resolved["status"],
                "action": action,
                "studentResponse": payload.response,
            }
        )
        return {"ok": True, "sessionId": sess.id, "prompt": resolved, "action": action}

    @router.post("/api/classroom/visual-placeholder")
    async def classroom_visual_placeholder(payload: dict[str, Any]) -> dict[str, Any]:
        sess = get_session(payload.get("sessionId"))
        pid = payload.get("pageId") or sess.activePageId
        await hub.broadcast(
            {
                "type": "visual_placeholder",
                "sessionId": sess.id,
                "pageId": pid,
                "action": payload.get("action", "prepare"),
                "elementId": payload.get("elementId"),
                "label": payload.get("label", "Đang dựng đồ thị…"),
                "bbox": payload.get("bbox"),
            }
        )
        return {"ok": True}

    return router
