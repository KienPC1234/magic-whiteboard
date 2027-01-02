export type AuthorType = "student" | "agent" | "system";
export type ElementType =
  | "stroke"
  | "highlight"
  | "text"
  | "formula"
  | "shape"
  | "arrow"
  | "sticky"
  | "image"
  | "simulation"
  | "graph"
  | "pdf_page"
  | "question_marker"
  | "step_group";

export type BackgroundType = "grid" | "dotted" | "ruled" | "blank";

export type ToolType =
  | "select"
  | "lasso"
  | "pan"
  | "pen"
  | "marker"
  | "highlighter"
  | "eraser"
  | "laser"
  | "question_pen"
  | "rect"
  | "circle"
  | "line"
  | "arrow"
  | "text"
  | "formula"
  | "sticky";

export interface Viewport {
  x: number;
  y: number;
  zoom: number;
}

export interface BBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ElementStyle {
  strokeColor: string;
  fillColor: string;
  strokeWidth: number;
  opacity: number;
  fontSize: number;
  tool?: string;
  dashed?: boolean;
  rounded?: boolean;
}

export interface BoardElement {
  id: string;
  pageId: string;
  sessionId: string;
  type: ElementType;
  author: AuthorType;
  x: number;
  y: number;
  width: number;
  height: number;
  rotation: number;
  zIndex: number;
  content: string;
  mathSource?: string | null;
  shapeType?: string | null;
  points?: number[][] | null;
  style: ElementStyle;
  meta: Record<string, any>;
  parentId?: string | null;
  relatedElementIds: string[];
  locked: boolean;
  hidden: boolean;
  revision: number;
  transactionId?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ReplayHistory {
  status: "complete" | "incomplete" | "limit";
  elements: BoardElement[];
  frames: Array<{
    id: number;
    author: AuthorType;
    eventType: string;
    count: number;
    changes: Record<string, BoardElement | null>;
  }>;
}

export interface PageInfo {
  id: string;
  sessionId: string;
  title: string;
  indexOrder: number;
  background: BackgroundType;
  documentId?: string | null;
  documentPage?: number | null;
  createdAt: string;
}

export interface FolderInfo {
  id: string;
  name: string;
  parentId?: string | null;
  color: string;
  sortOrder: number;
  createdAt: string;
  updatedAt: string;
}

export interface SessionInfo {
  id: string;
  title: string;
  subject: string;
  folderId?: string | null;
  activePageId?: string | null;
  viewport: Viewport;
  selectionIds: string[];
  selectionBox?: BBox | null;
  theme: "light" | "dark";
  createdAt: string;
  updatedAt: string;
}

export interface QuestionRecord {
  id: string;
  sessionId: string;
  pageId: string;
  prompt: string;
  actionType: string;
  status: "pending" | "processing" | "answered" | "dismissed";
  elementIds: string[];
  bbox?: BBox | null;
  screenshotPath?: string | null;
  contextText: string;
  mathSources: string[];
  agentResponse?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface BoardEvent {
  id?: number;
  sessionId: string;
  pageId: string;
  author: AuthorType;
  eventType: string;
  transactionId?: string | null;
  elementId?: string | null;
  payload: Record<string, any>;
  createdAt: string;
}

export interface TeacherPointer {
  pageId: string;
  x: number;
  y: number;
  label: string;
  visible: boolean;
  color: string;
}

export interface BoardStateResponse {
  session: SessionInfo;
  pages: PageInfo[];
  activePageId: string;
  elements: BoardElement[];
  questions: QuestionRecord[];
  documents: Array<{
    id: string;
    sessionId: string;
    filename: string;
    mimeType: string;
    pageCount: number;
    createdAt: string;
  }>;
  agentStatus: string;
  agentBridgeSeenAt?: string | null;
  activeLecture?: ActiveLectureResponse;
  teachingTimeline?: any | null;
}

export type ExplanationLevel = "intuition" | "basic" | "detailed" | "proof" | "application" | "advanced";
export type StepStatus = "unread" | "understood" | "confusing";

export interface ExplanationBlock {
  id: string;
  level: ExplanationLevel;
  title: string;
  content: string;
  author: AuthorType;
  createdAt: string;
}

export interface SimulationActionButton {
  label: string;
  target: string;
  params: Record<string, number | string | boolean>;
}

export interface LectureStep {
  id: string;
  lectureId: string;
  stepId: string;
  indexOrder: number;
  title: string;
  narration: string;
  formulas: string[];
  elementIds: string[];
  highlightIds: string[];
  focusBBox?: BBox | null;
  simulationState: Record<string, any>;
  simulationActions: SimulationActionButton[];
  thinkingQuestion?: string | null;
  explanations: ExplanationBlock[];
  status: StepStatus;
  bookmarked: boolean;
  personalNotes: string;
  userHighlights: Array<{ text: string; note?: string }>;
  createdAt: string;
  updatedAt: string;
}

export interface LectureInfo {
  id: string;
  sessionId: string;
  pageId: string;
  title: string;
  subject: string;
  summary: string;
  currentStepId?: string | null;
  readingMode: "step" | "all";
  scrollY: number;
  lastSelection?: {
    stepId?: string | null;
    text: string;
    actionType: string;
    updatedAt: string;
  } | null;
  createdAt: string;
  updatedAt: string;
}

export interface ActiveLectureResponse {
  lecture: LectureInfo | null;
  steps: LectureStep[];
}

export interface StudentPrompt {
  id: string;
  sessionId: string;
  pageId: string;
  requestId: string;
  runId: string;
  question: string;
  hint: string;
  focusElementIds: string[];
  status: "waiting" | "answered" | "skipped" | "cancelled";
  studentResponse?: string | null;
  createdAt?: string;
  updatedAt?: string;
}

export type StudentPromptAction = "answer" | "board_submit" | "hint" | "skip" | "cancel";

export interface UndoRedoConflict {
  elementId: string;
  field?: string;
  reason: string;
}

export interface UndoRedoResponse {
  ok: boolean;
  message?: string;
  conflicts?: UndoRedoConflict[];
  skippedIds?: string[];
}
