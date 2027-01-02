import type { AgentSnapshot, ChatMessage } from "./components/ChatSidebar";
import type {
  ActiveLectureResponse,
  AuthorType,
  BBox,
  BoardElement,
  BoardStateResponse,
  ExplanationBlock,
  FolderInfo,
  LectureInfo,
  LectureStep,
  PageInfo,
  QuestionRecord,
  ReplayHistory,
  SessionInfo,
  StudentPrompt,
  StudentPromptAction,
  UndoRedoResponse,
  Viewport,
} from "./types";

export interface ElementEdit {
  id: string;
  expectedRevision?: number;
  patch: Partial<BoardElement>;
}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const error = await res.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : `Yêu cầu thất bại (HTTP ${res.status})`);
  }
  return res.json();
}

export const api = {
  getState: (sessionId?: string, pageId?: string, options?: { includeLecture?: boolean; signal?: AbortSignal }) => {
    const p = new URLSearchParams();
    if (sessionId) p.set("session_id", sessionId);
    if (pageId) p.set("page_id", pageId);
    if (options?.includeLecture) p.set("include_lecture", "true");
    return req<BoardStateResponse>(`/api/state?${p.toString()}`, { signal: options?.signal });
  },
  listSessions: () => req<SessionInfo[]>("/api/sessions"),
  createSession: (title: string, subject: string, folderId?: string | null, learningRequest?: string) =>
    req<{ session: SessionInfo; pages: PageInfo[]; folderPath: string[] }>("/api/sessions", {
      method: "POST",
      body: JSON.stringify({ title, subject, folderId: folderId ?? null, learningRequest }),
    }),
  listFolders: () => req<{ folders: FolderInfo[] }>("/api/folders"),
  createFolder: (name: string, parentId?: string | null, color = "#2563eb") =>
    req<FolderInfo>("/api/folders", {
      method: "POST",
      body: JSON.stringify({ name, parentId: parentId ?? null, color }),
    }),
  patchFolder: (folderId: string, payload: Partial<{ name: string; parentId: string | null; color: string; sortOrder: number }>) =>
    req<FolderInfo>(`/api/folders/${encodeURIComponent(folderId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteFolder: (folderId: string) =>
    req<{ ok: boolean; deleted: string }>(`/api/folders/${encodeURIComponent(folderId)}`, {
      method: "DELETE",
    }),
  deleteSession: (sessionId: string) =>
    req<{ ok: boolean; deleted: string; fallbackSessionId: string | null }>(`/api/sessions/${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
    }),
  patchSession: (
    sessionId: string,
    payload: Partial<{
      title: string;
      subject: string;
      folderId: string | null;
      activePageId: string;
      viewport: Viewport;
      selectionIds: string[];
      selectionBox: BBox | null;
      theme: "light" | "dark";
    }>
  ) =>
    req<SessionInfo>(`/api/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  addPage: (sessionId: string, title?: string, background = "grid") =>
    req<PageInfo>(`/api/sessions/${sessionId}/pages`, {
      method: "POST",
      body: JSON.stringify({ title, background, activate: true }),
    }),
  patchPage: (pageId: string, payload: Partial<{ title: string; background: string }>) =>
    req<PageInfo>(`/api/pages/${pageId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deletePage: (sessionId: string, pageId: string) =>
    req<{ pageId: string; fallbackPageId: string }>(
      `/api/sessions/${encodeURIComponent(sessionId)}/pages/${encodeURIComponent(pageId)}`, { method: "DELETE" },
    ),
  reflowPage: (sessionId: string, pageId: string, payload: {
    width: number;
    currentStepId: string | null;
    measurements: Record<string, { revision: number; height: number }>;
  }) => req<{ changed: number; focus: BBox | null }>(
    `/api/sessions/${encodeURIComponent(sessionId)}/pages/${encodeURIComponent(pageId)}/reflow`,
    { method: "POST", body: JSON.stringify(payload) },
  ),
  createElement: (sessionId: string, el: Partial<BoardElement>) =>
    req<BoardElement>(`/api/elements?session_id=${encodeURIComponent(sessionId)}`, {
      method: "POST",
      body: JSON.stringify(el),
    }),
  patchElement: (id: string, patch: Record<string, any>, author: AuthorType = "student") =>
    req<BoardElement>(`/api/elements/${id}?author=${author}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  editElements: (sessionId: string, pageId: string, edits: ElementEdit[], label: string) =>
    req<{ results: Array<{ element?: BoardElement }> }>("/api/batch", {
      method: "POST",
      body: JSON.stringify({
        sessionId, pageId, author: "student", label,
        actions: edits.map((edit) => ({ ...edit, op: "update", author: "student" })),
      }),
    }),
  deleteElement: (id: string, author: AuthorType = "student") =>
    req<{ ok?: boolean; deleted?: boolean }>(`/api/elements/${id}?author=${author}`, {
      method: "DELETE",
    }),
  locateElements: (sessionId: string, ids: string[]) => {
    const params = new URLSearchParams({ session_id: sessionId });
    ids.slice(0, 100).forEach((id) => params.append("ids", id));
    return req<{ locations: Record<string, string> }>(`/api/elements/locations?${params}`);
  },
  undo: (sessionId: string, author?: AuthorType, pageId?: string) => {
    const p = new URLSearchParams({ session_id: sessionId });
    if (author) p.set("author", author);
    if (pageId) p.set("page_id", pageId);
    return req<UndoRedoResponse>(`/api/undo?${p.toString()}`, { method: "POST" });
  },
  redo: (sessionId: string, author?: AuthorType, pageId?: string) => {
    const p = new URLSearchParams({ session_id: sessionId });
    if (author) p.set("author", author);
    if (pageId) p.set("page_id", pageId);
    return req<UndoRedoResponse>(`/api/redo?${p.toString()}`, { method: "POST" });
  },
  createQuestion: (
    sessionId: string,
    q: {
      prompt: string;
      actionType: string;
      pageId: string;
      elementIds: string[];
      bbox?: BBox | null;
      contextText?: string;
      mathSources?: string[];
    }
  ) =>
    req<QuestionRecord>(`/api/questions?session_id=${encodeURIComponent(sessionId)}`, {
      method: "POST",
      body: JSON.stringify(q),
    }),
  getReplay: (sessionId: string, pageId: string, signal: AbortSignal) =>
    req<ReplayHistory>(`/api/sessions/${encodeURIComponent(sessionId)}/pages/${encodeURIComponent(pageId)}/replay`, { signal }),
  importDocument: async (
    sessionId: string,
    file: File,
    options?: { pageRange?: string; maxPages?: number; activate?: boolean }
  ) => {
    const form = new FormData();
    form.append("file", file);
    const params = new URLSearchParams({ session_id: sessionId });
    if (options?.pageRange?.trim()) params.set("page_range", options.pageRange.trim());
    if (typeof options?.maxPages === "number") params.set("max_pages", String(options.maxPages));
    if (options?.activate === false) params.set("activate", "false");
    const res = await fetch(`/api/documents/import?${params.toString()}`, {
      method: "POST",
      body: form,
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json() as Promise<{
      documentId?: string;
      pages?: PageInfo[];
      element?: BoardElement;
      pageCount?: number;
      importedPages?: number;
      truncated?: boolean;
    }>;
  },
  exportPdf: (sessionId: string, pageId: string, mode: "current" | "all" | "teacher_only") =>
    req<{ ok: boolean; url: string; filename: string }>("/api/export/pdf", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId, mode }),
    }),
  exportJson: (sessionId: string) =>
    req<any>(`/api/export/json?session_id=${encodeURIComponent(sessionId)}`),
  captureBoardPng: (sessionId: string, pageId: string, viewport: Viewport, size: { width: number; height: number }) =>
    req<{ url: string }>("/api/screenshot", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId, viewport, size, boardOnly: true }),
    }),
  uploadScreenshot: (sessionId: string, pageId: string, dataUrl: string) =>
    req<{ ok: boolean; path: string; url: string }>("/api/screenshot", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId, dataUrl }),
    }),
  getActiveLecture: (sessionId?: string, pageId?: string) => {
    const p = new URLSearchParams();
    if (sessionId) p.set("session_id", sessionId);
    if (pageId) p.set("page_id", pageId);
    return req<ActiveLectureResponse>(`/api/lectures/active?${p.toString()}`);
  },
  patchLectureState: (
    lectureId: string,
    payload: Partial<{ currentStepId: string; readingMode: "step" | "all"; scrollY: number }>
  ) =>
    req<LectureInfo>(`/api/lectures/${lectureId}/state`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  patchLectureStep: (
    lectureId: string,
    stepId: string,
    patch: Partial<{
      status: "unread" | "understood" | "confusing";
      bookmarked: boolean;
      personalNotes: string;
      userHighlights: Array<{ text: string; note?: string }>;
    }>
  ) =>
    req<LectureStep>(`/api/lectures/${lectureId}/steps/${stepId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  addLectureExplanation: (lectureId: string, stepId: string, block: Pick<ExplanationBlock, "id" | "title" | "content">) =>
    req<LectureStep>(`/api/lectures/${lectureId}/steps/${stepId}/explanations`, {
      method: "POST",
      body: JSON.stringify(block),
    }),
  sendLectureSelection: (
    lectureId: string,
    payload: { stepId?: string | null; text: string; actionType: string; prompt?: string; enqueue?: boolean }
  ) =>
    req<{ ok: boolean; selection: any; question?: QuestionRecord }>(`/api/lectures/${lectureId}/selection`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  exportLecture: (lectureId: string, format: "pdf" | "html" | "markdown") =>
    req<{ ok: boolean; url: string; filename: string; format: string }>(`/api/lectures/${lectureId}/export`, {
      method: "POST",
      body: JSON.stringify({ format }),
    }),
  getClassroomMessages: (sessionId: string) =>
    req<{ sessionId: string; messages: ChatMessage[]; agent: AgentSnapshot }>(
      `/api/classroom/messages?session_id=${encodeURIComponent(sessionId)}`
    ),
  sendClassroomChat: (payload: {
    sessionId: string;
    pageId?: string;
    prompt: string;
    requestId?: string;
    context?: Record<string, any>;
    attachments?: Array<Record<string, any>>;
  }) =>
    req<{ ok: boolean; requestId: string; userMessage?: ChatMessage; agent: AgentSnapshot }>("/api/classroom/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancelClassroomTask: (sessionId: string, requestId?: string) =>
    req<{ ok: boolean; agent?: AgentSnapshot; message?: string }>("/api/classroom/cancel", {
      method: "POST",
      body: JSON.stringify({ sessionId, requestId }),
    }),
  clearClassroomMessages: (sessionId: string, resetAgent = true) =>
    req<{ ok: boolean; sessionId: string; deleted: number }>(
      `/api/classroom/messages?session_id=${encodeURIComponent(sessionId)}&reset_agent=${resetAgent ? "true" : "false"}`,
      { method: "DELETE" }
    ),
  getPendingPrompts: (sessionId: string) =>
    req<{
      ok: boolean;
      sessionId: string;
      activePrompt: StudentPrompt | null;
      prompts: StudentPrompt[];
    }>(`/api/classroom/prompts?session_id=${encodeURIComponent(sessionId)}`),
  respondToPrompt: (
    promptId: string,
    payload: {
      sessionId: string;
      action: StudentPromptAction;
      response?: string;
      pageId?: string;
      clientId?: string;
      selectedIds?: string[];
      selectionBox?: BBox | null;
    }
  ) =>
    req<{
      ok: boolean;
      prompt?: StudentPrompt | null;
      message?: string;
    }>(`/api/classroom/prompts/${encodeURIComponent(promptId)}/respond`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getMemory: () =>
    req<{
      ok: boolean;
      items: Array<{ id: string; filename: string; title: string; content: string; empty: boolean }>;
    }>("/api/memory"),
  saveMemory: (filename: string, content: string) =>
    req<{
      ok: boolean;
      item: { id: string; filename: string; title: string; content: string; empty: boolean };
    }>(`/api/memory/${encodeURIComponent(filename)}`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    }),
  getRegistry: () =>
    req<{
      version: string;
      components: Array<{
        id: string;
        widgetKey?: string;
        renderer?: "native" | "iframe";
        catalog?: "foundation" | "legacy";
        category: string;
        subject?: string;
        title: string;
        url: string;
        goal?: string;
        defaultParams?: Record<string, any>;
        parameters?: string[];
        supportsPostMessage?: boolean;
      }>;
      lessons?: Array<{ id: string; title: string; url: string; goal?: string }>;
    }>("/engine/core/registry.json"),
  getElements: (sessionId?: string, pageId?: string) => {
    const p = new URLSearchParams();
    if (sessionId) p.set("session_id", sessionId);
    if (pageId) p.set("page_id", pageId);
    return req<{ elements: BoardElement[] }>(`/api/elements?${p.toString()}`);
  },
  getLearningDashboard: () =>
    req<{
      ok: boolean;
      profile: {
        onboarded: boolean;
        goals: string[];
        preferredStyle: string;
        subjects: string[];
        onboardedAt: string | null;
      };
      mastery: Array<{
        id: string;
        subject: string;
        topic: string;
        level: number;
        evidence: string;
        lastSessionId: string | null;
        updatedAt: string;
      }>;
      dueReviews: Array<{
        id: string;
        subject: string;
        topic: string;
        dueDate: string;
        intervalDays: number;
        lastResult: string;
        mistakeNotes: string;
      }>;
      allReviews: Array<{
        id: string;
        subject: string;
        topic: string;
        dueDate: string;
        intervalDays: number;
        lastResult: string;
        mistakeNotes: string;
      }>;
      recentSessions: SessionInfo[];
      stats: {
        totalTopics: number;
        masteredTopics: number;
        dueReviewCount: number;
        totalExercises: number;
        correctExercises: number;
      };
    }>("/api/learning/dashboard"),
  saveLearningProfile: (payload: { goals?: string[]; preferredStyle?: string; subjects?: string[]; markOnboarded?: boolean }) =>
    req<{ ok: boolean; profile: any }>("/api/learning/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  listExercises: (sessionId: string) =>
    req<{
      ok: boolean;
      exercises: Array<{
        id: string;
        sessionId: string;
        subject: string;
        topic: string;
        bloomLevel: string;
        promptMd: string;
        hints: string[];
        expectedSolution: string;
        studentAnswer: string;
        studentMethod?: string;
        verdict: string;
        feedback: string;
        verifiedByPython: boolean;
        createdAt: string;
      }>;
    }>(`/api/learning/exercises?session_id=${encodeURIComponent(sessionId)}`),
  submitExercise: (
    exerciseId: string,
    answer: string,
    method?: string,
    options?: {
      clientSubmissionId?: string;
      hintCount?: number;
      highestHintLevel?: number;
      solutionRevealed?: boolean;
      relevantAiAssistance?: boolean;
    },
  ) =>
    req<{ ok: boolean; exercise: any; attempt?: any; deduplicated?: boolean }>(
      `/api/learning/exercises/${encodeURIComponent(exerciseId)}/submit`,
      {
        method: "POST",
        body: JSON.stringify({ answer, method, ...options }),
      },
    ),
  recordExerciseAssistance: (
    exerciseId: string,
    payload: {
      eventType: "predefined_hint" | "ai_hint" | "partial_solution" | "full_solution" | "board_correction";
      hintLevel?: number;
      detail?: string;
    },
  ) =>
    req<{ ok: boolean; event: any }>(`/api/learning/exercises/${encodeURIComponent(exerciseId)}/assistance`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listExerciseAttempts: (exerciseId: string) =>
    req<{ ok: boolean; exerciseId: string; attempts: any[]; assistanceEvents: any[] }>(
      `/api/learning/exercises/${encodeURIComponent(exerciseId)}/attempts`,
    ),
  listSkillMastery: (subject?: string, topic?: string) => {
    const p = new URLSearchParams();
    if (subject) p.set("subject", subject);
    if (topic) p.set("topic", topic);
    return req<{ ok: boolean; items: any[] }>(`/api/learning/skills?${p.toString()}`);
  },
  completeReview: (reviewId: string, quality: "again" | "hard" | "good") =>
    req<{ ok: boolean; item: any }>(`/api/learning/reviews/${encodeURIComponent(reviewId)}/complete`, {
      method: "POST",
      body: JSON.stringify({ quality }),
    }),
  wrapupSession: (sessionId: string, payload?: { topic?: string; subject?: string; mistakeNotes?: string }) =>
    req<{ ok: boolean; summary: any }>(`/api/learning/sessions/${encodeURIComponent(sessionId)}/wrapup`, {
      method: "POST",
      body: JSON.stringify(payload || {}),
    }),
  searchDocuments: (sessionId: string, q: string) =>
    req<{
      ok: boolean;
      results: Array<{
        documentId: string;
        filename: string;
        pageCount: number;
        matches: Array<{ pageNumber: number; pageId: string | null; snippet: string }>;
      }>;
    }>(`/api/documents/search?session_id=${encodeURIComponent(sessionId)}&q=${encodeURIComponent(q)}`),
  getTeachingState: (sessionId: string, pageId: string) =>
    req<{ ok: boolean; sessionId: string; pageId: string; timeline: any | null }>(
      `/api/teaching/state?session_id=${encodeURIComponent(sessionId)}&page_id=${encodeURIComponent(pageId)}`,
    ),
  teachingPlay: (sessionId: string, pageId: string) =>
    req<{ ok: boolean; timeline: any | null }>("/api/teaching/play", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId }),
    }),
  teachingPause: (sessionId: string, pageId: string, reason = "manual_pause") =>
    req<{ ok: boolean; timeline: any | null }>("/api/teaching/pause", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId, reason }),
    }),
  teachingResume: (sessionId: string, pageId: string) =>
    req<{ ok: boolean; timeline: any | null }>("/api/teaching/resume", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId }),
    }),
  teachingNext: (
    sessionId: string,
    pageId: string,
    options?: { autoAdvance?: boolean; expectedGenerationId?: string; expectedSegmentIndex?: number },
  ) =>
    req<{ ok: boolean; timeline: any | null }>("/api/teaching/next", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId, ...options }),
    }),
  teachingPrev: (sessionId: string, pageId: string) =>
    req<{ ok: boolean; timeline: any | null }>("/api/teaching/prev", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId }),
    }),
  teachingSeek: (sessionId: string, pageId: string, segmentIndex: number) =>
    req<{ ok: boolean; timeline: any | null }>("/api/teaching/seek", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId, segmentIndex }),
    }),
  teachingSetSpeed: (sessionId: string, pageId: string, speed: number) =>
    req<{ ok: boolean; timeline: any | null }>("/api/teaching/speed", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId, speed }),
    }),
  teachingStop: (sessionId: string, pageId: string) =>
    req<{ ok: boolean; timeline: any | null }>("/api/teaching/stop", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId }),
    }),
};
