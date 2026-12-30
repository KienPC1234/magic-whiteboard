import { useCallback, useRef } from "react";
import { api } from "../api";
import type { AuthorType, UndoRedoResponse } from "../types";

interface UseBoardHistoryOptions {
  sessionId?: string | null;
  pageId?: string;
  showToast: (msg: string) => void;
  onRefreshState?: (sessionId: string, pageId?: string) => Promise<void> | void;
}

export function formatUndoRedoMessage(result: UndoRedoResponse, successMsg?: string): string | null {
  const conflictCount = result.conflicts?.length ?? 0;
  const skippedCount = result.skippedIds?.length ?? 0;
  if (conflictCount > 0 && skippedCount > 0) {
    return `Đã giữ lại ${conflictCount} chỉnh sửa mới hơn do xung đột (bỏ qua ${skippedCount} mục).`;
  }
  if (conflictCount > 0) {
    return `Đã giữ lại ${conflictCount} chỉnh sửa mới hơn do xung đột.`;
  }
  if (skippedCount > 0) {
    return result.ok
      ? `Đã hoàn tất thao tác (bỏ qua ${skippedCount} mục không còn tồn tại).`
      : result.message || `Không áp dụng được (${skippedCount} mục bị bỏ qua).`;
  }
  if (result.ok && successMsg) return successMsg;
  if (!result.ok && result.message) return result.message;
  return null;
}

export function useBoardHistory({
  sessionId,
  pageId,
  showToast,
  onRefreshState,
}: UseBoardHistoryOptions) {
  const sessionIdRef = useRef(sessionId);
  const pageIdRef = useRef(pageId);
  const onRefreshRef = useRef(onRefreshState);
  sessionIdRef.current = sessionId;
  pageIdRef.current = pageId;
  onRefreshRef.current = onRefreshState;

  const notifyUndoRedo = useCallback(
    (result: UndoRedoResponse, successMsg?: string) => {
      const msg = formatUndoRedoMessage(result, successMsg);
      if (msg) showToast(msg);
      const conflictCount = result.conflicts?.length ?? 0;
      const sid = sessionIdRef.current;
      if (conflictCount > 0 && sid && onRefreshRef.current) {
        Promise.resolve(onRefreshRef.current(sid, pageIdRef.current)).catch(() => {});
      }
    },
    [showToast]
  );

  const runUndo = useCallback(
    async (
      author: AuthorType = "student",
      successMsg?: string,
      overrideSessionId?: string,
      overridePageId?: string
    ): Promise<UndoRedoResponse | null> => {
      const sid = overrideSessionId ?? sessionIdRef.current;
      const pid = overridePageId ?? pageIdRef.current;
      if (!sid) return null;
      try {
        const result = await api.undo(sid, author, pid);
        notifyUndoRedo(result, successMsg);
        return result;
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        showToast(message);
        return null;
      }
    },
    [notifyUndoRedo, showToast]
  );

  const runRedo = useCallback(
    async (
      author: AuthorType = "student",
      successMsg?: string,
      overrideSessionId?: string,
      overridePageId?: string
    ): Promise<UndoRedoResponse | null> => {
      const sid = overrideSessionId ?? sessionIdRef.current;
      const pid = overridePageId ?? pageIdRef.current;
      if (!sid) return null;
      try {
        const result = await api.redo(sid, author, pid);
        notifyUndoRedo(result, successMsg);
        return result;
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        showToast(message);
        return null;
      }
    },
    [notifyUndoRedo, showToast]
  );

  return {
    notifyUndoRedo,
    runUndo,
    runRedo,
  };
}
