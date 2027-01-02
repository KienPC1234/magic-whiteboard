export interface TimelineAction {
  type: string;
  target?: string;
  targets?: string[];
  payload?: Record<string, any>;
  revision?: number;
  durationMs?: number;
}

export interface TeachingSegment {
  id: string;
  title: string;
  objective: string;
  narration: string;
  actions: TimelineAction[];
  elementIds: string[];
  lectureStepId?: string | null;
  questionKind?: "rhetorical" | "optional_reflection" | "required_interaction" | null;
  questionText?: string;
  estimatedDurationMs: number;
  status: "pending" | "presenting" | "presented" | "skipped";
}

export interface TeachingTimeline {
  id: string;
  sessionId: string;
  pageId: string;
  lectureId?: string | null;
  lessonTitle: string;
  objective: string;
  mode: string;
  status: "ready" | "playing" | "paused" | "interrupted" | "completed" | "stopped";
  currentSegmentIndex: number;
  currentSegmentId?: string | null;
  totalSegments: number;
  playbackSpeed: number;
  generationId: string;
  segments: TeachingSegment[];
  revealedElementIds: string[];
  futureElementIds: string[];
  checkpoint: Record<string, any>;
  createdAt: string;
  updatedAt: string;
}
