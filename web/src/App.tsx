import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { ContextToolbar } from "./components/ContextToolbar";
import { FloatingChat, type AgentSnapshot, type ChatMessage } from "./components/FloatingChat";
import { ExportModal, FormulaModal, NewSessionModal } from "./components/Modals";
import { ReplayBar } from "./components/ReplayBar";
import { RightPanel } from "./components/RightPanel";
import { ToolbarLeft } from "./components/ToolbarLeft";
import { TopBar } from "./components/TopBar";
import { WhiteboardCanvas } from "./components/WhiteboardCanvas";
import { useBoardSocket } from "./hooks/useBoardSocket";
import { computeFocusViewport } from "./utils/geometry";
import type {
  BBox,
  BackgroundType,
  BoardElement,
  BoardEvent,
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

const VIEWPORT_SAVE_DEBOUNCE_MS = 300;

export default function App() {
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [pages, setPages] = useState<PageInfo[]>([]);
  const [activePageId, setActivePageId] = useState<string>("");
  const [elements, setElements] = useState<BoardElement[]>([]);
  const [questions, setQuestions] = useState<QuestionRecord[]>([]);
  const [documents, setDocuments] = useState<Array<{ id: string; filename: string; pageCount: number; createdAt: string }>>([]);
  const [events, setEvents] = useState<BoardEvent[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [agentSnap, setAgentSnap] = useState<AgentSnapshot | null>(null);
  const [lastUserPrompt, setLastUserPrompt] = useState<string>("");
  const [visualPlaceholder, setVisualPlaceholder] = useState<{ elementId?: string; label: string; bbox?: BBox } | null>(null);
  const [lecture, setLecture] = useState<LectureInfo | null>(null);
  const [lectureSteps, setLectureSteps] = useState<LectureStep[]>([]);
  const [activeStepId, setActiveStepId] = useState<string | null>(null);
  const [newStepBadge, setNewStepBadge] = useState(0);
  const [sidebarWidth, setSidebarWidth] = useState<number>(() =>
    Math.round(Math.min(460, Math.max(310, window.innerWidth * 0.28)))
  );

  const [wsConnected, setWsConnected] = useState(false);
  const [agentStatus, setAgentStatus] = useState("idle");
  const [agentBridgeSeenAt, setAgentBridgeSeenAt] = useState<string | null | undefined>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [tool, setTool] = useState<ToolType>("pen");
  const [color, setColor] = useState("#0f172a");
  const [strokeWidth, setStrokeWidth] = useState(2.5);
  const [viewport, setViewport] = useState<Viewport>({ x: 0, y: 0, zoom: 1 });
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [selectionBox, setSelectionBox] = useState<BBox | null>(null);
  const [contextAnchor, setContextAnchor] = useState<{ x: number; y: number } | null>(null);
  const [followTeacher, setFollowTeacher] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [teacherPointer, setTeacherPointer] = useState<TeacherPointer | null>(null);
  const [laserPoint, setLaserPoint] = useState<{ x: number; y: number } | null>(null);

  const [formulaModal, setFormulaModal] = useState<{ open: boolean; x: number; y: number; editEl?: BoardElement }>({
    open: false,
    x: 160,
    y: 160,
  });
  const [newSessionOpen, setNewSessionOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);

  const [replayOpen, setReplayOpen] = useState(false);
  const [replayIdx, setReplayIdx] = useState(0);
  const [replayPlaying, setReplayPlaying] = useState(false);
  const [replaySpeed, setReplaySpeed] = useState(1);

  const canvasRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const activePageRef = useRef(activePageId);
  const sessionRef = useRef(session);
  const followRef = useRef(followTeacher);
  const viewportSaveTimer = useRef<number | undefined>(undefined);
  const laserClearTimer = useRef<number | undefined>(undefined);
  const toastTimer = useRef<number | undefined>(undefined);

  activePageRef.current = activePageId;
  sessionRef.current = session;
  followRef.current = followTeacher;

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 2800);
  }, []);

  useEffect(() => {
    return () => {
      if (viewportSaveTimer.current) window.clearTimeout(viewportSaveTimer.current);
      if (laserClearTimer.current) window.clearTimeout(laserClearTimer.current);
      if (toastTimer.current) window.clearTimeout(toastTimer.current);
    };
  }, []);

  const loadState = useCallback(async (sid?: string, pid?: string) => {
    const [sessList, st] = await Promise.all([api.listSessions(), api.getState(sid, pid)]);
    setSessions(sessList);
    setSession(st.session);
    setPages(st.pages);
    setActivePageId(st.activePageId);
    setElements(st.elements);
    setQuestions(st.questions);
    setDocuments(st.documents);
    setViewport(st.session.viewport || { x: 0, y: 0, zoom: 1 });
    setAgentStatus(st.agentStatus || "idle");
    setAgentBridgeSeenAt(st.agentBridgeSeenAt);
    const [evRes, lecRes, chatRes] = await Promise.all([
      api.getChanges(st.session.id, 300),
      api.getActiveLecture(st.session.id, st.activePageId),
      api.getClassroomMessages(st.session.id),
    ]);
    setEvents(evRes.events);
    setLecture(lecRes.lecture);
    setLectureSteps(lecRes.steps);
    setActiveStepId(lecRes.lecture?.currentStepId || lecRes.steps[0]?.stepId || null);
    setNewStepBadge(0);
    setChatMessages(chatRes.messages || []);
    setAgentSnap(chatRes.agent || null);
  }, []);

  useEffect(() => {
    loadState().catch((err: Error) => showToast(`Lỗi tải bảng: ${err.message}`));
  }, [loadState, showToast]);

  const handleViewportChange = useCallback((vp: Viewport) => {
    setViewport(vp);
    const sid = sessionRef.current?.id;
    if (!sid) return;
    if (viewportSaveTimer.current) window.clearTimeout(viewportSaveTimer.current);
    viewportSaveTimer.current = window.setTimeout(() => {
      api.patchSession(sid, { viewport: vp }).catch(() => {});
    }, VIEWPORT_SAVE_DEBOUNCE_MS);
  }, []);

  const focusBBox = useCallback((bbox: BBox, maxZoom = 1.8) => {
    if (!canvasRef.current) return;
    const vp = computeFocusViewport(bbox, canvasRef.current.clientWidth, canvasRef.current.clientHeight, maxZoom);
    setViewport(vp);
  }, []);

  const handleWSMessage = useCallback(
    (msg: { type: string; [key: string]: any }) => {
      const curPage = activePageRef.current;
      switch (msg.type) {
        case "element_added":
          if (msg.element?.pageId === curPage) {
            setElements((prev) => (prev.some((e) => e.id === msg.element.id) ? prev : [...prev, msg.element]));
          }
          break;
        case "element_updated":
          if (msg.element?.pageId === curPage) {
            setElements((prev) => prev.map((e) => (e.id === msg.element.id ? msg.element : e)));
          }
          break;
        case "element_deleted":
          if (msg.pageId === curPage) {
            setElements((prev) => prev.filter((e) => e.id !== msg.id));
            setSelectedIds((prev) => prev.filter((id) => id !== msg.id));
          }
          break;
        case "page_elements_replaced":
          if (msg.pageId === curPage) {
            setElements(msg.elements || []);
          }
          break;
        case "question_created":
          setQuestions((prev) => [msg.question, ...prev.filter((q) => q.id !== msg.question.id)]);
          break;
        case "question_updated":
          setQuestions((prev) => prev.map((q) => (q.id === msg.question.id ? msg.question : q)));
          break;
        case "page_created":
          setPages((prev) => (prev.some((p) => p.id === msg.page.id) ? prev : [...prev, msg.page]));
          if (msg.activate && sessionRef.current) {
            loadState(sessionRef.current.id, msg.page.id).catch(() => {});
          }
          break;
        case "page_updated":
          setPages((prev) => prev.map((p) => (p.id === msg.page.id ? msg.page : p)));
          break;
        case "document_imported":
          if (sessionRef.current) {
            loadState(sessionRef.current.id).catch(() => {});
            showToast("Đã nhập tài liệu lên bảng");
          }
          break;
        case "teacher_pointer":
          setTeacherPointer(msg.pointer);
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
          setLecture(msg.lecture);
          setLectureSteps([]);
          setActiveStepId(null);
          setNewStepBadge(0);
          break;
        case "lecture_state_updated":
          setLecture(msg.lecture);
          break;
        case "lecture_step_added":
          setLectureSteps((prev) => (prev.some((s) => s.stepId === msg.step.stepId) ? prev : [...prev, msg.step]));
          setNewStepBadge((n) => n + 1);
          showToast(`AI vừa thêm bước giảng mới: ${msg.step.title}`);
          break;
        case "lecture_step_updated":
          setLectureSteps((prev) => prev.map((s) => (s.stepId === msg.step.stepId ? msg.step : s)));
          break;
        case "classroom_status":
          if (msg.agent) setAgentSnap(msg.agent);
          break;
        case "chat_message":
          if (msg.message) {
            setChatMessages((prev) => (prev.some((m) => m.id === msg.message.id) ? prev : [...prev, msg.message]));
          }
          break;
        case "chat_delta":
          setChatMessages((prev) =>
            prev.map((m) => (m.id === msg.messageId ? { ...m, content: msg.content, status: "streaming" } : m))
          );
          break;
        case "chat_done":
          if (msg.message) {
            setChatMessages((prev) => prev.map((m) => (m.id === msg.message.id ? msg.message : m)));
          }
          break;
        case "chat_cancelled":
          setChatMessages((prev) => prev.map((m) => (m.id === msg.messageId ? { ...m, status: "cancelled" } : m)));
          break;
        case "chat_error":
          setChatMessages((prev) =>
            prev.map((m) => (m.id === msg.messageId ? { ...m, status: "error", error: msg.error } : m))
          );
          break;
        case "visual_placeholder":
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
            focusBBox(msg.bbox, 2.0);
          }
          break;
        default:
          break;
      }
    },
    [focusBBox, loadState, showToast]
  );

  useBoardSocket(handleWSMessage, setWsConnected);

  const handleSelect = useCallback(
    (ids: string[], box: BBox | null, openCtx: boolean, anchor?: { x: number; y: number }) => {
      setSelectedIds(ids);
      setSelectionBox(box);
      setContextAnchor(openCtx && anchor ? anchor : null);
      const sid = sessionRef.current?.id;
      if (sid) {
        api.patchSession(sid, { selectionIds: ids, selectionBox: box }).catch(() => {});
      }
      if (ids.length > 0 && lectureSteps.length > 0) {
        const matchedStep = lectureSteps.find(
          (st) =>
            st.elementIds.some((eid) => ids.includes(eid)) ||
            st.highlightIds.some((hid) => ids.includes(hid))
        );
        if (matchedStep) {
          setActiveStepId(matchedStep.stepId);
          document.getElementById(`lecture-step-${matchedStep.stepId}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      }
    },
    [lectureSteps]
  );

  const handleDeleteElement = useCallback(
    async (id: string) => {
      setElements((prev) => prev.filter((e) => e.id !== id));
      setSelectedIds((prev) => prev.filter((sid) => sid !== id));
      try {
        await api.deleteElement(id, "student");
      } catch (err: any) {
        showToast(`Lỗi xóa đối tượng: ${err.message}`);
      }
    },
    [showToast]
  );

  // Global keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target;
      if (
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target instanceof HTMLSelectElement ||
        (target instanceof HTMLElement && target.isContentEditable)
      ) {
        return;
      }
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === "z" && session) {
        e.preventDefault();
        api.undo(session.id, "student", activePageId).catch(() => {});
        return;
      }
      if ((e.ctrlKey || e.metaKey) && k === "y" && session) {
        e.preventDefault();
        api.redo(session.id, "student", activePageId).catch(() => {});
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
  }, [session, activePageId, selectedIds, handleDeleteElement, handleSelect]);

  // Replay timer
  useEffect(() => {
    if (!replayPlaying || !replayOpen || events.length === 0) return;
    const t = window.setInterval(() => {
      setReplayIdx((cur) => {
        if (cur >= events.length - 1) {
          setReplayPlaying(false);
          return cur;
        }
        return cur + 1;
      });
    }, Math.max(120, 650 / replaySpeed));
    return () => window.clearInterval(t);
  }, [replayPlaying, replayOpen, events.length, replaySpeed]);

  const replayElements = useMemo(() => {
    if (!replayOpen) return elements;
    const map = new Map<string, BoardElement>();
    const slice = events.slice(0, replayIdx + 1);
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
  }, [replayOpen, replayIdx, events, activePageId, elements]);

  const handleAddElement = async (el: Partial<BoardElement>) => {
    if (!session || !activePageId) return;
    try {
      const created = await api.createElement(session.id, { ...el, pageId: activePageId });
      setElements((prev) => (prev.some((p) => p.id === created.id) ? prev : [...prev, created]));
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

  const handleSelectLectureStep = (step: LectureStep, replay = false) => {
    setActiveStepId(step.stepId);
    if (lecture) {
      api.patchLectureState(lecture.id, { currentStepId: step.stepId }).catch(() => {});
    }
    const targetIds = step.highlightIds.length ? step.highlightIds : step.elementIds;
    if (targetIds.length) {
      setSelectedIds(targetIds);
    }
    if (followTeacher && step.focusBBox) {
      focusBBox(step.focusBBox, 1.8);
    }
    if (replay) {
      showToast(`Đang xem lại bước: ${step.title}`);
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

  const handleRunSimAction = (action: SimulationActionButton) => {
    const frames = document.querySelectorAll("iframe");
    frames.forEach((frame) => {
      frame.contentWindow?.postMessage(
        { type: "wb_sim_action", target: action.target, params: action.params },
        window.location.origin
      );
    });
    showToast(`Đã gửi lệnh mô phỏng: ${action.label}`);
  };

  const handleSendChat = async (prompt: string) => {
    if (!session || !activePageId) return;
    setLastUserPrompt(prompt);
    const reqId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    try {
      await api.sendClassroomChat({
        sessionId: session.id,
        pageId: activePageId,
        prompt,
        requestId: reqId,
        context: {
          pageId: activePageId,
          selectedIds,
          selectionBox,
          currentStepId: activeStepId,
          lectureTitle: lecture?.title,
        },
      });
    } catch (err: any) {
      showToast(`Không gửi được tin nhắn: ${err.message}`);
    }
  };

  const handleAsk = async (actionType: string, prompt: string) => {
    if (!session || !activePageId) return;
    const related = elements.filter((e) => selectedIds.includes(e.id));
    try {
      await api.createQuestion(session.id, {
        prompt,
        actionType,
        pageId: activePageId,
        elementIds: selectedIds,
        bbox: selectionBox,
        contextText: related.map((e) => e.mathSource || e.content).filter(Boolean).join("\n"),
        mathSources: related.map((e) => e.mathSource).filter(Boolean) as string[],
      });
      setContextAnchor(null);
      await handleSendChat(prompt);
    } catch (err: any) {
      showToast(`Lỗi gửi câu hỏi: ${err.message}`);
    }
  };

  const handleImportFiles = async (files: FileList | null) => {
    if (!files?.length || !session) return;
    for (const file of Array.from(files)) {
      try {
        await api.importDocument(session.id, file);
        showToast(`Đã nhập ${file.name}`);
      } catch (err: any) {
        showToast(`Lỗi nhập file: ${err.message}`);
      }
    }
    await loadState(session.id);
  };

  const handleExportPdf = async (mode: "current" | "all" | "teacher_only") => {
    if (!session || !activePageId) return;
    try {
      const res = await api.exportPdf(session.id, activePageId, mode);
      window.open(res.url, "_blank");
      showToast(`Đã xuất ${res.filename}`);
    } catch (err: any) {
      showToast(`Lỗi xuất PDF: ${err.message}`);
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

  return (
    <div className={`h-screen w-screen flex flex-col overflow-hidden ${dark ? "dark bg-slate-900 text-slate-100" : "bg-slate-50 text-slate-900"}`}>
      <input
        ref={fileInputRef}
        type="file"
        className="hidden"
        accept=".pdf,.png,.jpg,.jpeg,.webp,.svg"
        multiple
        onChange={(e) => handleImportFiles(e.target.files)}
      />

      <TopBar
        session={session}
        sessions={sessions}
        pages={pages}
        activePageId={activePageId}
        wsConnected={wsConnected}
        agentStatus={agentStatus}
        agentBridgeSeenAt={agentBridgeSeenAt}
        pendingCount={pendingCount}
        followTeacher={followTeacher}
        rightOpen={rightOpen}
        onSelectSession={(id) => loadState(id)}
        onNewSession={() => setNewSessionOpen(true)}
        onSelectPage={(pid) => {
          setActivePageId(pid);
          if (session) {
            api.patchSession(session.id, { activePageId: pid }).catch(() => {});
            loadState(session.id, pid).catch(() => {});
          }
        }}
        onAddPage={async () => {
          if (!session) return;
          const pg = await api.addPage(session.id);
          await loadState(session.id, pg.id);
        }}
        onChangeBg={async (bg: BackgroundType) => {
          if (!activePageId) return;
          const updated = await api.patchPage(activePageId, { background: bg });
          setPages((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
        }}
        onUndoStudent={() => session && api.undo(session.id, "student", activePageId).then((r) => !r.ok && showToast(r.message || ""))}
        onRedoStudent={() => session && api.redo(session.id, "student", activePageId).then((r) => !r.ok && showToast(r.message || ""))}
        onUndoAgent={() => session && api.undo(session.id, "agent", activePageId).then((r) => showToast(r.ok ? "Đã hoàn tác nhóm thao tác AI (giữ nguyên nét bạn vẽ)" : (r.message || "")))}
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
      />

      <div className="flex flex-1 min-h-0 relative">
        <ToolbarLeft
          tool={tool}
          color={color}
          strokeWidth={strokeWidth}
          dark={dark}
          onSelectTool={setTool}
          onSelectColor={setColor}
          onChangeWidth={setStrokeWidth}
        />

        <WhiteboardCanvas
          elements={replayElements}
          viewport={viewport}
          background={activePage?.background || "grid"}
          dark={dark}
          tool={tool}
          color={color}
          strokeWidth={strokeWidth}
          selectedIds={selectedIds}
          selectionBox={selectionBox}
          teacherPointer={teacherPointer}
          laserPoint={laserPoint}
          canvasRef={canvasRef}
          onChangeViewport={handleViewportChange}
          onAddElement={handleAddElement}
          onUpdateElement={handleUpdateElement}
          onMoveElementPreview={handleMoveElementPreview}
          onMoveElementCommit={handleMoveElementCommit}
          onDeleteElement={handleDeleteElement}
          onSelect={handleSelect}
          onEditFormula={(el) => setFormulaModal({ open: true, x: el.x, y: el.y, editEl: el })}
          onLaserMove={(wx, wy) => setLaserPoint({ x: wx, y: wy })}
          onOpenFormulaAt={(wx, wy) => setFormulaModal({ open: true, x: wx, y: wy })}
          onDropFiles={(files) => handleImportFiles(files)}
        />

        {rightOpen && (
          <RightPanel
            width={sidebarWidth}
            questions={questions}
            documents={documents}
            events={events}
            lecture={lecture}
            lectureSteps={lectureSteps}
            activeStepId={activeStepId}
            newStepBadge={newStepBadge}
            dark={dark}
            onStartResize={handleStartResize}
            onClearNewBadge={() => setNewStepBadge(0)}
            onSelectStep={handleSelectLectureStep}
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
              await api.sendLectureSelection(lecture.id, {
                stepId,
                text: selectedText,
                actionType,
                enqueue: true,
              });
              await handleSendChat(`[${actionType}] Giải thích giúp mình đoạn trong Lecture Script (bước ${stepId}): "${selectedText}"`);
            }}
            onRunSimAction={handleRunSimAction}
            onSaveLectureScroll={(scrollY) => {
              if (!lecture) return;
              api.patchLectureState(lecture.id, { scrollY }).catch(() => {});
            }}
            onExportLecture={async (format) => {
              if (!lecture) return;
              const res = await api.exportLecture(lecture.id, format);
              window.open(res.url, "_blank");
              showToast(`Đã xuất bài giảng ${format.toUpperCase()}: ${res.filename}`);
            }}
            onCopyToast={showToast}
            onSubmitGeneralQuestion={(prompt) => handleAsk("ask", prompt)}
            onEmbedSimulation={async (title, url, simKey) => {
              await handleAddElement({
                type: "simulation",
                author: "system",
                x: 120,
                y: 90,
                width: 780,
                height: 520,
                content: url,
                meta: { title, simKey },
              });
              showToast(`Đã chèn mô phỏng: ${title}`);
            }}
            onOpenImport={() => fileInputRef.current?.click()}
          />
        )}
      </div>

      {contextAnchor && (
        <ContextToolbar
          screenX={contextAnchor.x}
          screenY={contextAnchor.y}
          selectedCount={selectedIds.length}
          dark={dark}
          onAsk={handleAsk}
          onDelete={async () => {
            for (const id of selectedIds) await handleDeleteElement(id);
            handleSelect([], null, false);
          }}
          onClose={() => setContextAnchor(null)}
        />
      )}

      {replayOpen && (
        <ReplayBar
          total={events.length}
          index={replayIdx}
          playing={replayPlaying}
          speed={replaySpeed}
          dark={dark}
          label={events[replayIdx] ? `[${events[replayIdx].author}] ${events[replayIdx].eventType}` : ""}
          onTogglePlay={() => setReplayPlaying((v) => !v)}
          onPrev={() => setReplayIdx((i) => Math.max(0, i - 1))}
          onNext={() => setReplayIdx((i) => Math.min(Math.max(events.length - 1, 0), i + 1))}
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
        dark={dark}
        onCreate={async (title, subject) => {
          const res = await api.createSession(title, subject);
          await loadState(res.session.id);
        }}
        onClose={() => setNewSessionOpen(false)}
      />

      <ExportModal
        open={exportOpen}
        dark={dark}
        onExportPng={() => {
          showToast("Mẹo: dùng 'Xuất PDF' để giữ vector sắc nét, hoặc CLI: uv run python tools/board.py screenshot");
        }}
        onExportPdf={handleExportPdf}
        onExportJson={handleExportJson}
        onClose={() => setExportOpen(false)}
      />

      {!replayOpen && (
        <FloatingChat
          messages={chatMessages}
          agent={agentSnap}
          selectionSummary={selectedIds.length > 0 ? `Đang đính kèm ${selectedIds.length} đối tượng trên bảng` : null}
          dark={dark}
          rightInset={rightOpen ? sidebarWidth : 0}
          onSend={handleSendChat}
          onCancel={() => session && api.cancelClassroomTask(session.id).catch(() => {})}
          onClearSelection={() => handleSelect([], null, false)}
          onRetryLast={() => lastUserPrompt && handleSendChat(lastUserPrompt)}
          onAttachFile={() => fileInputRef.current?.click()}
        />
      )}

      {visualPlaceholder && (
        <div
          className={`fixed top-16 left-16 z-30 rounded-xl border border-dashed border-blue-500 px-4 py-3 text-xs shadow-lg animate-pulse ${
            dark ? "bg-slate-900/90 text-blue-300" : "bg-blue-50/95 text-blue-700"
          }`}
        >
          {visualPlaceholder.label}
        </div>
      )}

      {toast && (
        <div className="fixed bottom-4 right-4 z-50 px-3.5 py-2 rounded-lg bg-slate-900 text-white text-xs shadow-lg border border-slate-700">
          {toast}
        </div>
      )}
    </div>
  );
}
