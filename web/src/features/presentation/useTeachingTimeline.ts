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
  const onFocusRef = useRef(onFocusElements);
  onFocusRef.current = onFocusElements;

  const clearClock = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  // Load persisted timeline when session/page changes
  useEffect(() => {
    clearClock();
    stopBrowserSpeech();
    if (!sessionId || !pageId) {
      setTimeline(null);
      return;
    }
    let active = true;
    api
      .getTeachingState(sessionId, pageId)
      .then((res) => {
        if (active) setTimeline(res.timeline ?? null);
      })
      .catch(() => {
        if (active) setTimeline(null);
      });
    return () => {
      active = false;
    };
  }, [sessionId, pageId, clearClock]);

  const applyServerTimeline = useCallback(
    (incoming: TeachingTimeline | null) => {
      if (!incoming) {
        setTimeline(null);
        return;
      }
      if (incoming.sessionId !== sessionId || incoming.pageId !== pageId) return;
      setTimeline(incoming);
    },
    [sessionId, pageId],
  );

  const activeSegment: TeachingSegment | null = useMemo(() => {
    if (!timeline || !timeline.segments.length) return null;
    const idx = Math.max(0, Math.min(timeline.currentSegmentIndex, timeline.segments.length - 1));
    return timeline.segments[idx] ?? null;
  }, [timeline]);

  // Focus camera & optional speech when active segment changes while presenting
  useEffect(() => {
    if (!timeline || !activeSegment || timeline.status === "stopped") {
      stopBrowserSpeech();
      return;
    }
    if (timeline.status === "playing") {
      if (activeSegment.elementIds.length > 0) {
        onFocusRef.current?.(activeSegment.elementIds);
      }
      if (speechEnabled && activeSegment.narration) {
        speakVietnameseText(activeSegment.narration, timeline.playbackSpeed);
      }
    } else {
      stopBrowserSpeech();
    }
  }, [
    timeline?.id,
    timeline?.status,
    timeline?.currentSegmentIndex,
    timeline?.generationId,
    activeSegment,
    speechEnabled,
    timeline?.playbackSpeed,
  ]);

  // Client-side adaptive presentation clock (non-blocking, zero extra LLM calls)
  useEffect(() => {
    clearClock();
    if (!sessionId || !pageId || !timeline || timeline.status !== "playing" || !activeSegment) {
      return;
    }
    const speed = Math.max(0.5, Math.min(2.0, timeline.playbackSpeed || 1.0));
    const delayMs = Math.max(1800, Math.round((activeSegment.estimatedDurationMs || 4500) / speed));
    timerRef.current = window.setTimeout(() => {
      api
        .teachingNext(sessionId, pageId)
        .then((res) => {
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

  const play = useCallback(async () => {
    if (!sessionId || !pageId) return;
    const res = await api.teachingPlay(sessionId, pageId);
    setTimeline(res.timeline ?? null);
  }, [sessionId, pageId]);

  const pause = useCallback(
    async (reason = "manual_pause") => {
      clearClock();
      stopBrowserSpeech();
      if (!sessionId || !pageId) return;
      const res = await api.teachingPause(sessionId, pageId, reason);
      setTimeline(res.timeline ?? null);
    },
    [sessionId, pageId, clearClock],
  );

  const resume = useCallback(async () => {
    if (!sessionId || !pageId) return;
    const res = await api.teachingResume(sessionId, pageId);
    setTimeline(res.timeline ?? null);
  }, [sessionId, pageId]);

  const next = useCallback(async () => {
    clearClock();
    if (!sessionId || !pageId) return;
    const res = await api.teachingNext(sessionId, pageId);
    setTimeline(res.timeline ?? null);
  }, [sessionId, pageId, clearClock]);

  const prev = useCallback(async () => {
    clearClock();
    if (!sessionId || !pageId) return;
    const res = await api.teachingPrev(sessionId, pageId);
    setTimeline(res.timeline ?? null);
  }, [sessionId, pageId, clearClock]);

  const setSpeed = useCallback(
    async (speed: number) => {
      if (!sessionId || !pageId) return;
      const res = await api.teachingSetSpeed(sessionId, pageId, speed);
      setTimeline(res.timeline ?? null);
    },
    [sessionId, pageId],
  );

  const stop = useCallback(async () => {
    clearClock();
    stopBrowserSpeech();
    if (!sessionId || !pageId) return;
    const res = await api.teachingStop(sessionId, pageId);
    setTimeline(res.timeline ?? null);
  }, [sessionId, pageId, clearClock]);

  const toggleSpeech = useCallback(() => {
    setSpeechEnabled((prevVal) => {
      if (prevVal) stopBrowserSpeech();
      return !prevVal;
    });
  }, []);

  // Hidden future elements during active progressive presentation (without mutating persisted board data)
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
    setSpeed,
    stop,
    toggleSpeech,
  };
}
