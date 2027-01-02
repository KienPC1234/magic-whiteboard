import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { StudentPrompt, StudentPromptAction } from "../types";

export function normalizeStudentPrompt(raw: any, fallbackSessionId: string): StudentPrompt | null {
  const src = raw?.prompt && typeof raw.prompt === "object" ? raw.prompt : raw;
  const id = String(src?.id || raw?.promptId || "").trim();
  const question = String(src?.question || "").trim();
  if (!id || !question) return null;
  const sessionId = String(src?.sessionId || raw?.sessionId || fallbackSessionId || "");
  if (!sessionId) return null;
  return {
    id,
    sessionId,
    pageId: String(src?.pageId || raw?.pageId || ""),
    requestId: String(src?.requestId || raw?.requestId || ""),
    runId: String(src?.runId || raw?.runId || ""),
    question,
    hint: String(src?.hint || ""),
    focusElementIds: Array.isArray(src?.focusElementIds) ? src.focusElementIds.map(String) : [],
    status: (src?.status as StudentPrompt["status"]) || "waiting",
    studentResponse: src?.studentResponse ?? null,
    createdAt: src?.createdAt,
    updatedAt: src?.updatedAt,
  };
}

interface UseStudentPromptOptions {
  sessionId?: string | null;
  followTeacher: boolean;
  focusElementIds: (ids: string[]) => void;
  showToast: (msg: string) => void;
}

export function useStudentPrompt({
  sessionId,
  followTeacher,
  focusElementIds,
  showToast,
}: UseStudentPromptOptions) {
  const [activePrompt, setActivePrompt] = useState<StudentPrompt | null>(null);
  const activePromptRef = useRef<StudentPrompt | null>(null);
  const sessionIdRef = useRef<string | null>(sessionId ?? null);
  const followRef = useRef(followTeacher);
  const restoreSeqRef = useRef(0);

  activePromptRef.current = activePrompt;
  sessionIdRef.current = sessionId ?? null;
  followRef.current = followTeacher;

  // Clear prompt state whenever active session changes
  useEffect(() => {
    restoreSeqRef.current += 1;
    setActivePrompt((prev) => {
      if (!prev) return null;
      return sessionId && prev.sessionId === sessionId ? prev : null;
    });
  }, [sessionId]);

  const clearPrompt = useCallback(() => {
    setActivePrompt(null);
  }, []);

  const applyPendingPrompt = useCallback((rawPrompt: any, targetSessionId: string) => {
    const restored = rawPrompt ? normalizeStudentPrompt(rawPrompt, targetSessionId) : null;
    setActivePrompt(restored && restored.status === "waiting" ? restored : null);
  }, []);

  const restorePendingPrompts = useCallback(async (targetSessionId: string) => {
    const seq = ++restoreSeqRef.current;
    try {
      const promptRes = await api.getPendingPrompts(targetSessionId);
      if (seq !== restoreSeqRef.current || sessionIdRef.current !== targetSessionId) return;
      applyPendingPrompt(promptRes?.activePrompt, targetSessionId);
    } catch {
      // ignore transient prompt fetch errors
    }
  }, [applyPendingPrompt]);

  const handlePromptWSMessage = useCallback(
    (msg: { type: string; [key: string]: any }, curSession?: string | null): boolean => {
      if (msg.type === "student_prompt") {
        if (!curSession) return true;
        const nextPrompt = normalizeStudentPrompt(msg, curSession);
        if (!nextPrompt || nextPrompt.sessionId !== curSession) return true;
        if (
          activePromptRef.current?.id === nextPrompt.id &&
          activePromptRef.current?.updatedAt === nextPrompt.updatedAt
        ) {
          return true;
        }
        setActivePrompt(nextPrompt);
        if (nextPrompt.focusElementIds.length > 0 && followRef.current) {
          focusElementIds(nextPrompt.focusElementIds);
        }
        return true;
      }
      if (msg.type === "student_prompt_resolved") {
        const resolvedId = String(msg.promptId || msg.id || msg.prompt?.id || "");
        if (!resolvedId) return true;
        setActivePrompt((prev) => (prev && prev.id === resolvedId ? null : prev));
        return true;
      }
      return false;
    },
    [focusElementIds]
  );

  const handlePromptRespond = useCallback(
    async (action: StudentPromptAction, response?: string,
      context?: Omit<Parameters<typeof api.respondToPrompt>[1], "sessionId" | "action" | "response">) => {
      const curSessionId = sessionIdRef.current;
      const curPrompt = activePromptRef.current;
      if (!curSessionId || !curPrompt) return;
      const promptId = curPrompt.id;
      const res = await api.respondToPrompt(promptId, {
        sessionId: curSessionId,
        action,
        response,
        ...context,
      });
      if (sessionIdRef.current !== curSessionId) return;
      if (action === "hint") {
        if (res.prompt) {
          const updated = normalizeStudentPrompt(res.prompt, curSessionId);
          if (updated) setActivePrompt(updated);
        }
        return;
      }
      setActivePrompt((prev) => (prev && prev.id === promptId ? null : prev));
      if (action === "board_submit") {
        showToast("Đã nộp bài làm trên bảng cho giáo viên.");
      } else if (action === "skip") {
        showToast("Đã bỏ qua câu hỏi.");
      } else if (action === "cancel") {
        showToast("Đã hủy câu hỏi.");
      }
    },
    [showToast]
  );

  return {
    activePrompt,
    clearPrompt,
    applyPendingPrompt,
    restorePendingPrompts,
    handlePromptWSMessage,
    handlePromptRespond,
  };
}
