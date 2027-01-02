import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api";
import type { TeachingSegment, TeachingTimeline } from "./types";

interface UseTeachingTimelineOptions {
  sessionId: string | null;
  pageId: string;
  onFocusElements?: (elementIds: string[]) => void;
}

function stopBrowserSpeech(): void {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore browser speech synthesis errors in restricted environments
    }
  }
}

function speakVietnameseText(text: string, rate: number): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !text.trim()) return;
  try {
    window.speechSynthesis.cancel();
    const cleaned = text.replace(/\$[^$]+\$/g, " công thức ").replace(/[#*_`]/g, " ").trim();
    if (!cleaned) return;
    const utterance = new SpeechSynthesisUtterance(cleaned);
    utterance.lang = "vi-VN";
    utterance.rate = Math.max(0.6, Math.min(1.8, rate));
    window.speechSynthesis.speak(utterance);
  } catch {
    // Text-only fallback remains active
  }
}

export function useTeachingTimeline({ sessionId, pageId, onFocusElements }: UseTeachingTimelineOptions) {
  const [timeline, setTimeline] = useState<TeachingTimeline | null>(null);
  const [speechEnabled, setSpeechEnabled] = useState(false);
  const timerRef = useRef<number | null>(null);
  const sessionIdRef = useRef<string | null>(sessionId);
  const pageIdRef = useRef<string>(pageId);
  const onFocusRef = useRef(onFocusElements);
  sessionIdRef.current = sessionId;
  pageIdRef.current = pageId;
  onFocusRef.current = onFocusElements;

  const clearClock = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  // Reset timers and speech when navigating away from a page;
  // timeline itself is hydrated directly from GET /api/state to avoid extra requests or flashes.
  useEffect(() => {
    clearClock();
    stopBrowserSpeech();
    if (!sessionId || !pageId) {
      setTimeline(null);
    }
  }, [sessionId, pageId, clearClock]);

  // Referentially stable so WebSocket handlers never hold a stale closure.
  const applyServerTimeline = useCallback((incoming: TeachingTimeline | null) => {
    if (!incoming) {
      setTimeline(null);
      return;
    }
    const curSession = sessionIdRef.current;
    const curPage = pageIdRef.current;
    if (curSession && incoming.sessionId !== curSession) return;
    if (curPage && incoming.pageId !== curPage) return;
    setTimeline(incoming);
  }, []);

  const activeSegment: TeachingSegment | null = useMemo(() => {
    if (!timeline || !timeline.segments.length) return null;
    const idx = Math.max(0, Math.min(timeline.currentSegmentIndex, timeline.segments.length - 1));
    return timeline.segments[idx] ?? null;
  }, [timeline]);

  // Camera focus effect: depends ONLY on timeline identity/status/segment, NEVER on speech or speed.
  useEffect(() => {
    if (!timeline || !activeSegment || timeline.status !== "playing") return;
    if (activeSegment.elementIds.length > 0) {
      onFocusRef.current?.(activeSegment.elementIds);
    }
  }, [timeline?.id, timeline?.status, timeline?.currentSegmentIndex, activeSegment]);

  // Optional speech synthesis effect: isolated from camera focus.
  useEffect(() => {
    if (!timeline || !activeSegment || timeline.status !== "playing" || !speechEnabled) {
      stopBrowserSpeech();
      return;
    }
    if (activeSegment.narration) {
      speakVietnameseText(activeSegment.narration, timeline.playbackSpeed);
    }
  }, [
    timeline?.id,
    timeline?.status,
    timeline?.currentSegmentIndex,
    timeline?.playbackSpeed,
    activeSegment,
    speechEnabled,
  ]);

  // Fenced client-side adaptive presentation clock (non-blocking, zero extra LLM calls)
  useEffect(() => {
    clearClock();
    if (!sessionId || !pageId || !timeline || timeline.status !== "playing" || !activeSegment) {
      return;
    }
    const reqSession = sessionId;
    const reqPage = pageId;
    const expectedGenerationId = timeline.generationId;
    const expectedSegmentIndex = timeline.currentSegmentIndex;
    const speed = Math.max(0.5, Math.min(2.0, timeline.playbackSpeed || 1.0));
    const delayMs = Math.max(1800, Math.round((activeSegment.estimatedDurationMs || 4500) / speed));
    timerRef.current = window.setTimeout(() => {
      api
        .teachingNext(reqSession, reqPage, {
          autoAdvance: true,
          expectedGenerationId,
          expectedSegmentIndex,
        })
        .then((res) => {
          if (sessionIdRef.current !== reqSession || pageIdRef.current !== reqPage) return;
          if (res.timeline) setTimeline(res.timeline);
        })
        .catch(() => {});
    }, delayMs);
    return clearClock;
  }, [
    sessionId,
    pageId,
    timeline?.id,
    timeline?.status,
    timeline?.currentSegmentIndex,
    timeline?.playbackSpeed,
    timeline?.generationId,
    activeSegment,
    clearClock,
  ]);

  useEffect(() => {
    return () => {
      clearClock();
      stopBrowserSpeech();
    };
  }, [clearClock]);

  const applyIfCurrent = useCallback((reqSession: string, reqPage: string, nextTl: TeachingTimeline | null) => {
    if (sessionIdRef.current !== reqSession || pageIdRef.current !== reqPage) return;
    setTimeline(nextTl);
  }, []);

  const play = useCallback(async () => {
    const sid = sessionIdRef.current;
    const pid = pageIdRef.current;
    if (!sid || !pid) return;
    const res = await api.teachingPlay(sid, pid);
    applyIfCurrent(sid, pid, res.timeline ?? null);
  }, [applyIfCurrent]);

  const pause = useCallback(
    async (reason = "manual_pause") => {
      clearClock();
      stopBrowserSpeech();
      const sid = sessionIdRef.current;
      const pid = pageIdRef.current;
      if (!sid || !pid) return;
      const res = await api.teachingPause(sid, pid, reason);
      applyIfCurrent(sid, pid, res.timeline ?? null);
    },
    [clearClock, applyIfCurrent],
  );

  const resume = useCallback(async () => {
    const sid = sessionIdRef.current;
    const pid = pageIdRef.current;
    if (!sid || !pid) return;
    const res = await api.teachingResume(sid, pid);
    applyIfCurrent(sid, pid, res.timeline ?? null);
  }, [applyIfCurrent]);

  const next = useCallback(async () => {
    clearClock();
    const sid = sessionIdRef.current;
    const pid = pageIdRef.current;
    if (!sid || !pid) return;
    const res = await api.teachingNext(sid, pid);
    applyIfCurrent(sid, pid, res.timeline ?? null);
  }, [clearClock, applyIfCurrent]);

  const prev = useCallback(async () => {
    clearClock();
    const sid = sessionIdRef.current;
    const pid = pageIdRef.current;
    if (!sid || !pid) return;
    const res = await api.teachingPrev(sid, pid);
    applyIfCurrent(sid, pid, res.timeline ?? null);
  }, [clearClock, applyIfCurrent]);

  const seek = useCallback(
    async (segmentIndex: number) => {
      clearClock();
      const sid = sessionIdRef.current;
      const pid = pageIdRef.current;
      if (!sid || !pid) return;
      const res = await api.teachingSeek(sid, pid, segmentIndex);
      applyIfCurrent(sid, pid, res.timeline ?? null);
    },
    [clearClock, applyIfCurrent],
  );

  const setSpeed = useCallback(
    async (speed: number) => {
      const sid = sessionIdRef.current;
      const pid = pageIdRef.current;
      if (!sid || !pid) return;
      const res = await api.teachingSetSpeed(sid, pid, speed);
      applyIfCurrent(sid, pid, res.timeline ?? null);
    },
    [applyIfCurrent],
  );

  const stop = useCallback(async () => {
    clearClock();
    stopBrowserSpeech();
    const sid = sessionIdRef.current;
    const pid = pageIdRef.current;
    if (!sid || !pid) return;
    const res = await api.teachingStop(sid, pid);
    applyIfCurrent(sid, pid, res.timeline ?? null);
  }, [clearClock, applyIfCurrent]);

  const toggleSpeech = useCallback(() => {
    setSpeechEnabled((prevVal) => {
      if (prevVal) stopBrowserSpeech();
      return !prevVal;
    });
  }, []);

  const hiddenFutureIds = useMemo(() => {
    if (!timeline || timeline.status === "stopped" || timeline.status === "completed") {
      return new Set<string>();
    }
    return new Set(timeline.futureElementIds || []);
  }, [timeline]);

  return {
    timeline,
    activeSegment,
    speechEnabled,
    hiddenFutureIds,
    applyServerTimeline,
    play,
    pause,
    resume,
    next,
    prev,
    seek,
    setSpeed,
    stop,
    toggleSpeech,
  };
}
