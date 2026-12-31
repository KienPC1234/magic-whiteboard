import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import type { BoardElement, ReplayHistory } from "../types";

export function useBoardReplay(sessionId: string | undefined, pageId: string, elements: BoardElement[]) {
  const [history, setHistory] = useState<ReplayHistory | null>(null);
  const [playing, setPlaying] = useState(false);
  const [index, setIndex] = useState(0);
  const [speed, setSpeed] = useState(1);
  const pending = useRef<AbortController | null>(null);

  const close = useCallback(() => {
    pending.current?.abort();
    pending.current = null;
    setHistory(null);
    setPlaying(false);
  }, []);

  useEffect(() => {
    close();
    return () => pending.current?.abort();
  }, [sessionId, pageId, close]);

  const toggle = async () => {
    if (history || pending.current) {
      close();
      return;
    }
    if (!sessionId || !pageId) return;
    const request = new AbortController();
    pending.current = request;
    try {
      const next = await api.getReplay(sessionId, pageId, request.signal);
      if (!request.signal.aborted) {
        setIndex(Math.max(next.frames.length - 1, 0));
        setHistory(next);
      }
    } catch (error) {
      if (!request.signal.aborted) throw error;
    } finally {
      if (pending.current === request) pending.current = null;
    }
  };

  const total = history?.frames.length ?? 0;
  useEffect(() => {
    if (!playing) return;
    if (index >= total - 1) {
      setPlaying(false);
      return;
    }
    const timer = window.setTimeout(() => setIndex(index + 1), Math.max(160, 700 / speed));
    return () => window.clearTimeout(timer);
  }, [index, playing, speed, total]);

  const replayElements = useMemo(() => {
    if (!history) return elements;
    if (index >= history.frames.length - 1) return history.elements;
    const board = new Map<string, BoardElement>();
    for (let i = 0; i <= index; i++) {
      for (const [id, value] of Object.entries(history.frames[i].changes)) {
        if (value) board.set(id, value);
        else board.delete(id);
      }
    }
    return Array.from(board.values()).sort((a, b) => a.zIndex - b.zIndex);
  }, [elements, history, index]);

  const frame = history?.frames[index];
  let label = frame ? `[${frame.author}] ${frame.eventType}${frame.count > 1 ? ` (${frame.count})` : ""}` : "";
  if (history?.status === "incomplete") label = "Lịch sử cũ thiếu dữ liệu. Đang hiển thị trạng thái đã lưu.";
  if (history?.status === "limit") label = "Lịch sử vượt quá 5.000 sự kiện. Đang hiển thị trạng thái đã lưu.";

  return { close, toggle, open: history !== null, elements: replayElements, total, index, setIndex, label,
    speed, setSpeed, playing, setPlaying };
}
