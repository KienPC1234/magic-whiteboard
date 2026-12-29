"""Persistent Antigravity (`agy`) Agent Session Manager.

Runs ONE long-lived `agy --input-format stream-json --output-format stream-json`
subprocess per classroom session using stdin/stdout NDJSON streaming.
Cross-platform and Windows-safe via threaded line readers bridged into asyncio.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .db import WORKSPACE_ROOT, WhiteboardDB
from .models import new_id, utc_now_iso

BroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]

STATUS_LABELS_VI = {
    "IDLE": "Sẵn sàng.",
    "CONNECTING": "Đang kết nối với giáo viên AI…",
    "READY": "Đã kết nối và sẵn sàng.",
    "QUEUED": "Câu hỏi đã vào hàng đợi…",
    "READING_BOARD": "Đang đọc nội dung bảng…",
    "PROCESSING": "Đang suy nghĩ…",
    "CALCULATING": "Đang kiểm tra phép tính…",
    "WRITING": "Đang viết lên bảng…",
    "GENERATING_VISUAL": "Đang dựng đồ thị…",
    "RENDERING_FORMULA": "Đang trình bày công thức…",
    "CREATING_SIMULATION": "Đang tạo mô phỏng…",
    "RUNNING_PYTHON": "Đang chạy kiểm chứng Python…",
    "CHECKING_RESULT": "Đang kiểm tra kết quả…",
    "EXPORTING_DOCUMENT": "Đang xuất tài liệu PDF…",
    "WAITING_APPROVAL": "Đang chờ cấp quyền thao tác…",
    "COMPLETED": "Đã hoàn thành.",
    "CANCELLED": "Đã hủy tác vụ.",
    "ERROR": "Đã xảy ra lỗi.",
    "RECONNECTING": "Đang kết nối lại với phiên học…",
}


def find_agy_executable() -> str | None:
    return shutil.which("agy") or shutil.which("agy.exe")


@dataclass
class PendingRequest:
    request_id: str
    user_msg_id: str
    raw_prompt: str
    full_prompt: str
    context: dict[str, Any]
    attachments: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)


class PersistentAgentSession:
    """Manages one persistent `agy stream-json` subprocess bound to a classroom session."""

    def __init__(
        self,
        session_id: str,
        db: WhiteboardDB,
        broadcast: BroadcastFn,
        loop: asyncio.AbstractEventLoop,
        model: str | None = None,
    ) -> None:
        self.session_id = session_id
        self.db = db
        self.broadcast = broadcast
        self.loop = loop
        self.model = model or os.environ.get("CLASSROOM_MODEL")

        saved = self.db.get_classroom_agent(session_id)
        self.conversation_id: str | None = saved["conversation_id"] if saved else None
        self.workspace_path: str = saved["workspace_path"] if saved else str(WORKSPACE_ROOT)
        self.status: str = "IDLE"
        self.status_message: str = STATUS_LABELS_VI["IDLE"]
        self.active_request: PendingRequest | None = None
        self.active_assistant_msg_id: str | None = None
        self.active_text_buf: str = ""
        self.queue: deque[PendingRequest] = deque()
        self.seen_request_ids: OrderedDict[str, None] = OrderedDict()
        self._max_seen_request_ids = 500
        self.last_activity: str = utc_now_iso()
        self.stderr_tail: deque[str] = deque(maxlen=40)
        self.last_error: str | None = None
        self.current_task: dict[str, Any] | None = None

        self._proc: subprocess.Popen[str] | None = None
        self._stdout_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None
        self._write_lock = threading.Lock()
        self._cancel_requested = False

    @property
    def pid(self) -> int | None:
        return self._proc.pid if (self._proc and self._proc.poll() is None) else None

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def snapshot(self) -> dict[str, Any]:
        return {
            "sessionId": self.session_id,
            "conversationId": self.conversation_id,
            "workspacePath": self.workspace_path,
            "pid": self.pid,
            "running": self.is_running,
            "status": self.status,
            "statusMessage": self.status_message,
            "activeRequestId": self.active_request.request_id if self.active_request else None,
            "queueLength": len(self.queue),
            "queuedRequests": [{"requestId": q.request_id, "prompt": q.raw_prompt[:120]} for q in list(self.queue)],
            "lastActivity": self.last_activity,
            "lastError": self.last_error,
            "currentTask": self.current_task,
        }

    def _emit(self, payload: dict[str, Any]) -> None:
        asyncio.run_coroutine_threadsafe(self.broadcast(payload), self.loop)

    async def set_status(self, status: str, message: str | None = None, task: dict[str, Any] | None = None) -> None:
        self.status = status
        self.status_message = message or STATUS_LABELS_VI.get(status, status)
        self.last_activity = utc_now_iso()
        if task is not None:
            self.current_task = task
        elif status in ("IDLE", "READY", "COMPLETED", "CANCELLED"):
            self.current_task = None
        self.db.upsert_classroom_agent(
            self.session_id,
            conversation_id=self.conversation_id,
            workspace_path=self.workspace_path,
            pid=self.pid,
            status=self.status,
            status_message=self.status_message,
        )
        await self.broadcast({"type": "classroom_status", "agent": self.snapshot()})

    async def ensure_started(self, resume: bool = True) -> bool:
        if self.is_running:
            return True

        exe = find_agy_executable()
        if not exe:
            self.last_error = "Không tìm thấy lệnh agy trong PATH."
            await self.set_status("ERROR", self.last_error)
            return False

        await self.set_status("CONNECTING", STATUS_LABELS_VI["CONNECTING"])

        cmd = [
            exe,
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--mode",
            "accept-edits",
        ]
        if resume and self.conversation_id:
            cmd.extend(["--conversation", self.conversation_id])
        if self.model:
            cmd.extend(["--model", self.model])

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self._proc = subprocess.Popen(
                cmd,
                cwd=self.workspace_path,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
        except Exception as exc:
            self.last_error = f"Không thể khởi chạy agy: {exc}"
            await self.set_status("ERROR", self.last_error)
            return False

        self.last_error = None
        self._stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()

        await self.set_status("READY", STATUS_LABELS_VI["READY"])
        return True

    def _read_stderr(self) -> None:
        proc = self._proc
        if not proc or not proc.stderr:
            return
        for raw_line in proc.stderr:
            line = raw_line.strip()
            if not line:
                continue
            self.stderr_tail.append(line)
            low = line.lower()
            if "permission" in low and ("denied" in low or "approval" in low or "refused" in low):
                self._emit(
                    {
                        "type": "classroom_status",
                        "agent": {**self.snapshot(), "status": "WAITING_APPROVAL", "statusMessage": STATUS_LABELS_VI["WAITING_APPROVAL"]},
                    }
                )

    def _read_stdout(self) -> None:
        proc = self._proc
        if not proc or not proc.stdout:
            return
        buffer = ""
        while True:
            chunk = proc.stdout.readline()
            if not chunk:
                break
            buffer += chunk
            if not buffer.endswith("\n"):
                continue
            line = buffer.strip()
            buffer = ""
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            asyncio.run_coroutine_threadsafe(self._handle_event(event), self.loop)

        # Process exited
        asyncio.run_coroutine_threadsafe(self._handle_exit(), self.loop)

    async def _handle_exit(self) -> None:
        if self._cancel_requested:
            self._cancel_requested = False
            await self.set_status("CANCELLED", STATUS_LABELS_VI["CANCELLED"])
            return
        if self.active_assistant_msg_id and self.active_request:
            err_msg = "Tiến trình agy đã dừng bất ngờ."
            if self.stderr_tail:
                err_msg += f" ({self.stderr_tail[-1][:180]})"
            self.db.update_chat_message(self.active_assistant_msg_id, status="error", error=err_msg)
            await self.broadcast(
                {
                    "type": "chat_error",
                    "sessionId": self.session_id,
                    "messageId": self.active_assistant_msg_id,
                    "requestId": self.active_request.request_id,
                    "error": err_msg,
                }
            )
            self.active_request = None
            self.active_assistant_msg_id = None
            self.last_error = err_msg
            await self.set_status("ERROR", err_msg)
        else:
            await self.set_status("IDLE", "Phiên agy đã dừng.")

    async def _handle_event(self, ev: dict[str, Any]) -> None:
        etype = ev.get("event")
        if etype == "init":
            cid = ev.get("conversation_id")
            if cid:
                self.conversation_id = cid
            await self.set_status("READY", STATUS_LABELS_VI["READY"])
            return

        if etype == "step_update":
            su = ev.get("step_update") or {}
            cid = su.get("conversation_id")
            if cid and not self.conversation_id:
                self.conversation_id = cid
            step_type = str(su.get("step_type") or "")
            state = str(su.get("state") or "")
            delta = su.get("text_delta") or ""

            if step_type == "agent_response":
                if delta:
                    self.active_text_buf += delta
                    if self.active_assistant_msg_id:
                        await self.broadcast(
                            {
                                "type": "chat_delta",
                                "sessionId": self.session_id,
                                "messageId": self.active_assistant_msg_id,
                                "requestId": self.active_request.request_id if self.active_request else None,
                                "delta": delta,
                                "content": self.active_text_buf,
                            }
                        )
                if state == "ACTIVE" and self.status not in ("WRITING", "GENERATING_VISUAL", "CREATING_SIMULATION"):
                    await self.set_status("PROCESSING", STATUS_LABELS_VI["PROCESSING"])
            elif step_type and step_type != "user_input":
                low = step_type.lower()
                if "run_command" in low:
                    await self.set_status("RUNNING_PYTHON", "Đang chạy kiểm chứng hoặc công cụ…")
                elif "read_file" in low or "search" in low:
                    await self.set_status("READING_BOARD", STATUS_LABELS_VI["READING_BOARD"])
                elif "write" in low or "edit" in low:
                    await self.set_status("WRITING", STATUS_LABELS_VI["WRITING"])
                elif "permission" in low:
                    await self.set_status("WAITING_APPROVAL", STATUS_LABELS_VI["WAITING_APPROVAL"])
                else:
                    await self.set_status("PROCESSING", f"Đang thực thi bước ({step_type})…")
            return

        if etype == "result":
            res = ev.get("result") or {}
            cid = res.get("conversation_id")
            if cid:
                self.conversation_id = cid
            status_str = str(res.get("status") or "SUCCESS").upper()
            final_text = str(res.get("response") or self.active_text_buf).strip()
            dur = res.get("duration_seconds")

            if self.active_assistant_msg_id:
                is_ok = status_str == "SUCCESS"
                msg_row = self.db.update_chat_message(
                    self.active_assistant_msg_id,
                    content=final_text or self.active_text_buf,
                    status="completed" if is_ok else "error",
                    duration_seconds=float(dur) if isinstance(dur, (int, float)) else None,
                    error=None if is_ok else status_str,
                )
                await self.broadcast(
                    {
                        "type": "chat_done",
                        "sessionId": self.session_id,
                        "message": msg_row,
                        "requestId": self.active_request.request_id if self.active_request else None,
                        "status": status_str,
                        "durationSeconds": dur,
                    }
                )

            self.active_request = None
            self.active_assistant_msg_id = None
            self.active_text_buf = ""

            if status_str == "SUCCESS":
                await self.set_status("COMPLETED", STATUS_LABELS_VI["COMPLETED"])
            else:
                self.last_error = f"Lượt phản hồi kết thúc với trạng thái: {status_str}"
                await self.set_status("ERROR", self.last_error)

            # Immediately pump next queued message if any
            if self.queue:
                await self._dispatch_next()
            else:
                await self.set_status("IDLE", STATUS_LABELS_VI["IDLE"])

    def build_context_prompt(self, user_prompt: str, context: dict[str, Any], attachments: list[dict[str, Any]]) -> str:
        """Build a concise structured prompt injecting only relevant classroom context deltas."""
        lines = [
            "[NGỮ CẢNH LỚP HỌC HIỆN TẠI]",
            f"- Whiteboard sessionId: {self.session_id}",
        ]
        if context.get("pageId"):
            lines.append(f"- Page ID: {context['pageId']}")
        if context.get("lectureTitle"):
            lines.append(f"- Bài giảng hiện tại: {context['lectureTitle']}")
        if context.get("currentStepId"):
            lines.append(f"- Teaching Step hiện tại: {context['currentStepId']}")
        if context.get("selectedIds"):
            lines.append(f"- Element IDs đang chọn: {', '.join(context['selectedIds'][:12])}")
        if context.get("mathSources"):
            lines.append(f"- Công thức đang chọn: {' ; '.join(str(m)[:120] for m in context['mathSources'][:6])}")
        if context.get("selectionBox"):
            lines.append(f"- Vùng khoanh (bbox): {json.dumps(context['selectionBox'])}")
        if context.get("highlightedText"):
            lines.append(f"- Đoạn Lecture Script đang bôi đen: \"{str(context['highlightedText'])[:350]}\"")
        if attachments:
            paths = [a.get("path") or a.get("url") for a in attachments if a.get("path") or a.get("url")]
            if paths:
                lines.append(f"- Tài liệu/ảnh đính kèm: {', '.join(paths)}")
        lines.append(
            "- Hướng dẫn: Khi cần đọc/viết bảng hoặc cập nhật Lecture Script, hãy dùng MCP `whiteboard_*` / `lecture_*` hoặc CLI `uv run python tools/board.py`. "
            "Trả lời ngắn gọn, tự nhiên bằng tiếng Việt (không dùng mã LaTeX thô trong đoạn chat; dùng Unicode hoặc viết công thức đẹp lên bảng)."
        )
        lines.append("")
        lines.append(f"[CÂU HỎI HỌC SINH]\n{user_prompt}")
        return "\n".join(lines)

    async def enqueue_message(
        self,
        raw_prompt: str,
        *,
        request_id: str | None = None,
        context: dict[str, Any] | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        rid = request_id or new_id("req")
        if rid in self.seen_request_ids:
            return {"ok": True, "deduplicated": True, "requestId": rid, "agent": self.snapshot()}
        self.seen_request_ids[rid] = None
        if len(self.seen_request_ids) > self._max_seen_request_ids:
            self.seen_request_ids.popitem(last=False)

        ctx = context or {}
        atts = attachments or []
        user_msg = self.db.add_chat_message(
            self.session_id, "user", raw_prompt, request_id=rid, status="sent", context=ctx, attachments=atts
        )
        await self.broadcast({"type": "chat_message", "sessionId": self.session_id, "message": user_msg})

        req = PendingRequest(
            request_id=rid,
            user_msg_id=user_msg["id"],
            raw_prompt=raw_prompt,
            full_prompt=self.build_context_prompt(raw_prompt, ctx, atts),
            context=ctx,
            attachments=atts,
        )
        self.queue.append(req)

        if self.active_request is None:
            await self._dispatch_next()
        else:
            await self.broadcast({"type": "classroom_status", "agent": self.snapshot()})
        return {"ok": True, "requestId": rid, "userMessage": user_msg, "agent": self.snapshot()}

    async def _dispatch_next(self) -> None:
        if not self.queue or self.active_request is not None:
            return
        started = await self.ensure_started(resume=True)
        if not started or not self._proc or not self._proc.stdin:
            return

        req = self.queue.popleft()
        self.active_request = req
        self.active_text_buf = ""
        assistant_msg = self.db.add_chat_message(
            self.session_id, "assistant", "", request_id=req.request_id, status="streaming"
        )
        self.active_assistant_msg_id = assistant_msg["id"]
        await self.broadcast({"type": "chat_message", "sessionId": self.session_id, "message": assistant_msg})
        await self.set_status("PROCESSING", STATUS_LABELS_VI["PROCESSING"])

        payload = {"event": "user", "message": {"content": req.full_prompt}}
        try:
            with self._write_lock:
                self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                self._proc.stdin.flush()
        except Exception as exc:
            err_msg = f"Không gửi được tin nhắn tới agy: {exc}"
            self.db.update_chat_message(assistant_msg["id"], status="error", error=err_msg)
            self.active_request = None
            self.active_assistant_msg_id = None
            self.last_error = err_msg
            await self.set_status("ERROR", err_msg)

    async def cancel_active(self) -> dict[str, Any]:
        """Stop the currently running turn cleanly by terminating and allowing resume on next turn."""
        if not self.is_running:
            return {"ok": False, "message": "Không có tác vụ đang chạy."}
        self._cancel_requested = True
        if self.active_assistant_msg_id:
            self.db.update_chat_message(self.active_assistant_msg_id, status="cancelled", content=self.active_text_buf)
            await self.broadcast(
                {
                    "type": "chat_cancelled",
                    "sessionId": self.session_id,
                    "messageId": self.active_assistant_msg_id,
                    "requestId": self.active_request.request_id if self.active_request else None,
                }
            )
        proc = self._proc
        self._proc = None
        self.active_request = None
        self.active_assistant_msg_id = None
        self.active_text_buf = ""
        try:
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass
        await self.set_status("CANCELLED", STATUS_LABELS_VI["CANCELLED"])
        return {"ok": True, "agent": self.snapshot()}

    async def stop(self) -> None:
        self._cancel_requested = True
        proc = self._proc
        self._proc = None
        if proc and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        await self.set_status("IDLE", "Đã dừng phiên agy.")


class AgentSessionManager:
    """Global registry ensuring exactly one persistent agy process per classroom session."""

    def __init__(self, db: WhiteboardDB, broadcast: BroadcastFn) -> None:
        self.db = db
        self.broadcast = broadcast
        self._sessions: dict[str, PersistentAgentSession] = {}

    def get(self, session_id: str) -> PersistentAgentSession:
        if session_id not in self._sessions:
            loop = asyncio.get_running_loop()
            self._sessions[session_id] = PersistentAgentSession(session_id, self.db, self.broadcast, loop)
        return self._sessions[session_id]

    async def stop_all(self) -> None:
        for sess in list(self._sessions.values()):
            await sess.stop()
