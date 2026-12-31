import { Activity, ChartNoAxesCombined, GitBranch, LayoutGrid, Loader2, MessageSquare, Paperclip, Pen, Send, X } from "lucide-react";
import React, { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { api } from "./api";
import { ContextToolbar, type ContextKind } from "./components/ContextToolbar";
import { ChatSidebar, type AgentSnapshot, type ChatMessage } from "./components/ChatSidebar";
import { ExportModal, FormulaModal, NewSessionModal } from "./components/Modals";
import { FolderTreeModal } from "./components/FolderTreeModal";
import { LLMSettingsModal } from "./components/LLMSettingsModal";
import { LearningDashboardModal } from "./components/LearningDashboardModal";
import { SessionWrapupModal } from "./components/SessionWrapupModal";
import type { ExerciseItem } from "./components/PracticePanel";
import { ReplayBar } from "./components/ReplayBar";
import { RightPanel, type SidebarTab } from "./components/RightPanel";
import { StudentPromptBanner } from "./components/StudentPromptBanner";
import { ToolbarLeft, boardToolName } from "./components/ToolbarLeft";
import { TopBar } from "./components/TopBar";
import { Button, Input, Modal } from "./components/ui";
import { WhiteboardCanvas, type ElementRenderStatusInfo } from "./components/WhiteboardCanvas";
import { hasNativeWidget } from "./components/widgets/WidgetRegistry";
import { useBoardHistory } from "./hooks/useBoardHistory";
import { useBoardSocket } from "./hooks/useBoardSocket";
import { useStudentPrompt } from "./hooks/useStudentPrompt";
import { computeFitViewport, computeFocusViewport, computeReadingViewport, getElementBBox, placeBoardWidget } from "./utils/geometry";
import { findLectureLinks } from "./utils/lectureLinks";
import type {
  BBox,
  BackgroundType,
  BoardElement,
  BoardEvent,
  FolderInfo,
  LectureInfo,
  LectureStep,
  PageInfo,
  QuestionRecord,
  SessionInfo,
  SimulationActionButton,
  TeacherPointer,
  ToolType,
  Viewport,
} from "./types";

const QuickPlotModal = lazy(() => import("./components/QuickPlotModal").then((module) => ({ default: module.QuickPlotModal })));
const MermaidModal = lazy(() => import("./components/MermaidModal").then((module) => ({ default: module.MermaidModal })));
const PrintView = lazy(() => import("./components/PrintView").then((module) => ({ default: module.PrintView })));

const VIEWPORT_SAVE_DEBOUNCE_MS = 300;
const MAX_DELETED_IDS_PER_PAGE = 200;
const MAX_PENDING_ACK_EVENTS = 512;
const screenshotParams = new URLSearchParams(window.location.search);
const captureMode = screenshotParams.get("capture") === "board";
const captureLectureMode = screenshotParams.get("capture") === "lecture";
const captureAuthorOnly = screenshotParams.get("author") === "teacher";

interface BoardNavigationPoint {
  sessionId: string;
  pageId: string;
  viewport: Viewport;
  stepId: string | null;
  lecture: LectureInfo | null;
  lectureSteps: LectureStep[];
  selectedIds: string[];
  selectionBox: BBox | null;
  tab: SidebarTab;
  panelOpen: boolean;
}

export default function App() {
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [folders, setFolders] = useState<FolderInfo[]>([]);
  const [newSessionFolderId, setNewSessionFolderId] = useState<string | null>(null);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [pages, setPages] = useState<PageInfo[]>([]);
  const [pageAction, setPageAction] = useState<{ page: PageInfo; kind: "rename" | "delete"; fromAgent?: boolean } | null>(null);
  const [pageTitle, setPageTitle] = useState("");
  const [pageActionError, setPageActionError] = useState("");
  const [pageActionBusy, setPageActionBusy] = useState(false);
  const lastDeletedPageRef = useRef("");
  const [activePageId, setActivePageId] = useState<string>("");
  const [elements, setElements] = useState<BoardElement[]>([]);
  const [questions, setQuestions] = useState<QuestionRecord[]>([]);
  const [documents, setDocuments] = useState<Array<{ id: string; filename: string; pageCount: number; createdAt: string }>>([]);
  const [events, setEvents] = useState<BoardEvent[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [agentSnap, setAgentSnap] = useState<AgentSnapshot | null>(null);
  const [reflowing, setReflowing] = useState(false);
  const [loadingBoard, setLoadingBoard] = useState(true);
  const [visualPlaceholder, setVisualPlaceholder] = useState<{ elementId?: string; label: string; bbox?: BBox } | null>(null);
  const [lecture, setLecture] = useState<LectureInfo | null>(null);
  const [lectureSteps, setLectureSteps] = useState<LectureStep[]>([]);
  const [activeStepId, setActiveStepId] = useState<string | null>(null);
  const [navigationHistory, setNavigationHistory] = useState<BoardNavigationPoint[]>([]);
  const [boardPrompt, setBoardPrompt] = useState("");
  const [newStepBadge, setNewStepBadge] = useState(0);
  const [sidebarWidth, setSidebarWidth] = useState<number>(() =>
    Math.round(Math.min(460, Math.max(340, window.innerWidth * 0.29)))
  );

  const [wsConnected, setWsConnected] = useState(false);
  const [agentStatus, setAgentStatus] = useState("idle");
  const [agentBridgeSeenAt, setAgentBridgeSeenAt] = useState<string | null | undefined>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [toastAction, setToastAction] = useState<{ label: string; onClick: () => void } | null>(null);

  const [tool, setTool] = useState<ToolType>("select");
  const [color, setColor] = useState("#0f172a");
  const [strokeWidth, setStrokeWidth] = useState(2.5);
  const [dashed, setDashed] = useState(false);
  const [fillEnabled, setFillEnabled] = useState(false);
  const [simStates, setSimStates] = useState<Record<string, Record<string, any>>>({});
  const [simCommands, setSimCommands] = useState<Record<string, Record<string, any>>>({});
  const [quickPlotOpen, setQuickPlotOpen] = useState(false);
  const [mermaidOpen, setMermaidOpen] = useState(false);
  const [printOpen, setPrintOpen] = useState(false);
  const [exportingPdf, setExportingPdf] = useState<string | null>(null);
  const [printMode, setPrintMode] = useState<{ kind: "lecture" } | { kind: "board"; scope: "current" | "all" | "teacher_only"; activePageId: string }>({ kind: "lecture" });
  const [llmSettingsOpen, setLlmSettingsOpen] = useState(() => !captureMode && screenshotParams.get("settings") === "ai");
  const [dashboardOpen, setDashboardOpen] = useState(false);
  const [wrapupOpen, setWrapupOpen] = useState(false);
  const [exercises, setExercises] = useState<ExerciseItem[]>([]);
  const [dueReviewCount, setDueReviewCount] = useState(0);
  const [viewport, setViewport] = useState<Viewport>({ x: 0, y: 0, zoom: 1 });
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [selectionBox, setSelectionBox] = useState<BBox | null>(null);
  const [contextOpen, setContextOpen] = useState(false);
  const [contextTurn, setContextTurn] = useState<{ requestId: string; prompt: string; actionType: string; error?: string } | null>(null);
  const [followTeacher, setFollowTeacher] = useState(true);
  const [rightOpen, setRightOpen] = useState(false);
  const paperRef = useRef<HTMLElement>(null);
  const [sidebarTab, setSidebarTab] = useState<SidebarTab>("lecture");
  const [teacherPointer, setTeacherPointer] = useState<TeacherPointer | null>(null);
  const [recentAgentIds, setRecentAgentIds] = useState<string[]>([]);
  const [laserPoint, setLaserPoint] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    if (!rightOpen) return;
    const paper = paperRef.current;
    const narrow = window.matchMedia("(max-width: 899px)");
    const syncBoard = () => {
      if (paper) paper.inert = narrow.matches;
    };
    syncBoard();
    narrow.addEventListener("change", syncBoard);
    return () => {
      narrow.removeEventListener("change", syncBoard);
      if (paper) paper.inert = false;
    };
  }, [rightOpen]);

  const [formulaModal, setFormulaModal] = useState<{ open: boolean; x: number; y: number; editEl?: BoardElement }>({
    open: false,
    x: 160,
    y: 160,
  });
  const [newSessionOpen, setNewSessionOpen] = useState(false);
  const [sessionsModalOpen, setSessionsModalOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);

  const [replayOpen, setReplayOpen] = useState(false);
  const [replayIdx, setReplayIdx] = useState(0);
  const [replayPlaying, setReplayPlaying] = useState(false);
  const [replaySpeed, setReplaySpeed] = useState(1);

  const canvasRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const activePageRef = useRef(activePageId);
  const elementsRef = useRef(elements);
  elementsRef.current = elements;
  const sessionRef = useRef(session);
  const lectureRef = useRef(lecture);
  const followRef = useRef(followTeacher);
  const viewportSaveTimer = useRef<number | undefined>(undefined);
  const laserClearTimer = useRef<number | undefined>(undefined);
  const pointerClearTimer = useRef<number | undefined>(undefined);
  const recentAgentTimers = useRef(new Map<string, number>());
  const lectureReplayTimers = useRef<number[]>([]);
  const lectureNavigationId = useRef(0);
  const stateLoadId = useRef(0);
  const loadedBoardOnce = useRef(false);
  const socketWasConnected = useRef(false);
  const toastTimer = useRef<number | undefined>(undefined);
  const aiTurnAddedCountRef = useRef(0);
  const blankTurnRef = useRef<{ viewportChange: number } | null>(null);
  const viewportChangeId = useRef(0);
  const pendingRenderEventIdsRef = useRef<
    Map<string, { eventId?: string; revision: number; sessionId?: string; pageId?: string }>
  >(new Map());
  const deletedElementIdsRef = useRef<Map<string, Set<string>>>(new Map());

  activePageRef.current = activePageId;
  sessionRef.current = session;
  lectureRef.current = lecture;
  followRef.current = followTeacher;

  const trackPendingAckEvent = useCallback(
    (elementId: string, revision: number, eventId?: string, sessionId?: string, pageId?: string) => {
      if (!elementId || !eventId) return;
      const map = pendingRenderEventIdsRef.current;
      if ((map.get(elementId)?.revision ?? -1) > revision) return;
      map.delete(elementId);
      map.set(elementId, { eventId, revision, sessionId, pageId });
      while (map.size > MAX_PENDING_ACK_EVENTS) {
        const oldest = map.keys().next().value;
        if (oldest === undefined) break;
        map.delete(oldest);
      }
    },
    []
  );

  const markElementDeleted = useCallback((pageId: string, elementId: string) => {
    if (!pageId || !elementId) return;
    let set = deletedElementIdsRef.current.get(pageId);
    if (!set) {
      set = new Set<string>();
      deletedElementIdsRef.current.set(pageId, set);
    }
    set.delete(elementId);
    set.add(elementId);
    while (set.size > MAX_DELETED_IDS_PER_PAGE) {
      const oldest = set.values().next().value;
      if (oldest === undefined) break;
      set.delete(oldest);
    }
  }, []);

  const unmarkElementDeleted = useCallback((pageId: string, elementId: string) => {
    deletedElementIdsRef.current.get(pageId)?.delete(elementId);
  }, []);

  const isElementDeleted = useCallback((pageId: string, elementId: string) => {
    return deletedElementIdsRef.current.get(pageId)?.has(elementId) ?? false;
  }, []);

  const showToast = useCallback((msg: string, action?: { label: string; onClick: () => void }) => {
    setToast(msg);
    setToastAction(action || null);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => {
      setToast(null);
      setToastAction(null);
    }, action ? 6500 : 2800);
  }, []);

  const emphasizeElements = useCallback((ids: string[], duration = 1100) => {
    setRecentAgentIds((previous) => [...new Set([...previous, ...ids])]);
    for (const id of ids) {
      window.clearTimeout(recentAgentTimers.current.get(id));
      recentAgentTimers.current.set(id, window.setTimeout(() => {
        recentAgentTimers.current.delete(id);
        setRecentAgentIds((previous) => previous.filter((value) => value !== id));
      }, duration));
    }
  }, []);

  const focusBBox = useCallback((bbox: BBox, maxZoom = 1.8) => {
    if (!canvasRef.current) return;
    const vp = computeFocusViewport(bbox, canvasRef.current.clientWidth, canvasRef.current.clientHeight, maxZoom);
    setViewport(vp);
  }, []);

  const focusElementIds = useCallback((ids: string[]) => {
    if (!ids.length) return;
    const targets = elementsRef.current.filter((el) => ids.includes(el.id));
    if (!targets.length) return;
    setSelectedIds(targets.map((el) => el.id));
    const minX = Math.min(...targets.map((el) => el.x));
    const minY = Math.min(...targets.map((el) => el.y));
    const maxX = Math.max(...targets.map((el) => el.x + (el.width || 120)));
    const maxY = Math.max(...targets.map((el) => el.y + (el.height || 60)));
    focusBBox({ x: minX, y: minY, width: Math.max(80, maxX - minX), height: Math.max(60, maxY - minY) }, 1.5);
  }, [focusBBox]);

  const {
    activePrompt,
    clearPrompt,
    applyPendingPrompt,
    handlePromptWSMessage,
    handlePromptRespond,
  } = useStudentPrompt({
    sessionId: session?.id,
    followTeacher,
    focusElementIds,
    showToast,
  });

  useEffect(() => {
    const pendingEvents = pendingRenderEventIdsRef.current;
    const recentTimers = recentAgentTimers.current;
    return () => {
      if (viewportSaveTimer.current) window.clearTimeout(viewportSaveTimer.current);
      if (laserClearTimer.current) window.clearTimeout(laserClearTimer.current);
      if (pointerClearTimer.current) window.clearTimeout(pointerClearTimer.current);
      if (toastTimer.current) window.clearTimeout(toastTimer.current);
      recentTimers.forEach((timer) => window.clearTimeout(timer));
      recentTimers.clear();
      lectureReplayTimers.current.forEach((timer) => window.clearTimeout(timer));
      pendingEvents.clear();
    };
  }, []);

  const loadState = useCallback(async (sid?: string, pid?: string, rememberPage = false) => {
    const loadId = ++stateLoadId.current;
    setLoadingBoard(true);
    try {
      const [sessList, folderRes] = await Promise.all([
        api.listSessions(),
        api.listFolders().catch(() => ({ folders: [] })),
      ]);
      if (loadId !== stateLoadId.current) return;
      const target = sid ? sessList.find((item) => item.id === sid) : undefined;
      if (!target) {
        loadedBoardOnce.current = true;
        sessionRef.current = null;
        activePageRef.current = "";
        setSessions(sessList);
        setFolders(folderRes.folders);
        setSession(null);
        setPages([]);
        setActivePageId("");
        setElements([]);
        setQuestions([]);
        setDocuments([]);
        setEvents([]);
        setLecture(null);
        setLectureSteps([]);
        setActiveStepId(null);
        setNavigationHistory([]);
        setChatMessages([]);
        setAgentSnap(null);
        setExercises([]);
        setSelectedIds([]);
        setSelectionBox(null);
        setContextOpen(false);
        setContextTurn(null);
        setSimStates({});
        setSimCommands({});
        setReplayOpen(false);
        setReplayPlaying(false);
        setViewport({ x: 0, y: 0, zoom: 1 });
        setRightOpen(false);
        clearPrompt();
        const url = new URL(window.location.href);
        url.searchParams.delete("session_id");
        url.searchParams.delete("page_id");
        window.history.replaceState(window.history.state, "", url);
        return;
      }
      const st = await api.getState(target.id, target.id === sid ? pid : undefined);
      if (loadId !== stateLoadId.current) return;
      const [evRes, lecRes, chatRes, promptRes, exRes, dashRes] = await Promise.all([
        api.getChanges(st.session.id, 300),
        api.getActiveLecture(st.session.id, st.activePageId),
        api.getClassroomMessages(st.session.id),
        api.getPendingPrompts(st.session.id).catch(() => null),
        api.listExercises(st.session.id).catch(() => ({ ok: true, exercises: [] })),
        api.getLearningDashboard().catch(() => null),
      ]);
      if (loadId !== stateLoadId.current) return;
      const sessionChanged = st.session.id !== sessionRef.current?.id;
      if (sessionChanged || st.activePageId !== activePageRef.current) {
        setSelectedIds([]);
        setSelectionBox(null);
        setContextOpen(false);
        setContextTurn(null);
        setTeacherPointer(null);
        setLaserPoint(null);
        setSimStates({});
        setSimCommands({});
        setReplayOpen(false);
        setReplayPlaying(false);
        pendingRenderEventIdsRef.current.clear();
        if (sessionChanged) {
          clearPrompt();
          setNavigationHistory([]);
          setBoardPrompt("");
          deletedElementIdsRef.current.clear();
        }
      }
      loadedBoardOnce.current = true;
      setSessions(sessList);
      setFolders(folderRes.folders || []);
      setSession(st.session);
      setPages(st.pages);
      setActivePageId(st.activePageId);
      if (!captureMode) {
        const url = new URL(window.location.href);
        url.searchParams.set("session_id", st.session.id);
        url.searchParams.set("page_id", st.activePageId);
        window.history.replaceState(window.history.state, "", url);
      }
      setElements(st.elements);
      for (const el of st.elements) {
        unmarkElementDeleted(st.activePageId, el.id);
      }
      setQuestions(st.questions);
      setDocuments(st.documents);
      const savedViewport = st.session.viewport || { x: 0, y: 0, zoom: 1 };
      const zoom = Number(screenshotParams.get("zoom"));
      const x = Number(screenshotParams.get("x"));
      const y = Number(screenshotParams.get("y"));
      setViewport(captureMode && zoom > 0 && Number.isFinite(zoom) && Number.isFinite(x) && Number.isFinite(y)
        ? { x, y, zoom } : savedViewport);
      setAgentStatus(st.agentStatus || "idle");
      setAgentBridgeSeenAt(st.agentBridgeSeenAt);
      setEvents(evRes.events);
      setLecture(lecRes.lecture);
      setLectureSteps(lecRes.steps);
      setActiveStepId(lecRes.lecture?.currentStepId || lecRes.steps[0]?.stepId || null);
      setNewStepBadge(0);
      setChatMessages(chatRes.messages);
      setAgentSnap(chatRes.agent);
      applyPendingPrompt(promptRes?.activePrompt, st.session.id);
      setExercises(exRes.exercises || []);
      if (dashRes?.ok) {
        setDueReviewCount(dashRes.stats.dueReviewCount || 0);
      }
      if (rememberPage) await api.patchSession(st.session.id, { activePageId: st.activePageId });
      return st;
    } finally {
      if (loadId === stateLoadId.current) setLoadingBoard(false);
    }
  }, [applyPendingPrompt, clearPrompt, unmarkElementDeleted]);

  const { runUndo, runRedo } = useBoardHistory({
    sessionId: session?.id,
    pageId: activePageId,
    showToast,
    onRefreshState: async (sid, pid) => { await loadState(sid, pid); },
  });

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    loadState(params.get("session_id") || undefined, params.get("page_id") || undefined)
      .catch((err: Error) => showToast(`Lỗi tải bảng: ${err.message}`));
  }, [loadState, showToast]);

  const handleViewportChange = useCallback((vp: Viewport) => {
    viewportChangeId.current += 1;
    setViewport(vp);
    const sid = sessionRef.current?.id;
    if (!sid) return;
    if (viewportSaveTimer.current) window.clearTimeout(viewportSaveTimer.current);
    viewportSaveTimer.current = window.setTimeout(() => {
      api.patchSession(sid, { viewport: vp }).catch(() => {});
    }, VIEWPORT_SAVE_DEBOUNCE_MS);
  }, []);

  const handleReflow = async () => {
    const canvas = canvasRef.current;
    if (!canvas || !session || !activePageId || reflowing) return;
    const sid = session.id;
    const pid = activePageId;
    const measurements: Record<string, { revision: number; height: number }> = {};
    for (const element of elementsRef.current.filter(
      (el) => !el.hidden && !el.locked && el.author === "agent" && (el.type === "text" || el.type === "sticky")
    ).slice(0, 500)) {
      const node = canvas.querySelector<HTMLElement>(`[data-el-id="${CSS.escape(element.id)}"]`);
      if (!node) continue;
      const height = element.type === "sticky" && node.firstElementChild instanceof HTMLElement
        ? node.firstElementChild.offsetHeight + 26 : node.offsetHeight;
      if (height >= 24 && height <= 10000) measurements[element.id] = { revision: element.revision, height };
    }
    setReflowing(true);
    try {
      const arranged = await api.reflowPage(sid, pid, {
        width: Math.max(1220, Math.min(1640, canvas.clientWidth / 0.92 - 64)),
        currentStepId: activeStepId,
        measurements,
      });
      if (sessionRef.current?.id !== sid || activePageRef.current !== pid) return;
      if (arranged.focus) {
        handleViewportChange(computeReadingViewport(arranged.focus, canvas.clientWidth, canvas.clientHeight, 1));
      }
      if (arranged.changed) {
        showToast("Đã sắp xếp phần AI trên trang", {
          label: "Hoàn tác",
          onClick: () => { void runUndo("agent", "Đã hoàn tác bố cục", sid, pid); },
        });
      } else {
        showToast(arranged.focus ? "Các khối đã được sắp xếp" : "Trang chưa có khối AI có thể sắp xếp");
      }
    } catch (error) {
      showToast((error as Error).message);
    } finally {
      setReflowing(false);
    }
  };

  const handlePageDeleted = useCallback((sid: string, pid: string, fallbackPid: string) => {
    if (sessionRef.current?.id !== sid || lastDeletedPageRef.current === pid) return;
    lastDeletedPageRef.current = pid;
    const viewingDeletedPage = activePageRef.current === pid;
    if (viewingDeletedPage && viewportSaveTimer.current) window.clearTimeout(viewportSaveTimer.current);
    setPageAction((previous) => previous?.page.id === pid ? null : previous);
    setPages((previous) => previous.filter((p) => p.id !== pid));
    setNavigationHistory((previous) => previous.filter((point) => point.pageId !== pid));
    void loadState(sid, viewingDeletedPage ? fallbackPid : activePageRef.current)
      .catch((error: Error) => showToast(error.message));
  }, [loadState, showToast]);

  const handleWSMessage = useCallback(
    (msg: { type: string; [key: string]: any }) => {
      const curPage = activePageRef.current;
      const curSession = sessionRef.current?.id;
      if (
        msg.type.startsWith("chat_") ||
        msg.type === "classroom_status" ||
        msg.type === "student_prompt" ||
        msg.type === "student_prompt_resolved"
      ) {
        if (!curSession || (msg.sessionId ?? msg.agent?.sessionId ?? msg.prompt?.sessionId) !== curSession) return;
      }
      switch (msg.type) {
        case "element_added":
          if (msg.element?.pageId === curPage && msg.element?.sessionId === curSession && msg.element?.id) {
            const incoming = msg.element as BoardElement;
            if (isElementDeleted(curPage, incoming.id)) break;
            const incomingRev = incoming.revision ?? 0;
            trackPendingAckEvent(
              incoming.id,
              incomingRev,
              typeof msg.eventId === "string" ? msg.eventId : undefined,
              curSession,
              curPage
            );
            setElements((prev) => {
              const existing = prev.find((e) => e.id === incoming.id);
              if (!existing) return [...prev, incoming];
              if (incomingRev < (existing.revision ?? 0)) return prev;
              return prev.map((e) => (e.id === incoming.id ? incoming : e));
            });
            if (incoming.author === "agent") {
              aiTurnAddedCountRef.current += 1;
              emphasizeElements([incoming.id]);
            }
          }
          break;
        case "element_updated":
          if (msg.element?.pageId === curPage && msg.element?.sessionId === curSession && msg.element?.id) {
            const incoming = msg.element as BoardElement;
            if (isElementDeleted(curPage, incoming.id)) break;
            const incomingRev = incoming.revision ?? 0;
            const existing = elementsRef.current.find((element) => element.id === incoming.id);
            if (incomingRev < (existing?.revision ?? 0)) break;
            if (incoming.type === "simulation" && existing &&
              JSON.stringify(incoming.meta?.simParams ?? incoming.meta?.state) !==
              JSON.stringify(existing.meta?.simParams ?? existing.meta?.state)) {
              setSimStates((previous) => Object.fromEntries(Object.entries(previous).filter(([id]) => id !== incoming.id)));
              setSimCommands((previous) => Object.fromEntries(Object.entries(previous).filter(([id]) => id !== incoming.id)));
            }
            trackPendingAckEvent(
              incoming.id,
              incomingRev,
              typeof msg.eventId === "string" ? msg.eventId : undefined,
              curSession,
              curPage
            );
            setElements((prev) =>
              prev.map((e) => {
                if (e.id !== incoming.id) return e;
                if (incomingRev < (e.revision ?? 0)) return e;
                return incoming;
              })
            );
          }
          break;
        case "element_deleted": {
          const deletedId = msg.id ?? msg.elementId;
          if (msg.pageId === curPage && typeof deletedId === "string") {
            markElementDeleted(curPage, deletedId);
            pendingRenderEventIdsRef.current.delete(deletedId);
            setElements((prev) => prev.filter((e) => e.id !== deletedId));
            setSelectedIds((prev) => prev.filter((id) => id !== deletedId));
          }
          break;
        }
        case "page_elements_replaced":
          if (msg.pageId === curPage) {
            const nextElements: BoardElement[] = msg.elements || [];
            for (const el of nextElements) {
              unmarkElementDeleted(curPage, el.id);
            }
            const previousParams = new Map(elementsRef.current
              .filter((element) => element.type === "simulation")
              .map((element) => [element.id, JSON.stringify(element.meta?.simParams || {})]));
            const changedIds = new Set(nextElements
              .filter((element) => element.type === "simulation" &&
                previousParams.get(element.id) !== JSON.stringify(element.meta?.simParams || {}))
              .map((element) => element.id));
            if (changedIds.size) {
              setSimCommands((previous) => Object.fromEntries(Object.entries(previous).filter(([id]) => !changedIds.has(id))));
              setSimStates((previous) => Object.fromEntries(Object.entries(previous).filter(([id]) => !changedIds.has(id))));
            }
            setElements(nextElements);
          }
          break;
        case "question_created":
          if (msg.question?.sessionId !== curSession) break;
          setQuestions((prev) => [msg.question, ...prev.filter((q) => q.id !== msg.question.id)]);
          break;
        case "question_updated":
          setQuestions((prev) => prev.map((q) => (q.id === msg.question.id ? msg.question : q)));
          break;
        case "page_created":
          if (msg.page?.sessionId !== curSession) break;
          setPages((prev) => (prev.some((p) => p.id === msg.page.id) ? prev : [...prev, msg.page]));
          if (msg.activate && sessionRef.current) {
            loadState(sessionRef.current.id, msg.page.id).catch(() => {});
          }
          break;
        case "page_updated":
          setPages((prev) => prev.map((p) => (p.id === msg.page.id ? msg.page : p)));
          break;
        case "page_deletion_requested":
          if (msg.page?.sessionId === curSession && !captureMode) {
            setPageActionError("");
            setPageAction((previous) => previous ?? { page: msg.page, kind: "delete", fromAgent: true });
          }
          break;
        case "page_deleted":
          handlePageDeleted(msg.sessionId, msg.pageId, msg.fallbackPageId);
          break;
        case "document_imported":
          if (sessionRef.current && msg.sessionId === curSession) {
            loadState(sessionRef.current.id, curPage).catch(() => {});
            showToast("Đã nhập tài liệu lên bảng");
          }
          break;
        case "teacher_pointer":
          if (pointerClearTimer.current) window.clearTimeout(pointerClearTimer.current);
          if (!msg.pointer || !msg.pointer.visible) {
            setTeacherPointer(null);
          } else if (!msg.pointer.pageId || msg.pointer.pageId === curPage) {
            setTeacherPointer(msg.pointer);
            pointerClearTimer.current = window.setTimeout(() => setTeacherPointer(null), 4500);
          }
          break;
        case "agent_status":
          setAgentStatus(msg.status || "idle");
          setAgentBridgeSeenAt(msg.seenAt);
          break;
        case "laser":
          if (msg.pageId === curPage) {
            setLaserPoint({ x: msg.x, y: msg.y });
            if (laserClearTimer.current) window.clearTimeout(laserClearTimer.current);
            laserClearTimer.current = window.setTimeout(() => setLaserPoint(null), 700);
          }
          break;
        case "lecture_created":
          if (msg.lecture?.sessionId !== curSession || (msg.lecture?.pageId && msg.lecture.pageId !== curPage)) {
            break;
          }
          lectureRef.current = msg.lecture;
          setLecture(msg.lecture);
          setLectureSteps([]);
          setActiveStepId(null);
          setNewStepBadge(0);
          break;
        case "lecture_cleared":
          if (msg.sessionId && msg.sessionId !== sessionRef.current?.id) {
            break;
          }
          if (msg.lectureId && msg.lectureId !== lectureRef.current?.id) {
            break;
          }
          setLecture(null);
          setLectureSteps([]);
          setActiveStepId(null);
          setNewStepBadge(0);
          break;
        case "lecture_state_updated":
          if (msg.lecture?.sessionId !== curSession || (msg.lecture?.pageId && msg.lecture.pageId !== curPage)) {
            break;
          }
          setLecture(msg.lecture);
          break;
        case "lecture_step_added":
          if (msg.step?.lectureId && msg.step.lectureId !== lectureRef.current?.id) {
            break;
          }
          if (msg.lectureId && msg.lectureId !== lectureRef.current?.id) {
            break;
          }
          setLectureSteps((prev) => (prev.some((s) => s.stepId === msg.step.stepId) ? prev : [...prev, msg.step]));
          setNewStepBadge((n) => n + 1);
          setActiveStepId((current) => current ?? msg.step.stepId);
          break;
        case "lecture_step_updated":
          if (msg.step?.lectureId && msg.step.lectureId !== lectureRef.current?.id) {
            break;
          }
          if (msg.lectureId && msg.lectureId !== lectureRef.current?.id) {
            break;
          }
          setLectureSteps((prev) => prev.map((s) => (s.stepId === msg.step.stepId ? msg.step : s)));
          break;
        case "lecture_delta":
          if (msg.lectureId && msg.lectureId !== lectureRef.current?.id) {
            break;
          }
          setLectureSteps((prev) =>
            prev.map((s) => {
              if (s.stepId !== msg.stepId) return s;
              const field = msg.field === "title" ? "title" : "narration";
              const cur = String((s as any)[field] || "");
              const nextVal = msg.replace ? String(msg.delta || "") : cur + String(msg.delta || "");
              return { ...s, [field]: nextVal };
            })
          );
          if (msg.stepId) setActiveStepId(msg.stepId);
          break;
        case "classroom_status":
          if (msg.agent) {
            setAgentSnap(msg.agent);
            if (["IDLE", "COMPLETED", "CANCELLED", "ERROR"].includes(String(msg.agent.status || ""))) {
              if (pointerClearTimer.current) window.clearTimeout(pointerClearTimer.current);
              setTeacherPointer(null);
            }
          }
          break;
        case "chat_message":
          if (msg.message) {
            if (msg.message.role === "user") {
              blankTurnRef.current = elementsRef.current.length === 0 ? { viewportChange: viewportChangeId.current } : null;
            }
            setChatMessages((prev) => (prev.some((m) => m.id === msg.message.id) ? prev : [...prev, msg.message]));
          }
          break;
        case "chat_delta":
          setChatMessages((prev) =>
            prev.map((m) => (m.id === msg.messageId ? { ...m, content: msg.content, status: "streaming" } : m))
          );
          break;
        case "chat_done": {
          if (pointerClearTimer.current) window.clearTimeout(pointerClearTimer.current);
          setTeacherPointer(null);
          const addedCount = aiTurnAddedCountRef.current;
          const blankTurn = blankTurnRef.current;
          blankTurnRef.current = null;
          aiTurnAddedCountRef.current = 0;
          if (msg.message) {
            setChatMessages((prev) => prev.some((m) => m.id === msg.message.id)
              ? prev.map((m) => (m.id === msg.message.id ? msg.message : m))
              : [...prev, msg.message]);
          }
          if (addedCount > 0 && curSession && curPage) {
            if (blankTurn?.viewportChange === viewportChangeId.current && followRef.current && canvasRef.current) {
              const fitted = computeFitViewport(
                elementsRef.current,
                canvasRef.current.clientWidth,
                canvasRef.current.clientHeight,
                true
              );
              setViewport(fitted);
            }
            const sid = curSession;
            const pid = curPage;
            showToast(`AI đã thêm ${addedCount} phần tử lên bảng`, {
              label: "Hoàn tác AI",
              onClick: () => {
                void runUndo("agent", "Đã hoàn tác thao tác của AI", sid, pid);
              },
            });
          }
          break;
        }
        case "chat_cancelled":
          if (!msg.queued) {
            aiTurnAddedCountRef.current = 0;
            blankTurnRef.current = null;
            if (pointerClearTimer.current) window.clearTimeout(pointerClearTimer.current);
            setTeacherPointer(null);
          }
          setChatMessages((prev) => prev.map((m) => (m.id === msg.messageId ? { ...m, status: "cancelled" } : m)));
          break;
        case "chat_error":
          aiTurnAddedCountRef.current = 0;
          blankTurnRef.current = null;
          if (pointerClearTimer.current) window.clearTimeout(pointerClearTimer.current);
          setTeacherPointer(null);
          setChatMessages((prev) =>
            prev.map((m) => (m.id === msg.messageId ? { ...m, status: "error", error: msg.error } : m))
          );
          break;
        case "chat_cleared":
          setChatMessages([]);
          setContextTurn(null);
          clearPrompt();
          setAgentSnap(msg.agent || null);
          break;
        case "student_prompt":
        case "student_prompt_resolved":
          handlePromptWSMessage(msg, curSession);
          break;
        case "session_created":
        case "session_updated":
          if (msg.session?.id === curSession) setSession(msg.session);
          api.listSessions().then(setSessions).catch(() => {});
          break;
        case "session_deleted":
          if (msg.sessionId === sessionRef.current?.id) {
            loadState(msg.fallbackSessionId || undefined).catch(() => {});
          } else {
            api.listSessions().then(setSessions).catch(() => {});
          }
          break;
        case "folder_created":
        case "folder_updated":
        case "folder_deleted":
          api.listFolders().then((r) => setFolders(r.folders || [])).catch(() => {});
          if (msg.type === "folder_deleted") {
            api.listSessions().then(setSessions).catch(() => {});
          }
          break;
        case "simulation_action": {
          if (msg.sessionId !== curSession || msg.pageId !== curPage || !msg.elementId) break;
          const frame = Array.from(document.querySelectorAll<HTMLIFrameElement>("iframe[data-sim-id]"))
            .find((item) => item.dataset.simId === msg.elementId);
          frame?.contentWindow?.postMessage(
            { type: "wb_sim_action", target: msg.target, params: msg.params }, window.location.origin
          );
          setSimCommands((previous) => ({
            ...previous,
            [msg.elementId]: { ...msg.params, _target: msg.target, _issuedAt: Date.now() },
          }));
          break;
        }
        case "visual_placeholder":
          if (msg.sessionId !== curSession || msg.pageId !== curPage) break;
          if (msg.action === "finish") {
            setVisualPlaceholder(null);
          } else {
            setVisualPlaceholder({
              elementId: msg.elementId,
              label: msg.label || "Đang dựng đồ thị…",
              bbox: msg.bbox,
            });
          }
          break;
        case "focus_region":
          if (followRef.current && msg.pageId === curPage && msg.bbox) {
            const canvas = canvasRef.current;
            if (msg.reading && canvas) {
              const target = computeReadingViewport(msg.bbox, canvas.clientWidth, canvas.clientHeight, 1);
              if (msg.persist) handleViewportChange(target);
              else setViewport(target);
            } else {
              focusBBox(msg.bbox, 2.0);
            }
          }
          break;
        case "exercise_created":
          if (msg.sessionId === curSession && msg.exercise) {
            setExercises((prev) =>
              prev.some((e) => e.id === msg.exercise.id) ? prev : [...prev, msg.exercise]
            );
          }
          break;
        case "exercise_updated":
          if (msg.sessionId === curSession && msg.exercise) {
            setExercises((prev) => prev.map((e) => (e.id === msg.exercise.id ? msg.exercise : e)));
          }
          break;
        default:
          break;
      }
    },
    [clearPrompt, emphasizeElements, focusBBox, handlePageDeleted, handlePromptWSMessage, handleViewportChange, isElementDeleted, loadState, markElementDeleted, runUndo, showToast, trackPendingAckEvent, unmarkElementDeleted]
  );

  const { sendAck, clientId } = useBoardSocket(handleWSMessage, setWsConnected);

  const handleElementRenderStatus = useCallback(
    (info: ElementRenderStatusInfo) => {
      const pending = pendingRenderEventIdsRef.current.get(info.elementId);
      if (!pending || pending.revision !== info.revision || pending.sessionId !== info.sessionId
        || pending.pageId !== info.pageId || pending.pageId !== activePageRef.current) return;
      sendAck({
        ...pending,
        elementId: info.elementId,
        status: info.status,
        error: info.error ?? null,
      });
      if (info.status === "rendered" || info.status === "failed") {
        pendingRenderEventIdsRef.current.delete(info.elementId);
      }
    },
    [sendAck]
  );

  useEffect(() => {
    if (!wsConnected) return;
    const reconnecting = socketWasConnected.current;
    socketWasConnected.current = true;
    if (reconnecting && loadedBoardOnce.current && !loadingBoard && session) {
      loadState(session.id, activePageId).catch((error: Error) => showToast(error.message));
    }
    // Refresh once for each connection restored by the socket.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wsConnected]);

  const handleSelect = useCallback(
    (ids: string[], box: BBox | null, openCtx: boolean) => {
      setSelectedIds(ids);
      setSelectionBox(box);
      setContextOpen(openCtx);
      setContextTurn(null);
      const sid = sessionRef.current?.id;
      if (sid) {
        api.patchSession(sid, { selectionIds: ids, selectionBox: box }).catch(() => {});
      }
    },
    []
  );

  const handleDeleteElement = useCallback(
    async (id: string) => {
      const curPage = activePageRef.current;
      const element = elementsRef.current.find((item) => item.id === id);
      if (!curPage || !element || element.locked || element.type === "pdf_page") return;
      try {
        await api.deleteElement(id, "student");
        markElementDeleted(curPage, id);
        pendingRenderEventIdsRef.current.delete(id);
        if (activePageRef.current === curPage) {
          setElements((prev) => prev.filter((e) => e.id !== id));
          setSelectedIds((prev) => prev.filter((sid) => sid !== id));
        }
      } catch (err: any) {
        showToast(`Lỗi xóa đối tượng: ${err.message}`);
      }
    },
    [markElementDeleted, showToast]
  );

  // Global keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing) return;
      const target = e.target;
      if (
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target instanceof HTMLSelectElement ||
        (target instanceof HTMLElement && (target.isContentEditable || target.closest("aside, dialog, [role=dialog], [role=combobox], .studio-select-menu, .studio-context-card")))
      ) {
        return;
      }
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === "z" && session) {
        e.preventDefault();
        void (e.shiftKey ? runRedo("student") : runUndo("student"));
        return;
      }
      if ((e.ctrlKey || e.metaKey) && k === "y" && session) {
        e.preventDefault();
        void runRedo("student");
        return;
      }
      if (e.key === "Escape") {
        handleSelect([], null, false);
        return;
      }
      if ((e.key === "Delete" || e.key === "Backspace") && selectedIds.length > 0) {
        e.preventDefault();
        const toDelete = [...selectedIds];
        Promise.all(toDelete.map((id) => handleDeleteElement(id))).then(() => handleSelect([], null, false));
        return;
      }
      const map: Record<string, ToolType> = {
        v: "select",
        l: "lasso",
        h: "pan",
        p: "pen",
        m: "marker",
        g: "highlighter",
        q: "question_pen",
        e: "eraser",
        k: "laser",
        r: "rect",
        o: "circle",
        n: "line",
        a: "arrow",
        t: "text",
        f: "formula",
        s: "sticky",
      };
      if (map[k] && !e.ctrlKey && !e.metaKey && !e.altKey) setTool(map[k]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [session, activePageId, selectedIds, handleDeleteElement, handleSelect, runRedo, runUndo]);

  const replayGroups = useMemo(() => {
    const groups: Array<{ key: string; author: string; label: string; endIndex: number; count: number }> = [];
    const seen = new Map<string, number>();
    events.forEach((ev, idx) => {
      const txKey = ev.transactionId || `ev_${ev.id ?? idx}`;
      if (seen.has(txKey)) {
        const gIdx = seen.get(txKey)!;
        groups[gIdx].endIndex = idx;
        groups[gIdx].count += 1;
      } else {
        seen.set(txKey, groups.length);
        groups.push({
          key: txKey,
          author: ev.author,
          label: `[${ev.author}] ${ev.eventType}`,
          endIndex: idx,
          count: 1,
        });
      }
    });
    return groups;
  }, [events]);

  // Replay timer (steps by transaction group)
  useEffect(() => {
    if (!replayPlaying || !replayOpen || replayGroups.length === 0) return;
    const t = window.setInterval(() => {
      setReplayIdx((cur) => {
        if (cur >= replayGroups.length - 1) {
          setReplayPlaying(false);
          return cur;
        }
        return cur + 1;
      });
    }, Math.max(160, 700 / replaySpeed));
    return () => window.clearInterval(t);
  }, [replayPlaying, replayOpen, replayGroups.length, replaySpeed]);

  const replayElements = useMemo(() => {
    if (!replayOpen) return elements;
    const clampedGroup = Math.min(replayIdx, Math.max(replayGroups.length - 1, 0));
    const endEventIdx = replayGroups[clampedGroup]?.endIndex ?? -1;
    const map = new Map<string, BoardElement>();
    const slice = endEventIdx >= 0 ? events.slice(0, endEventIdx + 1) : [];
    for (const ev of slice) {
      if (ev.pageId !== activePageId) continue;
      if (ev.eventType === "element_added" && ev.elementId) {
        map.set(ev.elementId, ev.payload as BoardElement);
      } else if (ev.eventType === "element_updated" && ev.elementId && map.has(ev.elementId)) {
        const cur = map.get(ev.elementId)!;
        map.set(ev.elementId, { ...cur, ...(ev.payload?.patch || {}) });
      } else if (ev.eventType === "element_deleted" && ev.elementId) {
        map.delete(ev.elementId);
      }
    }
    return Array.from(map.values());
  }, [replayOpen, replayIdx, replayGroups, events, activePageId, elements]);

  const handleAddElement = async (el: Partial<BoardElement>) => {
    try {
      let sid = session?.id;
      let pageId = activePageId;
      if (!sid) {
        if (el.type !== "text" && el.type !== "sticky") return;
        const board = await api.createSession("Bảng mới", "");
        sid = board.session.id;
        const page = await loadState(sid);
        if (!page) return;
        pageId = page.activePageId;
      }
      if (!pageId) return;
      const created = await api.createElement(sid, { ...el, pageId });
      if (activePageRef.current === created.pageId) {
        setElements((prev) => (prev.some((p) => p.id === created.id) ? prev : [...prev, created]));
      }
      return created;
    } catch (err: any) {
      showToast(`Lỗi thêm đối tượng: ${err.message}`);
    }
  };

  const handleUpdateElement = (id: string, patch: Partial<BoardElement>) => {
    setElements((prev) => prev.map((e) => (e.id === id ? { ...e, ...patch } : e)));
    api.patchElement(id, patch, "student").catch((err: Error) => showToast(`Lỗi cập nhật đối tượng: ${err.message}`));
  };

  const handleMoveElementPreview = (id: string, x: number, y: number) => {
    setElements((prev) => prev.map((e) => (e.id === id ? { ...e, x, y } : e)));
  };

  const handleMoveElementCommit = (id: string, x: number, y: number) => {
    api.patchElement(id, { x, y }, "student").catch((err: Error) => showToast(`Lỗi lưu vị trí: ${err.message}`));
  };

  const handleMovePointsPreview = (id: string, points: number[][]) => {
    setElements((prev) => prev.map((e) => (e.id === id ? { ...e, points } : e)));
  };

  const handleMovePointsCommit = (id: string, points: number[][]) => {
    api.patchElement(id, { points }, "student").catch((err: Error) => showToast(`Lỗi lưu vị trí nét vẽ: ${err.message}`));
  };

  const handleResizeElementPreview = (id: string, width: number, height: number) => {
    setElements((prev) => prev.map((e) => (e.id === id ? { ...e, width, height } : e)));
  };

  const handleResizeElementCommit = (id: string, width: number, height: number) => {
    api.patchElement(id, { width, height }, "student").catch((err: Error) => showToast(`Lỗi lưu kích thước: ${err.message}`));
  };

  const recordBoardPosition = () => {
    if (!session) return;
    const point: BoardNavigationPoint = {
      sessionId: session.id, pageId: activePageId, viewport, stepId: activeStepId,
      lecture, lectureSteps, selectedIds, selectionBox, tab: sidebarTab, panelOpen: rightOpen,
    };
    setNavigationHistory((history) => [...history.slice(-7), point]);
  };

  const openStepExplanation = (step: LectureStep) => {
    if (!rightOpen || sidebarTab !== "lecture" || activeStepId !== step.stepId) recordBoardPosition();
    setContextOpen(false);
    setActiveStepId(step.stepId);
    setRightOpen(true);
    setSidebarTab("lecture");
    if (lecture) void api.patchLectureState(lecture.id, { currentStepId: step.stepId }).catch(() => {});
    window.requestAnimationFrame(() => {
      document.getElementById("lecture-step-" + step.stepId)?.scrollIntoView({ block: "start", inline: "nearest" });
    });
  };

  const returnToBoardPosition = async () => {
    const point = navigationHistory[navigationHistory.length - 1];
    if (!point || point.sessionId !== session?.id) return;
    const operation = ++lectureNavigationId.current;
    setNavigationHistory((history) => history.slice(0, -1));
    try {
      const restored = point.pageId !== activePageId
        ? await loadState(point.sessionId, point.pageId, true)
        : null;
      if (operation !== lectureNavigationId.current || point.sessionId !== sessionRef.current?.id) return;
      const existingIds = new Set((restored?.elements ?? elementsRef.current).map((element) => element.id));
      handleSelect(point.selectedIds.filter((id) => existingIds.has(id)), point.selectionBox, false);
      handleViewportChange(point.viewport);
      if (restored) {
        setLecture(point.lecture);
        setLectureSteps(point.lectureSteps);
      }
      setActiveStepId(point.stepId);
      setSidebarTab(point.tab);
      setRightOpen(point.panelOpen);
      if (point.lecture && point.stepId) {
        void api.patchLectureState(point.lecture.id, { currentStepId: point.stepId }).catch(() => {});
      }
    } catch (error) {
      showToast((error as Error).message);
    }
  };

  const handleSelectLectureStep = async (step: LectureStep, replay = false) => {
    if (!session || !lecture) return;
    const operation = ++lectureNavigationId.current;
    const loadedGeneration = stateLoadId.current;
    lectureReplayTimers.current.forEach((timer) => window.clearTimeout(timer));
    lectureReplayTimers.current = [];
    recordBoardPosition();
    setActiveStepId(step.stepId);
    void api.patchLectureState(lecture.id, { currentStepId: step.stepId }).catch(() => {});
    const targetIds = [...new Set([...step.highlightIds, ...step.elementIds])];
    let targetElements = elements.filter((element) => !element.hidden && targetIds.includes(element.id));

    try {
      if (targetIds.length && !targetElements.length) {
        const found = await api.locateElements(session.id, targetIds);
        if (operation !== lectureNavigationId.current || loadedGeneration !== stateLoadId.current
          || sessionRef.current?.id !== session.id) return;
        const destination = targetIds.map((id) => found.locations[id]).find(Boolean);
        if (destination && destination !== activePageId) {
          const state = await loadState(session.id, destination, true);
          if (!state || operation !== lectureNavigationId.current || sessionRef.current?.id !== session.id) return;
          targetElements = state.elements.filter((element) => !element.hidden && targetIds.includes(element.id));
          setLecture(lecture);
          setLectureSteps(lectureSteps);
          setActiveStepId(step.stepId);
        }
      }

      if (!targetElements.length) {
        if (step.focusBBox && !targetIds.length && lecture.pageId === activePageId && followTeacher) focusBBox(step.focusBBox, 1.8);
        return;
      }
      if (followTeacher && canvasRef.current) {
        const boxes = targetElements.map(getElementBBox);
        const x = Math.min(...boxes.map((box) => box.x));
        const y = Math.min(...boxes.map((box) => box.y));
        const width = Math.max(...boxes.map((box) => box.x + box.width)) - x;
        const height = Math.max(...boxes.map((box) => box.y + box.height)) - y;
        setViewport(computeReadingViewport({ x, y, width, height }, canvasRef.current.clientWidth, canvasRef.current.clientHeight));
      }
      if (window.innerWidth < 900) setRightOpen(false);
      if (replay) {
        lectureReplayTimers.current = targetElements.map((element, index) =>
          window.setTimeout(() => emphasizeElements([element.id], 1500), index * 350)
        );
      } else {
        emphasizeElements(targetElements.map((element) => element.id), 1800);
      }
    } catch (error) {
      showToast((error as Error).message);
    }
  };

  const handleStartResize = (e: React.MouseEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = sidebarWidth;
    const onMove = (ev: MouseEvent) => {
      const delta = startX - ev.clientX;
      setSidebarWidth(Math.min(680, Math.max(290, startW + delta)));
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const handleRunSimAction = async (action: SimulationActionButton) => {
    if (!session || !action.target) return;
    const matches = (el: BoardElement) => el.type === "simulation" && (
      el.id === action.target || el.meta?.simKey === action.target || el.meta?.registryId === action.target || el.content.includes(action.target)
    );

    const applyAction = (targets: BoardElement[]) => {
      for (const element of targets) {
        const nativeKey = hasNativeWidget(element.meta?.simKey, element.content);
        const target = element.meta?.simKey || nativeKey || action.target;
        if (!nativeKey) {
          const frame = Array.from(document.querySelectorAll<HTMLIFrameElement>("iframe[data-sim-id]"))
            .find((item) => item.dataset.simId === element.id);
          frame?.contentWindow?.postMessage({ type: "wb_sim_action", target, params: action.params }, window.location.origin);
        }
        // Store by element ID so independent copies of a widget keep independent settings.
        setSimCommands((previous) => ({
          ...previous,
          [element.id]: { ...action.params, _target: target, _issuedAt: Date.now() },
        }));
      }
    };

    const visible = elements.filter(matches);
    if (visible.length) {
      applyAction(visible);
      showToast(`Đã áp dụng “${action.label}”`);
      return;
    }

    try {
      for (const page of pages) {
        if (page.id === activePageId) continue;
        const result = await api.getElements(session.id, page.id);
        if (sessionRef.current?.id !== session.id) return;
        const targets = result.elements.filter(matches);
        if (!targets.length) continue;
        await loadState(session.id, page.id, true);
        applyAction(targets);
        const first = targets[0];
        focusBBox({ x: first.x, y: first.y, width: first.width, height: first.height }, 1.05);
        showToast(`Đã áp dụng “${action.label}” trên ${page.title}`);
        return;
      }
      showToast("Không tìm thấy mô phỏng trong bài học.");
    } catch (error) {
      showToast(`Chưa mở được mô phỏng: ${(error as Error).message}`);
    }
  };

  const selectedElement = selectedIds.length === 1 ? elements.find((element) => element.id === selectedIds[0]) : undefined;
  const removeBoardBlock = (id: string) => {
    if (selectedElement?.id === id) handleSelect([], null, false);
    void handleDeleteElement(id);
  };
  const handleBoardSelect = (ids: string[], box: BBox | null, open: boolean, objectClick?: boolean) => {
    handleSelect(ids, box, open);
    if (!objectClick || ids.length !== 1) return;
    const related = findLectureLinks(lectureSteps, elements.filter((element) => element.id === ids[0]), activeStepId);
    const focus = related.filter((step) => step.highlightIds.includes(ids[0]));
    const target = related.length === 1 ? related[0] : focus.length === 1 ? focus[0] : undefined;
    if (target) openStepExplanation(target);
    else if (related.length) setContextOpen(true);
  };
  const folderTrail = useMemo(() => {
    const byId = new Map(folders.map((folder) => [folder.id, folder]));
    const names: string[] = [];
    let folderId = session?.folderId;
    const visited = new Set<string>();
    while (folderId && !visited.has(folderId)) {
      visited.add(folderId);
      const folder = byId.get(folderId);
      if (!folder) break;
      names.unshift(folder.name);
      folderId = folder.parentId;
    }
    return names.join(" / ");
  }, [folders, session?.folderId]);
  const contextBox = selectedElement && !selectionBox ? getElementBBox(selectedElement) : selectionBox;
  const selectedObjects = elements.filter((element) => selectedIds.includes(element.id) && !element.hidden);
  const links = findLectureLinks(lectureSteps, selectedObjects, activeStepId);
  const focusedLinks = links.filter((step) => step.highlightIds.some((id) => selectedIds.includes(id)));
  const primaryLink = links.length === 1 ? links[0] : focusedLinks.length === 1 ? focusedLinks[0] : undefined;
  const contextAnswer = contextTurn && chatMessages.find(
    (message) => message.role === "assistant" && message.requestId === contextTurn.requestId,
  );
  const contextWasCancelled = Boolean(contextTurn && chatMessages.some(
    (message) => message.requestId === contextTurn.requestId && message.status === "cancelled",
  ));
  const saveExplanation = contextTurn && contextAnswer?.status === "completed" && primaryLink
    ? { step: primaryLink, id: `inline_${contextAnswer.id}`, title: contextTurn.prompt.slice(0, 140), content: contextAnswer.content }
    : null;
  const contextKind: ContextKind = selectedObjects.some((element) => element.type === "graph")
    ? "graph"
    : selectedObjects.some((element) => element.type === "simulation")
      ? "simulation"
      : selectedObjects.some((element) => element.type === "image") || (selectionBox && pages.find((page) => page.id === activePageId)?.documentId)
        ? "document"
        : selectedElement?.type === "formula"
          ? "formula"
          : selectedObjects.some((element) => element.author === "student") ? "student" : "concept";

  const handleSendChat = async (
    prompt: string,
    extraContext?: Record<string, any>,
    reqId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
  ) => {
    if (!session || !activePageId || loadingBoard) return false;
    const selectedSim = elements.some((element) => element.type === "simulation" && selectedIds.includes(element.id));
    const liveSimStates = Object.fromEntries(elements
      .filter((element) => !element.hidden && simStates[element.id] && (!selectedSim || selectedIds.includes(element.id)))
      .map((element) => [element.id, simStates[element.id]]));
    const typeLabel = (t: string) =>
      t === "formula" ? "Công thức"
      : t === "sticky" ? "Ghi chú"
      : t === "graph" ? "Đồ thị"
      : t === "simulation" ? "Mô phỏng"
      : t === "text" ? "Văn bản"
      : t === "shape" ? "Hình khối"
      : "Phần tử bảng";
    const attachedElements = elements
      .filter((el) => selectedIds.includes(el.id))
      .slice(0, 4)
      .map((el) => ({
        id: el.id,
        type: el.type,
        label: String(el.meta?.title || typeLabel(el.type)),
        preview: el.mathSource ? `$${el.mathSource}$` : String(el.content || "").replace(/\s+/g, " ").trim().slice(0, 140),
      }));
    try {
      const result = await api.sendClassroomChat({
        sessionId: session.id,
        pageId: activePageId,
        prompt,
        requestId: reqId,
        context: {
          pageId: activePageId,
          clientId,
          selectedIds,
          selectionBox: contextBox,
          ...(attachedElements.length ? { attachedElements } : {}),
          currentStepId: activeStepId,
          lectureId: lecture?.id,
          lectureTitle: lecture?.title,
          ...(Object.keys(liveSimStates).length ? { activeSimStates: liveSimStates } : {}),
          ...(extraContext || {}),
        },
      });
      if (sessionRef.current?.id === session.id && result.userMessage) {
        const message = result.userMessage;
        setChatMessages((prev) => prev.some((item) => item.id === message.id) ? prev : [...prev, message]);
      }
      return true;
    } catch (err: any) {
      if (!extraContext?.inlineBoard) showToast(`Không gửi được tin nhắn: ${err.message}`);
      return false;
    }
  };

  const handleAsk = async (actionType: string, prompt: string) => {
    if (!session || !activePageId || loadingBoard || !contextBox) return;
    const requestId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    setContextTurn({ requestId, prompt, actionType });
    const linkedStep = primaryLink || links.find((step) => step.stepId === activeStepId);
    const previousStep = linkedStep ? lectureSteps[lectureSteps.indexOf(linkedStep) - 1] : undefined;
    if (!await handleSendChat(prompt, {
      actionType,
      inlineBoard: true,
      contextualFollowup: contextTurn?.prompt,
      ...(linkedStep ? { currentStepId: linkedStep.stepId, previousStepId: previousStep?.stepId } : {}),
    }, requestId)) {
      setContextTurn((current) => current?.requestId === requestId
        ? { ...current, error: "Chưa gửi được câu hỏi. Bạn có thể thử lại." }
        : current);
    }
  };

  const handleImportFiles = useCallback(async (files: FileList | File[] | null, options?: { pageRange?: string }) => {
    const list = files ? Array.from(files) : [];
    if (!list.length || !session) return;
    const pageAtImport = activePageId;
    let importedPage: string | undefined;
    for (const file of list) {
      showToast(`Đang nhập ${file.name}…`);
      try {
        const result = await api.importDocument(session.id, file, options);
        importedPage = result.pages?.[0]?.id ?? importedPage;
        if (result.truncated) {
          showToast(`Đã nhập ${result.importedPages}/${result.pageCount} trang từ ${file.name} (toàn bộ văn bản vẫn tìm được).`);
        } else {
          showToast(`Đã nhập ${file.name}`);
        }
      } catch (err: any) {
        showToast(`Lỗi nhập file: ${err.message}`);
      }
    }
    if (sessionRef.current?.id === session.id) {
      const page = activePageRef.current === pageAtImport ? importedPage || pageAtImport : activePageRef.current;
      await loadState(session.id, page, Boolean(importedPage && page === importedPage)).catch((error: Error) => showToast(error.message));
    }
  }, [activePageId, loadState, session, showToast]);

  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
        return;
      }
      const items = event.clipboardData?.items;
      if (!items?.length) return;
      const imageFiles: File[] = [];
      for (const item of Array.from(items)) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            const ext = blob.type.split("/")[1] || "png";
            imageFiles.push(new File([blob], `clipboard_${Date.now()}.${ext}`, { type: blob.type }));
          }
        }
      }
      if (imageFiles.length > 0) {
        event.preventDefault();
        void handleImportFiles(imageFiles);
      }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [handleImportFiles]);

  const downloadFile = (url: string, filename: string) => {
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
  };

  const handleExportPng = async () => {
    if (!session || !activePageId || !canvasRef.current) return;
    const { clientWidth: width, clientHeight: height } = canvasRef.current;
    try {
      const result = await api.captureBoardPng(session.id, activePageId, viewport, { width, height });
      downloadFile(result.url, "bang-trang.png");
      showToast("Đã tải ảnh PNG");
    } catch (error) {
      showToast(`Lỗi xuất PNG: ${(error as Error).message}`);
    }
  };

  const handleExportPdf = async (mode: "current" | "all" | "teacher_only") => {
    if (!session || !activePageId || exportingPdf) return;
    setExportingPdf("Đang xuất PDF bảng trắng…");
    try {
      const res = await api.exportPdf(session.id, activePageId, mode);
      downloadFile(res.url, res.filename);
      showToast(`Đã xuất ${res.filename}`);
    } catch (err: any) {
      showToast(`Lỗi xuất PDF: ${err.message}`);
    } finally {
      setExportingPdf(null);
    }
  };

  const handleExportJson = async () => {
    if (!session) return;
    try {
      const data = await api.exportJson(session.id);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${session.id}.json`;
      a.click();
      showToast("Đã tải file JSON sao lưu");
    } catch (err: any) {
      showToast(`Lỗi xuất JSON: ${err.message}`);
    }
  };

  const activePage = pages.find((p) => p.id === activePageId);
  const dark = session?.theme === "dark";
  const pendingCount = questions.filter((q) => q.status === "pending").length;
  const selectedElementsList = useMemo(
    () => elements.filter((e) => selectedIds.includes(e.id)),
    [elements, selectedIds]
  );
  const selectedLocked = selectedElementsList.length > 0 && selectedElementsList.every((e) => e.locked);

  // Bidirectional simulation bridge: receive live state & push current theme
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      const source = Array.from(document.querySelectorAll<HTMLIFrameElement>("iframe[data-sim-id]"))
        .find((frame) => frame.contentWindow === event.source);
      if (!source) return;
      const msg = event.data;
      if (!msg || typeof msg !== "object") return;
      if (msg.type === "wb_sim_ready" && msg.simId) {
        const srcWin = event.source as Window | null;
        srcWin?.postMessage({ type: "wb_sim_theme", theme: dark ? "dark" : "light" }, window.location.origin);
        const elementId = source.dataset.simId;
        if (msg.state && typeof msg.state === "object" && elementId) {
          setSimStates((prev) => ({ ...prev, [elementId]: { ...msg.state, simKey: String(msg.simId) } }));
        }
      } else if (msg.type === "wb_sim_state" && msg.simId && msg.state && typeof msg.state === "object") {
        setSimStates((prev) => ({ ...prev, [source.dataset.simId!]: { ...msg.state, simKey: String(msg.simId) } }));
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [dark]);

  useEffect(() => {
    document.querySelectorAll("iframe").forEach((frame) => {
      frame.contentWindow?.postMessage(
        { type: "wb_sim_theme", theme: dark ? "dark" : "light" },
        window.location.origin
      );
    });
  }, [dark]);

  const handleToggleSelectedLock = () => {
    if (!selectedElementsList.length) return;
    const nextLocked = !selectedLocked;
    selectedElementsList.forEach((el) => handleUpdateElement(el.id, { locked: nextLocked }));
    showToast(nextLocked ? "Đã khóa đối tượng" : "Đã mở khóa đối tượng");
  };

  const handleBringFront = () => {
    if (!selectedElementsList.length) return;
    const maxZ = elements.reduce((acc, el) => Math.max(acc, el.zIndex || 1), 1);
    selectedElementsList.forEach((el, i) => handleUpdateElement(el.id, { zIndex: maxZ + 1 + i }));
  };

  const handleSendBack = () => {
    if (!selectedElementsList.length) return;
    const minZ = elements.reduce((acc, el) => Math.min(acc, el.zIndex || 1), 1);
    selectedElementsList.forEach((el, i) => handleUpdateElement(el.id, { zIndex: Math.max(0, minZ - 1 - i) }));
  };

  return (
    <div className={`studio h-dvh w-full flex flex-col overflow-hidden ${dark ? "dark" : ""} ${captureMode ? "studio-capture" : ""}`}>
      <input
        ref={fileInputRef}
        type="file"
        className="hidden"
        accept=".pdf,.png,.jpg,.jpeg,.webp,.svg"
        multiple
        onChange={(event) => {
          void handleImportFiles(event.currentTarget.files);
          event.currentTarget.value = "";
        }}
      />

      {!captureMode && <TopBar
        session={session}
        pages={pages}
        activePageId={activePageId}
        wsConnected={wsConnected}
        agentStatus={agentStatus}
        agentBridgeSeenAt={agentBridgeSeenAt}
        pendingCount={pendingCount}
        dueReviewCount={dueReviewCount}
        followTeacher={followTeacher}
        rightOpen={rightOpen}
        onOpenDashboard={() => setDashboardOpen(true)}
        onOpenWrapup={() => setWrapupOpen(true)}
        onOpenSessions={() => setSessionsModalOpen(true)}
        onOpenHome={session ? () => {
          void loadState().catch((error: Error) => showToast(error.message));
        } : undefined}
        onNewSession={() => setNewSessionOpen(true)}
        onSelectPage={(pid) => {
          if (!session) return;
          loadState(session.id, pid, true).catch((error: Error) => showToast(error.message));
        }}
        onAddPage={async () => {
          if (!session) return;
          const pg = await api.addPage(session.id);
          await loadState(session.id, pg.id);
        }}
        onRenamePage={(page) => {
          setPageTitle(page.title);
          setPageActionError("");
          setPageAction({ page, kind: "rename" });
        }}
        onDeletePage={(page) => {
          setPageActionError("");
          setPageAction({ page, kind: "delete" });
        }}
        onChangeBg={async (bg: BackgroundType) => {
          if (!activePageId) return;
          const updated = await api.patchPage(activePageId, { background: bg });
          setPages((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
        }}
        onUndoStudent={() => void runUndo("student")}
        onRedoStudent={() => void runRedo("student")}
        onUndoAgent={() => void runUndo("agent", "Đã hoàn tác nhóm thao tác AI (giữ nguyên nét bạn vẽ)")}
        onToggleTheme={() => {
          if (!session) return;
          const next = dark ? "light" : "dark";
          setSession({ ...session, theme: next });
          if (color === "#0f172a" && next === "dark") setColor("#f8fafc");
          if (color === "#f8fafc" && next === "light") setColor("#0f172a");
          api.patchSession(session.id, { theme: next }).catch(() => {});
        }}
        onToggleFollowTeacher={() => setFollowTeacher((v) => !v)}
        onOpenImport={() => fileInputRef.current?.click()}
        onOpenExport={() => setExportOpen(true)}
        onToggleReplay={async () => {
          if (!session) return;
          if (!replayOpen) {
            const evRes = await api.getChanges(session.id, 500);
            setEvents(evRes.events);
            setReplayIdx(Math.max(evRes.events.length - 1, 0));
          }
          setReplayPlaying(false);
          setReplayOpen((v) => !v);
        }}
        onToggleRight={() => setRightOpen((v) => !v)}
        onOpenLLMSettings={() => setLlmSettingsOpen(true)}
      />}

      <div className="studio-workspace" aria-busy={loadingBoard} data-board-ready={loadingBoard ? undefined : activePageId || "empty"}>
        <main className="studio-paper-area" ref={paperRef}>
          {!captureMode && (
            <ToolbarLeft
              tool={tool}
              color={color}
              strokeWidth={strokeWidth}
              dashed={dashed}
              fillEnabled={fillEnabled}
              selectedCount={selectedIds.length}
              selectedLocked={selectedLocked}
              onSelectTool={setTool}
              onSelectColor={setColor}
              onChangeWidth={setStrokeWidth}
              onToggleDashed={() => setDashed((v) => !v)}
              onToggleFill={() => setFillEnabled((v) => !v)}
              onToggleLock={handleToggleSelectedLock}
              onBringFront={handleBringFront}
              onSendBack={handleSendBack}
            />
          )}
          <div className="studio-board-frame">
            {!captureMode && (
              <header className="studio-board-bar">
                <div className="studio-board-page">
                  <h1>{activePage?.title || "Bảng trắng"}</h1>
                  <p className="truncate" title={folderTrail || undefined}>
                    {tool === "question_pen" ? "Khoanh vùng bạn muốn hỏi" : selectedIds.length
                      ? `Đã chọn ${selectedIds.length} đối tượng` : folderTrail || boardToolName(tool)}
                  </p>
                </div>
                <div className="studio-board-actions">
                  {session && elements.some((el) => el.author === "agent" && !el.hidden && !el.locked) && (
                    <button type="button" className="studio-button" aria-label="Sắp xếp lại bảng"
                      title="Sắp xếp các khối AI trên trang này"
                      disabled={reflowing || Boolean(agentSnap?.activeRequestId &&
                        !["IDLE", "READY", "COMPLETED", "CANCELLED", "ERROR", "WAITING_FOR_STUDENT"].includes(agentSnap.status))}
                      onClick={() => void handleReflow()}>
                      {reflowing ? <Loader2 size={16} className="animate-spin" /> : <LayoutGrid size={16} />}
                      <span className="hidden xl:inline">Sắp xếp</span>
                    </button>
                  )}
                  {session && (
                    <button type="button" className="studio-icon" aria-label="Chèn sơ đồ Mermaid" title="Chèn sơ đồ Mermaid"
                      onClick={() => setMermaidOpen(true)}>
                      <GitBranch size={16} />
                    </button>
                  )}
                  <button type="button" className="studio-button" onClick={() => setQuickPlotOpen(true)}>
                    <ChartNoAxesCombined size={16} /> Đồ thị
                  </button>
                  <button type="button" className="studio-button" aria-label="Mở thư viện mô phỏng" onClick={() => { setSidebarTab("sim"); setRightOpen(true); }}>
                    <Activity size={16} /> Mô phỏng
                  </button>
                  <button type="button" className="studio-icon studio-board-chat" aria-label="Mở Hỏi AI" title="Mở Hỏi AI"
                      aria-pressed={rightOpen && sidebarTab === "chat"}
                      onClick={() => { setSidebarTab("chat"); setRightOpen(true); }}>
                    <MessageSquare size={16} />
                  </button>
                </div>
              </header>
            )}
            <div className="studio-canvas-wrap">
          <WhiteboardCanvas
            elements={captureMode && captureAuthorOnly ? replayElements.filter((el) => el.author === "agent" || el.author === "system") : replayElements}
            viewport={viewport}
            background={activePage?.background || "grid"}
            dark={dark}
            tool={tool}
            color={color}
            strokeWidth={strokeWidth}
            dashed={dashed}
            fillEnabled={fillEnabled}
            selectedIds={selectedIds}
            selectionBox={selectionBox}
            teacherPointer={teacherPointer}
            recentAgentIds={recentAgentIds}
            laserPoint={laserPoint}
            canvasRef={canvasRef}
            onChangeViewport={handleViewportChange}
            onAddElement={handleAddElement}
            onUpdateElement={handleUpdateElement}
            onMoveElementPreview={handleMoveElementPreview}
            onMoveElementCommit={handleMoveElementCommit}
            onMovePointsPreview={handleMovePointsPreview}
            onMovePointsCommit={handleMovePointsCommit}
            onResizeElementPreview={handleResizeElementPreview}
            onResizeElementCommit={handleResizeElementCommit}
            onDeleteElement={removeBoardBlock}
            onSelect={handleBoardSelect}
            onEditFormula={(el) => setFormulaModal({ open: true, x: el.x, y: el.y, editEl: el })}
            onLaserMove={(wx, wy) => setLaserPoint({ x: wx, y: wy })}
            onOpenFormulaAt={(wx, wy) => setFormulaModal({ open: true, x: wx, y: wy })}
            onDropFiles={(files) => handleImportFiles(files)}
            simCommands={simCommands}
            simStates={simStates}
            onSimStateChange={(simId, st) => setSimStates((prev) => ({ ...prev, [simId]: st }))}
            onElementRenderStatus={handleElementRenderStatus}
          />

          {!captureMode && !loadingBoard && !replayOpen && tool === "select" && selectedElement && contextBox &&
            selectedElement.type !== "simulation" && selectedElement.type !== "graph" &&
            (!contextOpen || (!selectedElement.locked && selectedElement.type !== "pdf_page")) && (
            <div className="studio-selected-actions"
              style={{
                left: `clamp(5px, ${viewport.x + (contextBox.x + contextBox.width) * viewport.zoom - 63}px, calc(100% - 68px))`,
                top: `clamp(5px, ${viewport.y + contextBox.y * viewport.zoom - 35}px, calc(100% - 37px))`,
              }}>
              {!contextOpen && (
                <button type="button" className="studio-icon" aria-label="Hỏi AI về khối này" title="Hỏi AI về khối này"
                  onClick={() => setContextOpen(true)}><MessageSquare size={15} /></button>
              )}
              {!selectedElement.locked && selectedElement.type !== "pdf_page" && (
                <button type="button" className="studio-icon studio-remove-block" aria-label="Xóa khối này" title="Xóa khối này"
                  onClick={() => removeBoardBlock(selectedElement.id)}><X size={16} /></button>
              )}
            </div>
          )}

          {!captureMode && !loadingBoard && !replayOpen && session && activePageId &&
            elements.length === 0 && !selectionBox && tool === "select" && (
            <div className="studio-board-start">
              {!rightOpen && <form className="studio-board-start-content" onSubmit={(event) => {
                event.preventDefault();
                const prompt = boardPrompt.trim();
                if (!prompt) return;
                setSidebarTab("chat");
                setRightOpen(true);
                void handleSendChat(prompt, { startLearning: true }).then((sent) => { if (sent) setBoardPrompt(""); });
              }}>
                <label htmlFor="board-first-prompt">Hôm nay bạn muốn tìm hiểu điều gì?</label>
                <div className="studio-board-start-input">
                  <input id="board-first-prompt" value={boardPrompt} onChange={(event) => setBoardPrompt(event.target.value)}
                    placeholder="Ví dụ: Đạo hàm là gì?" />
                  <button type="submit" className="studio-button studio-primary" aria-label="Gửi câu hỏi" disabled={!boardPrompt.trim()}>
                    <Send size={17} />
                  </button>
                </div>
                <div className="studio-board-start-actions">
                  <button type="button" className="studio-button" onClick={() => fileInputRef.current?.click()}>
                    <Paperclip size={15} /> Thêm ảnh hoặc PDF
                  </button>
                  <button type="button" className="studio-button" onClick={() => setTool("pen")}>
                    <Pen size={15} /> Vẽ lên bảng
                  </button>
                </div>
              </form>}
            </div>
          )}

          {!captureMode && !rightOpen && navigationHistory.length > 0 && (
            <button type="button" className="studio-button studio-board-back" onClick={() => void returnToBoardPosition()}>
              Quay lại
            </button>
          )}

          {!captureMode && !loadingBoard && !replayOpen && contextOpen && contextBox && (
            <ContextToolbar
              key={`${activePageId}:${selectedIds.join(",")}:${selectionBox?.x}:${selectionBox?.y}`}
              box={contextBox}
              viewport={viewport}
              selectedCount={selectedIds.length}
              kind={contextKind}
              explanations={links.map((step) => ({ id: step.stepId, title: step.title, primary: step.stepId === primaryLink?.stepId }))}
              turn={contextTurn ? { ...contextTurn, answer: contextAnswer || undefined, cancelled: contextWasCancelled } : undefined}
              onAsk={handleAsk}
              explanationSaved={Boolean(saveExplanation?.step.explanations.some((block) => block.id === saveExplanation.id))}
              onSaveExplanation={saveExplanation ? () => {
                const { step, id, title, content } = saveExplanation;
                void api.addLectureExplanation(step.lectureId, step.stepId, { id, title, content })
                  .then((updated) => {
                    if (lectureRef.current?.id === updated.lectureId) {
                      setLectureSteps((previous) => previous.map((item) => item.id === updated.id ? updated : item));
                    }
                  })
                  .catch((error: Error) => showToast(error.message));
              } : undefined}
              onCancel={() => {
                if (!session || !contextTurn) return;
                void api.cancelClassroomTask(session.id, contextTurn.requestId)
                  .then((result) => { if (!result.ok && result.message) showToast(result.message); })
                  .catch((error: Error) => showToast(error.message));
              }}
              onOpenExplanation={(id) => {
                const step = links.find((candidate) => candidate.stepId === id);
                if (step) openStepExplanation(step);
              }}
              onOpenChat={() => {
                setContextOpen(false);
                setSidebarTab("chat");
                setRightOpen(true);
              }}
              onClose={() => setContextOpen(false)}
            />
          )}

          {!captureMode && !loadingBoard && !replayOpen && activePrompt && (
            <StudentPromptBanner
              prompt={activePrompt}
              dark={dark}
              onFocusElements={focusElementIds}
              onRespond={handlePromptRespond}
            />
          )}

          {!captureMode && !session && !loadingBoard && tool !== "text" && tool !== "sticky" && (
            <div className="studio-board-start">
              <div className="studio-board-start-content">
                <h2 className="text-lg font-semibold">Bảng trống</h2>
                <div className="studio-board-start-actions">
                  <button type="button" className="studio-button studio-primary" onClick={() => {
                    setNewSessionFolderId(null);
                    setNewSessionOpen(true);
                  }}>Tạo bài học</button>
                  <button type="button" className="studio-button" onClick={async () => {
                    if (loadingBoard) return;
                    setLoadingBoard(true);
                    try {
                      const created = await api.createSession("Bảng mới", "");
                      await loadState(created.session.id);
                    } catch (error) {
                      setLoadingBoard(false);
                      showToast((error as Error).message);
                    }
                  }}>Mở bảng để vẽ</button>
                </div>
              </div>
            </div>
          )}
            </div>
          </div>
        </main>

        {rightOpen && (
          <div aria-hidden="true" onClick={() => setRightOpen(false)} className="studio-panel-scrim" />
        )}
        <RightPanel
            open={rightOpen}
            tab={sidebarTab}
            onTabChange={(tab) => {
              setSidebarTab(tab);
              if (tab !== "chat") setContextOpen(false);
            }}
            onClose={() => {
              setRightOpen(false);
              document.getElementById("classroom-sidebar-toggle")?.focus();
            }}
            renderChat={(visible) => (
              <ChatSidebar
                key={session?.id}
                messages={contextOpen && contextTurn
                  ? chatMessages.filter((message) => message.requestId !== contextTurn.requestId)
                  : chatMessages}
                agent={agentSnap}
                ready={Boolean(session && activePageId && !loadingBoard)}
                visible={visible}
                selectionSummary={
                  selectedIds.length
                    ? (() => {
                        const first = elements.find((e) => selectedIds.includes(e.id));
                        if (!first) return `Đã chọn ${selectedIds.length} đối tượng trên bảng`;
                        const raw = (first.mathSource || first.meta?.title || first.content || "").replace(/\s+/g, " ").trim();
                        const snip = raw ? `: ${raw.slice(0, 48)}${raw.length > 48 ? "…" : ""}` : "";
                        return selectedIds.length === 1 ? `Đính kèm${snip}` : `Đính kèm ${selectedIds.length} phần tử${snip}`;
                      })()
                    : selectionBox ? "Đính kèm vùng khoanh trên bảng" : null
                }
                onSend={handleSendChat}
                onOpenLLMSettings={() => setLlmSettingsOpen(true)}
                onFocusElement={(elId) => {
                  const target = elements.find((e) => e.id === elId);
                  if (!target) return;
                  handleSelect([target.id], null, false);
                  focusBBox({ x: target.x, y: target.y, width: Math.max(target.width, 160), height: Math.max(target.height, 80) }, 1.5);
                }}
                onCancel={async () => {
                  if (!session) return;
                  try {
                    const result = await api.cancelClassroomTask(session.id);
                    if (!result.ok) showToast(result.message || "Không có phản hồi đang chạy.");
                  } catch (error) {
                    showToast(`Không dừng được phản hồi: ${(error as Error).message}`);
                  }
                }}
                onClearSelection={() => handleSelect([], null, false)}
                onImport={() => fileInputRef.current?.click()}
                onNewChat={async () => {
                  if (!session || !window.confirm("Tạo chat mới và xóa lịch sử chat của bài học này?")) return false;
                  try {
                    await api.clearClassroomMessages(session.id);
                    if (sessionRef.current?.id === session.id) setChatMessages([]);
                    showToast("Đã tạo cuộc trò chuyện mới");
                    return true;
                  } catch (error) {
                    showToast(`Không tạo được chat mới: ${(error as Error).message}`);
                    return false;
                  }
                }}
              />
            )}
            width={sidebarWidth}
            sessionId={session?.id || null}
            documents={documents}
            exercises={exercises}
            lecture={lecture}
            lectureSteps={lectureSteps}
            activeStepId={activeStepId}
            newStepBadge={newStepBadge}
            dark={dark}
            onStartResize={handleStartResize}
            onClearNewBadge={() => setNewStepBadge(0)}
            onSelectStep={handleSelectLectureStep}
            onReturnToBoard={navigationHistory.length ? () => void returnToBoardPosition() : undefined}
            onChangeReadingMode={(mode) => {
              if (!lecture) return;
              setLecture({ ...lecture, readingMode: mode });
              api.patchLectureState(lecture.id, { readingMode: mode }).catch(() => {});
            }}
            onUpdateStep={async (stepId, patch) => {
              if (!lecture) return;
              const updated = await api.patchLectureStep(lecture.id, stepId, patch as any);
              setLectureSteps((prev) => prev.map((s) => (s.stepId === updated.stepId ? updated : s)));
            }}
            onAskFromText={async (stepId, selectedText, actionType) => {
              if (!lecture) return;
              setRightOpen(true);
              setSidebarTab("chat");
              try {
                const result = await api.sendLectureSelection(lecture.id, {
                  stepId,
                  text: selectedText,
                  actionType,
                  enqueue: true,
                });
                await handleSendChat(`Giải thích đoạn sau trong bài giảng: "${selectedText}"`, {
                  highlightedText: selectedText, currentStepId: stepId, actionType, questionId: result.question?.id,
                });
              } catch (error) {
                showToast(`Không gửi được đoạn đã chọn: ${(error as Error).message}`);
              }
            }}
            onRunSimAction={handleRunSimAction}
            onSaveLectureScroll={(scrollY) => {
              if (!lecture) return;
              api.patchLectureState(lecture.id, { scrollY }).catch(() => {});
            }}
            onExportLecture={async (format) => {
              if (!lecture || (format === "pdf" && exportingPdf)) return;
              if (format === "pdf") {
                setExportingPdf("Đang xuất PDF bài giảng…");
              }
              try {
                const res = await api.exportLecture(lecture.id, format);
                downloadFile(res.url, res.filename);
                showToast(`Đã xuất bài giảng ${format.toUpperCase()}: ${res.filename}`);
              } catch (err: any) {
                showToast(`Lỗi xuất bài giảng: ${err.message}`);
              } finally {
                if (format === "pdf") {
                  setExportingPdf(null);
                }
              }
            }}
            onCopyToast={showToast}
            onOpenWrapup={() => setWrapupOpen(true)}
            onGenerateLecture={() => {
              if (!session) return;
              setRightOpen(true);
              setSidebarTab("chat");
              void handleSendChat(`Hãy dạy mình về "${session.title}".`, { subject: session.subject });
            }}
            onEmbedSimulation={async (title, url, simKey, initialState, registryId) => {
              if (!canvasRef.current) return false;
              const width = 780;
              const height = 520;
              const x = (canvasRef.current.clientWidth / 2 - viewport.x) / viewport.zoom - width / 2;
              const y = (canvasRef.current.clientHeight / 2 - viewport.y) / viewport.zoom - height / 2;
              const box = placeBoardWidget(elements, { x, y, width, height });
              const created = await handleAddElement({
                type: "simulation",
                author: "system",
                ...box,
                content: url,
                meta: { title, simKey, registryId, ...(initialState ? { simParams: initialState } : {}) },
              });
              if (!created) return false;
              if (window.innerWidth < 900) setRightOpen(false);
              focusBBox(box, 1);
              showToast(`Đã chèn mô phỏng: ${title}`);
              return true;
            }}
            onOpenImport={() => fileInputRef.current?.click()}
            onSelectPage={(pid) => {
              if (!session) return;
              loadState(session.id, pid, true).then(() => {
                if (window.innerWidth < 900) setRightOpen(false);
              }).catch((error: Error) => showToast(error.message));
            }}
            onSubmitExercise={async (exerciseId, answer, method) => {
              const res = await api.submitExercise(exerciseId, answer, method);
              if (res.exercise) {
                setExercises((prev) => prev.map((e) => (e.id === res.exercise.id ? res.exercise : e)));
              }
            }}
            onRequestExercises={(difficulty) => {
              setRightOpen(true);
              setSidebarTab("chat");
              void handleSendChat(
                `Cho mình ${difficulty} để luyện chủ đề đang học.`,
                { actionType: "practice", topic: lecture?.title || session?.title }
              );
            }}
            onAskExerciseHelp={(ex, action) => {
              setSidebarTab("chat");
              setRightOpen(true);
              const request = action === "similar" ? "Cho mình một bài tương tự."
                : action === "hint" ? "Cho mình một gợi ý tiếp theo, đừng cho đáp án."
                  : "Cho mình xem lời giải từng bước, có thể minh họa trên bảng khi hữu ích.";
              const attempt = action !== "similar" && ex.studentAnswer ? `\nĐáp án của mình: ${ex.studentAnswer}` : "";
              const method = action !== "similar" && ex.studentMethod ? `\nCách làm của mình: ${ex.studentMethod}` : "";
              void handleSendChat(`${request}\nBài tập: ${ex.promptMd}${attempt}${method}`, {
                actionType: action === "similar" ? "practice" : action === "solution" ? "solve_problem" : "hint",
              });
            }}
        />
      </div>

      {replayOpen && (
        <ReplayBar
          total={replayGroups.length}
          index={Math.min(replayIdx, Math.max(replayGroups.length - 1, 0))}
          playing={replayPlaying}
          speed={replaySpeed}
          dark={dark}
          label={
            replayGroups[replayIdx]
              ? `${replayGroups[replayIdx].label}${replayGroups[replayIdx].count > 1 ? ` (${replayGroups[replayIdx].count})` : ""}`
              : ""
          }
          onTogglePlay={() => setReplayPlaying((v) => !v)}
          onPrev={() => setReplayIdx((i) => Math.max(0, i - 1))}
          onNext={() => setReplayIdx((i) => Math.min(Math.max(replayGroups.length - 1, 0), i + 1))}
          onSeek={(i) => setReplayIdx(i)}
          onSpeed={setReplaySpeed}
          onClose={() => {
            setReplayOpen(false);
            setReplayPlaying(false);
          }}
        />
      )}

      <FormulaModal
        open={formulaModal.open}
        dark={dark}
        initialValue={formulaModal.editEl?.mathSource || ""}
        onConfirm={async (latex) => {
          if (formulaModal.editEl) {
            handleUpdateElement(formulaModal.editEl.id, { content: latex, mathSource: latex });
          } else {
            await handleAddElement({
              type: "formula",
              author: "student",
              x: formulaModal.x,
              y: formulaModal.y,
              width: 240,
              height: 60,
              content: latex,
              mathSource: latex,
              style: { strokeColor: color, fillColor: "transparent", strokeWidth: 1.5, opacity: 1, fontSize: 20 },
            });
          }
        }}
        onClose={() => setFormulaModal((prev) => ({ ...prev, open: false, editEl: undefined }))}
      />

      <NewSessionModal
        open={newSessionOpen}
        onCreate={async (title, subject, options) => {
          const organizeLesson = Boolean(options.prompt && !newSessionFolderId && !subject);
          const res = await api.createSession(title, subject, newSessionFolderId, options.prompt || undefined);
          setNewSessionFolderId(null);
          let targetPageId: string | undefined = res.pages?.[0]?.id;
          let importedAttachment: string | undefined;
          let importedImage: BoardElement | undefined;
          if (options.attachmentFile) {
            showToast(`Đang nhập ${options.attachmentFile.name}…`);
            try {
              const imp = await api.importDocument(res.session.id, options.attachmentFile, {
                pageRange: options.pageRange,
              });
              targetPageId = imp.pages?.[0]?.id ?? targetPageId;
              importedAttachment = options.attachmentFile.name;
              importedImage = imp.element;
              if (imp.truncated) {
                showToast(`Đã nhập ${imp.importedPages}/${imp.pageCount} trang từ ${options.attachmentFile.name}.`);
              }
            } catch (err: any) {
              showToast(`Lỗi nhập tệp đính kèm: ${err.message}`);
            }
          }
          await loadState(res.session.id, targetPageId, true);
          if (options.prompt) {
            setRightOpen(true);
            setSidebarTab("chat");
            const sendAutoTeach = async () => {
              try {
                await api.sendClassroomChat({
                  sessionId: res.session.id,
                  pageId: targetPageId,
                  prompt: options.prompt,
                  attachments: importedAttachment ? [{ filename: importedAttachment }] : undefined,
                  requestId: `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
                  context: {
                    pageId: targetPageId, clientId, subject: res.session.subject, topic: title, startLearning: true,
                    lessonWorkspace: true, organizeLesson, automaticTitle: !options.customTitle,
                    ...(importedImage ? { selectedIds: [importedImage.id], selectionBox: getElementBBox(importedImage) } : {}),
                    educationalLevel: options.level || undefined,
                    additionalRequirements: options.goal || undefined,
                  },
                });
              } catch (err: any) {
                showToast(`Không tự động gọi AI được: ${err.message}`, {
                  label: "Thử lại",
                  onClick: () => { void sendAutoTeach(); },
                });
              }
            };
            await sendAutoTeach();
          }
        }}
        onClose={() => {
          setNewSessionFolderId(null);
          setNewSessionOpen(false);
        }}
      />

      <FolderTreeModal
        open={sessionsModalOpen}
        dark={dark}
        folders={folders}
        sessions={sessions}
        activeSessionId={session?.id || ""}
        onSelectSession={(id) => loadState(id).catch((error: Error) => showToast(error.message))}
        onCreateSession={(folderId) => {
          setNewSessionFolderId(folderId);
          setNewSessionOpen(true);
        }}
        onDeleteSession={async (id) => {
          const res = await api.deleteSession(id);
          showToast("Đã xóa bài học");
          if (id === session?.id) {
            await loadState(res.fallbackSessionId || undefined);
          } else {
            setSessions((prev) => prev.filter((s) => s.id !== id));
          }
        }}
        onClearChat={async (id) => {
          await api.clearClassroomMessages(id);
          if (id === session?.id) setChatMessages([]);
          showToast("Đã xóa lịch sử chat");
        }}
        onMoveSession={async (sessionId, targetFolderId) => {
          const updated = await api.patchSession(sessionId, { folderId: targetFolderId });
          setSessions((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
          if (session?.id === updated.id) setSession(updated);
          showToast("Đã di chuyển bài học");
        }}
        onCreateFolder={async (name, parentId, color) => {
          const f = await api.createFolder(name, parentId, color);
          setFolders((prev) => [...prev, f]);
          showToast(`Đã tạo thư mục "${name}"`);
        }}
        onRenameFolder={async (folderId, name) => {
          const f = await api.patchFolder(folderId, { name });
          setFolders((prev) => prev.map((item) => (item.id === f.id ? f : item)));
        }}
        onMoveFolder={async (folderId, targetParentId) => {
          try {
            const f = await api.patchFolder(folderId, { parentId: targetParentId });
            setFolders((prev) => prev.map((item) => (item.id === f.id ? f : item)));
            showToast("Đã di chuyển thư mục");
          } catch (err: any) {
            showToast(`Không thể di chuyển: ${err.message}`);
          }
        }}
        onDeleteFolder={async (folderId) => {
          await api.deleteFolder(folderId);
          const [fRes, sList] = await Promise.all([api.listFolders(), api.listSessions()]);
          setFolders(fRes.folders || []);
          setSessions(sList);
          showToast("Đã xóa thư mục (nội dung chuyển lên cấp cha)");
        }}
        onClose={() => setSessionsModalOpen(false)}
      />

      <ExportModal
        open={exportOpen}
        dark={dark}
        onExportPng={handleExportPng}
        onExportPdf={handleExportPdf}
        onExportJson={handleExportJson}
        onClose={() => setExportOpen(false)}
      />

      {visualPlaceholder && (
        <div
          className={`fixed top-16 left-16 z-30 rounded-xl border border-dashed border-blue-500 px-4 py-3 text-xs shadow-lg animate-pulse ${
            dark ? "bg-slate-900/90 text-blue-300" : "bg-blue-50/95 text-blue-700"
          }`}
        >
          {visualPlaceholder.label}
        </div>
      )}

      {pageAction && pageAction.page.sessionId === session?.id && (
        <Modal open onClose={() => { if (!pageActionBusy) setPageAction(null); }}
          title={pageAction.kind === "delete" ? "Xóa trang?" : "Đổi tên trang"}
          footer={
            <>
              <Button disabled={pageActionBusy} data-autofocus={pageAction.kind === "delete" ? "" : undefined} onClick={() => setPageAction(null)}>Hủy</Button>
              <Button type="submit" form="studio-page-action"
                variant={pageAction.kind === "delete" ? "danger" : "primary"}
                disabled={pageActionBusy || (pageAction.kind === "rename" && !pageTitle.trim())}>
                {pageAction.kind === "delete" ? "Xóa trang" : "Lưu tên"}
              </Button>
            </>
          }>
          <form id="studio-page-action" onSubmit={async (event) => {
            event.preventDefault();
            if (pageActionBusy) return;
            const { page, kind } = pageAction;
            setPageActionBusy(true);
            setPageActionError("");
            try {
              if (kind === "delete") {
                const result = await api.deletePage(page.sessionId, page.id);
                if (sessionRef.current?.id === page.sessionId) {
                  handlePageDeleted(page.sessionId, page.id, result.fallbackPageId);
                  showToast("Đã xóa trang");
                }
              } else {
                const title = pageTitle.trim();
                if (!title) return;
                const updated = await api.patchPage(page.id, { title });
                setPages((previous) => previous.map((p) => p.id === updated.id ? updated : p));
              }
              setPageAction(null);
            } catch (error) {
              setPageActionError((error as Error).message);
            } finally {
              setPageActionBusy(false);
            }
          }}>
            {pageAction.kind === "delete" ? (
              <p>{pageAction.fromAgent ? "AI đề nghị xóa" : "Bạn đang xóa"} <strong>{pageAction.page.title}</strong> cùng nội dung trên trang. Thao tác này không thể hoàn tác.</p>
            ) : (
              <Input data-autofocus aria-label="Tên trang" value={pageTitle} onChange={(event) => setPageTitle(event.target.value)} />
            )}
            {pageActionError && <p role="alert" className="mt-3 text-sm text-red-600 dark:text-red-400">{pageActionError}</p>}
          </form>
        </Modal>
      )}

      {exportingPdf && (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-5 right-5 z-[300] flex items-center gap-2.5 rounded-xl border border-blue-200 bg-white/95 px-4 py-2.5 text-sm font-medium text-slate-800 shadow-lg backdrop-blur dark:border-blue-800 dark:bg-slate-900/95 dark:text-slate-100"
        >
          <Loader2 size={16} className="animate-spin text-blue-600 dark:text-blue-400" />
          <span>{exportingPdf}</span>
        </div>
      )}

      {(printOpen || captureLectureMode) && session && (printMode.kind === "board" || lecture) && (
        <Suspense fallback={null}>
          <PrintView
            open={printOpen || captureLectureMode}
            raw={captureLectureMode}
            sessionId={session.id}
            sessionTitle={session.title}
            sessionSubject={session.subject}
            pages={pages}
            lecture={lecture}
            steps={lectureSteps}
            mode={captureLectureMode ? { kind: "lecture" } : printMode}
            onClose={() => setPrintOpen(false)}
          />
        </Suspense>
      )}

      {mermaidOpen && (
        <Suspense fallback={null}>
          <MermaidModal onClose={() => setMermaidOpen(false)} onAdd={async (title, source) => {
            const width = 620;
            const height = 340;
            const dims = canvasRef.current;
            const x = ((dims?.clientWidth ?? width) / 2 - viewport.x) / viewport.zoom - width / 2;
            const y = ((dims?.clientHeight ?? height) / 2 - viewport.y) / viewport.zoom - height / 2;
            const box = placeBoardWidget(elements, { x, y, width, height });
            const created = await handleAddElement({
              type: "graph", author: "student", ...box, content: source,
              meta: { title, mermaid: source },
            });
            if (created && box.y !== y) focusBBox(box, 1);
            return Boolean(created);
          }} />
        </Suspense>
      )}

      {quickPlotOpen && (
        <Suspense fallback={<div role="status" className="fixed inset-0 z-50 grid place-items-center bg-black/25 text-white">Đang tải đồ thị…</div>}>
          <QuickPlotModal
            open={quickPlotOpen}
            dark={dark}
            onInsert={async (spec) => {
              await handleAddElement({
                type: "graph",
                author: "student",
                x: 110,
                y: 90,
                width: 640,
                height: 380,
                content: "",
                meta: { title: spec.title, plot: spec },
              });
              showToast(`Đã chèn đồ thị "${spec.title}"`);
            }}
            onClose={() => setQuickPlotOpen(false)}
          />
        </Suspense>
      )}

      <LLMSettingsModal
        open={llmSettingsOpen}
        onClose={() => {
          setLlmSettingsOpen(false);
          const url = new URL(window.location.href);
          if (url.searchParams.get("settings") === "ai") {
            url.searchParams.delete("settings");
            window.history.replaceState(window.history.state, "", url);
          }
        }}
        onSaved={(cfg) => {
          showToast(
            cfg.provider === "openai_compat"
              ? `Đã chuyển AI sang ${cfg.model} (${cfg.baseUrl})`
              : "Đã chuyển AI sang Antigravity CLI (agy)"
          );
          if (session) {
            api.getClassroomMessages(session.id).then((r) => setAgentSnap(r.agent || null)).catch(() => {});
          }
        }}
      />

      <LearningDashboardModal
        open={dashboardOpen}
        dark={dark}
        onClose={() => setDashboardOpen(false)}
        onOpenSession={(sid) => {
          loadState(sid).catch((error: Error) => showToast(error.message));
        }}
        onStartReview={(subj, topic) => {
          setRightOpen(true);
          setSidebarTab("chat");
          void handleSendChat(
            `Ôn tập nhanh chủ đề "${topic}" (${subj}) theo phương pháp Active Recall: hãy hỏi mình 2 câu ngắn và tạo 1 bài tập kiểm chứng trong tab Luyện tập.`
          );
        }}
        onNewSession={() => setNewSessionOpen(true)}
      />

      <SessionWrapupModal
        open={wrapupOpen}
        dark={dark}
        sessionId={session?.id || null}
        sessionTitle={session?.title || "Buổi học"}
        sessionSubject={session?.subject || "Toán học"}
        onClose={() => setWrapupOpen(false)}
        onCompleted={() => {
          api
            .getLearningDashboard()
            .then((r) => setDueReviewCount(r.stats.dueReviewCount || 0))
            .catch(() => {});
          showToast("Đã tổng kết buổi học và cập nhật lịch ôn tập!");
        }}
      />

      <AnimatePresence>
        {toast && (
          <motion.div
            key="wb-toast"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8 }}
            transition={{ duration: 0.18 }}
            role="status"
            className="studio-toast fixed left-1/2 w-max max-w-[calc(100%-2rem)] z-50 px-3.5 py-2 rounded-lg bg-slate-900 text-white text-xs shadow-xl border border-slate-700 flex items-center gap-3"
          >
            <span>{toast}</span>
            {toastAction && (
              <button
                type="button"
                onClick={() => {
                  const fn = toastAction.onClick;
                  setToast(null);
                  setToastAction(null);
                  fn();
                }}
                className="px-2 py-0.5 rounded bg-blue-600 hover:bg-blue-500 text-white font-semibold shrink-0"
              >
                {toastAction.label}
              </button>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
