import type {
  ActiveLectureResponse,
  AuthorType,
  BBox,
  BoardElement,
  BoardEvent,
  BoardStateResponse,
  LectureInfo,
  LectureStep,
  PageInfo,
  QuestionRecord,
  SessionInfo,
  Viewport,
} from "./types";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${txt}`);
  }
  return res.json();
}

export const api = {
  getState: (sessionId?: string, pageId?: string) => {
    const p = new URLSearchParams();
    if (sessionId) p.set("session_id", sessionId);
    if (pageId) p.set("page_id", pageId);
    return req<BoardStateResponse>(`/api/state?${p.toString()}`);
  },
  listSessions: () => req<SessionInfo[]>("/api/sessions"),
  createSession: (title: string, subject: string) =>
    req<{ session: SessionInfo; pages: PageInfo[] }>("/api/sessions", {
      method: "POST",
      body: JSON.stringify({ title, subject }),
    }),
  patchSession: (
    sessionId: string,
    payload: Partial<{
      title: string;
      subject: string;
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
  deleteElement: (id: string, author: AuthorType = "student") =>
    req<{ ok?: boolean; deleted?: boolean }>(`/api/elements/${id}?author=${author}`, {
      method: "DELETE",
    }),
  undo: (sessionId: string, author?: AuthorType, pageId?: string) => {
    const p = new URLSearchParams({ session_id: sessionId });
    if (author) p.set("author", author);
    if (pageId) p.set("page_id", pageId);
    return req<{ ok: boolean; message?: string }>(`/api/undo?${p.toString()}`, { method: "POST" });
  },
  redo: (sessionId: string, author?: AuthorType, pageId?: string) => {
    const p = new URLSearchParams({ session_id: sessionId });
    if (author) p.set("author", author);
    if (pageId) p.set("page_id", pageId);
    return req<{ ok: boolean; message?: string }>(`/api/redo?${p.toString()}`, { method: "POST" });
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
  getChanges: (sessionId: string, limit = 300) =>
    req<{ sessionId: string; events: BoardEvent[] }>(
      `/api/changes?session_id=${encodeURIComponent(sessionId)}&limit=${limit}`
    ),
  importDocument: async (sessionId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`/api/documents/import?session_id=${encodeURIComponent(sessionId)}`, {
      method: "POST",
      body: form,
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  exportPdf: (sessionId: string, pageId: string, mode: "current" | "all" | "teacher_only") =>
    req<{ ok: boolean; url: string; filename: string }>("/api/export/pdf", {
      method: "POST",
      body: JSON.stringify({ sessionId, pageId, mode }),
    }),
  exportJson: (sessionId: string) =>
    req<any>(`/api/export/json?session_id=${encodeURIComponent(sessionId)}`),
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
    req<{ sessionId: string; messages: any[]; agent: any }>(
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
    req<{ ok: boolean; requestId: string; userMessage?: any; agent: any }>("/api/classroom/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancelClassroomTask: (sessionId: string) =>
    req<{ ok: boolean; agent?: any }>("/api/classroom/cancel", {
      method: "POST",
      body: JSON.stringify({ sessionId }),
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
      components: Array<{ id: string; category: string; title: string; url: string; parameters?: string[]; supportsPostMessage?: boolean }>;
      lessons?: Array<{ id: string; title: string; url: string }>;
    }>("/engine/core/registry.json"),
};
