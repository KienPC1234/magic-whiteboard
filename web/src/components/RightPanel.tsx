import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  BookOpen,
  ClipboardCheck,
  FileText,
  MessageSquare,
  PanelBottomClose,
  PanelBottomOpen,
  Search,
  X,
} from "lucide-react";
import { api } from "../api";
import type { LectureInfo, LectureStep, SimulationActionButton } from "../types";
import { LectureSidebar } from "./LectureSidebar";
import { PracticePanel, type ExerciseItem, type ExerciseSubmitOptions } from "./PracticePanel";
import { SimulationLibrary, type EmbedSimulation } from "./SimulationLibrary";

export type SidebarTab = "lecture" | "chat" | "practice" | "sim" | "docs";

interface RightPanelProps {
  open: boolean;
  tab: SidebarTab;
  renderChat: (visible: boolean) => React.ReactNode;
  onTabChange: (tab: SidebarTab) => void;
  onClose: () => void;
  width: number;
  sessionId: string | null;
  documents: Array<{ id: string; filename: string; pageCount: number; createdAt: string }>;
  exercises: ExerciseItem[];
  lecture: LectureInfo | null;
  lectureSteps: LectureStep[];
  activeStepId: string | null;
  newStepBadge: number;
  dark: boolean;
  onStartResize: (e: React.MouseEvent) => void;
  onClearNewBadge: () => void;
  onSelectStep: (step: LectureStep, replay?: boolean) => void;
  onReturnToBoard?: () => void;
  onChangeReadingMode: (mode: "step" | "all") => void;
  onUpdateStep: (stepId: string, patch: Partial<LectureStep>) => void;
  onAskFromText: (stepId: string, selectedText: string, actionType: string) => void;
  onRunSimAction: (action: SimulationActionButton) => void;
  onSaveLectureScroll: (scrollY: number) => void;
  onExportLecture: (format: "pdf" | "html" | "markdown") => void;
  onCopyToast: (msg: string) => void;
  onGenerateLecture?: () => void;
  onOpenWrapup?: () => void;
  onEmbedSimulation: EmbedSimulation;
  onOpenImport: () => void;
  onSelectPage: (pageId: string) => void;
  onSubmitExercise: (exerciseId: string, answer: string, method: string, options?: ExerciseSubmitOptions) => Promise<void>;
  onRequestExercises: (difficulty: string) => void;
  onAskExerciseHelp: (ex: ExerciseItem, action: "hint" | "solution" | "similar") => void;
}

export const RightPanel: React.FC<RightPanelProps> = ({
  width,
  open,
  tab,
  renderChat,
  onTabChange,
  onClose,
  sessionId,
  documents,
  exercises,
  lecture,
  lectureSteps,
  activeStepId,
  newStepBadge,
  dark,
  onStartResize,
  onClearNewBadge,
  onSelectStep,
  onReturnToBoard,
  onChangeReadingMode,
  onUpdateStep,
  onAskFromText,
  onRunSimAction,
  onSaveLectureScroll,
  onExportLecture,
  onCopyToast,
  onGenerateLecture,
  onOpenWrapup,
  onEmbedSimulation,
  onOpenImport,
  onSelectPage,
  onSubmitExercise,
  onRequestExercises,
  onAskExerciseHelp,
}) => {
  const panelRef = useRef<HTMLElement>(null);
  const [splitChat, setSplitChat] = useState(false);
  const [docQuery, setDocQuery] = useState("");
  const [docResults, setDocResults] = useState<
    Array<{
      documentId: string;
      filename: string;
      pageCount: number;
      matches: Array<{ pageNumber: number; pageId: string | null; snippet: string }>;
    }>
  >([]);
  const [docSearching, setDocSearching] = useState(false);

  useEffect(() => {
    if (open) panelRef.current?.querySelector<HTMLButtonElement>('.studio-panel-nav [aria-pressed="true"]')?.focus({ preventScroll: true });
  }, [open]);

  useEffect(() => {
    if (tab !== "docs" || !sessionId) return;
    let active = true;
    setDocSearching(true);
    const timer = window.setTimeout(() => {
      api
        .searchDocuments(sessionId, docQuery)
        .then((res) => {
          if (active) setDocResults(res.results || []);
        })
        .catch(() => {})
        .finally(() => {
          if (active) setDocSearching(false);
        });
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [tab, sessionId, docQuery, documents.length]);

  const tabBtn = (id: SidebarTab, label: string, icon: React.ReactNode, badge?: number) => (
    <button onClick={() => onTabChange(id)} aria-pressed={tab === id} type="button">
      {icon}
      <span>{label}</span>
      {badge !== undefined && badge > 0 && (
        <span className="studio-panel-count" aria-label={`${badge} mục`}>{badge > 9 ? "9+" : badge}</span>
      )}
    </button>
  );

  const pendingExerciseCount = exercises.filter((e) => e.verdict !== "correct").length;
  const showDockedChat = splitChat && tab !== "chat";

  return (
    <aside
      id="classroom-sidebar"
      ref={panelRef}
      aria-label="Công cụ học tập"
      hidden={!open}
      onKeyDown={(event) => {
        if (event.key === "Escape" && !event.defaultPrevented && !(event.target as HTMLElement).closest("dialog[open]")) {
          onClose();
        }
      }}
      style={{ "--sidebar-width": `${width}px` } as React.CSSProperties}
      className="studio-panel"
    >
      <div
        onMouseDown={onStartResize}
        title="Kéo để thay đổi chiều rộng sidebar"
        className="hidden min-[900px]:block absolute left-0 top-0 bottom-0 w-1.5 -ml-0.5 cursor-col-resize hover:bg-blue-500/40 z-30"
      />

      <nav className="studio-panel-nav" aria-label="Nội dung bài học">
        {tabBtn("lecture", "Bài giảng", <BookOpen size={17} />, newStepBadge)}
        {tabBtn("chat", "Hỏi AI", <MessageSquare size={17} />)}
        {tabBtn("practice", "Luyện tập", <ClipboardCheck size={17} />, pendingExerciseCount)}
        {tabBtn("sim", "Mô phỏng", <Activity size={17} />)}
        {tabBtn("docs", "Tài liệu", <FileText size={17} />)}
        <button className="studio-panel-close" type="button" aria-label="Về bảng" title="Về bảng" onClick={onClose}>
          <X size={18} />
        </button>
      </nav>

      <div className="flex-1 min-h-0 flex flex-col">
        <div hidden={tab === "chat"} className="studio-panel-content">
          <SimulationLibrary visible={open && tab === "sim"} dark={dark} onEmbed={onEmbedSimulation} />

          {tab === "lecture" && (
            <div className="flex-1 min-h-0 flex flex-col">
              {onReturnToBoard && (
                <button type="button" className="studio-button m-2 self-start" onClick={onReturnToBoard}>Quay lại</button>
              )}
              <LectureSidebar
                lecture={lecture}
                steps={lectureSteps}
                activeStepId={activeStepId}
                dark={dark}
                newStepBadge={newStepBadge}
                onClearNewBadge={onClearNewBadge}
                onSelectStep={onSelectStep}
                onChangeMode={onChangeReadingMode}
                onUpdateStep={onUpdateStep}
                onAskFromText={onAskFromText}
                onRunSimAction={onRunSimAction}
                onSaveScroll={onSaveLectureScroll}
                onExportLecture={onExportLecture}
                onCopyToast={onCopyToast}
                onGenerateLecture={onGenerateLecture}
                onOpenWrapup={onOpenWrapup}
              />
            </div>
          )}

          {tab === "practice" && (
            <PracticePanel
              exercises={exercises}
              onSubmitAnswer={onSubmitExercise}
              onRequestExercises={onRequestExercises}
              onAskHelp={onAskExerciseHelp}
              onOpenWrapup={onOpenWrapup}
            />
          )}

          {tab === "docs" && (
            <div className="min-h-0 flex-1 overflow-y-auto p-3 space-y-2.5 text-xs">
              <button
                type="button"
                onClick={onOpenImport}
                className="studio-button w-full"
              >
                Nhập PDF hoặc ảnh
              </button>

              {documents.length > 0 && (
                <label className="studio-search">
                  <Search size={14} aria-hidden="true" />
                  <input
                    value={docQuery}
                    onChange={(e) => setDocQuery(e.target.value)}
                    placeholder="Tìm nội dung trong PDF..."
                    type="search"
                  />
                </label>
              )}

              {documents.length === 0 ? (
                <p className="opacity-60 text-center py-6">Chưa có tài liệu nào trong phiên này.</p>
              ) : docSearching && docResults.length === 0 ? (
                <p className="opacity-60 text-center py-4">Đang tìm kiếm...</p>
              ) : docResults.length === 0 ? (
                <p className="opacity-60 text-center py-4">Không tìm thấy nội dung phù hợp trong tài liệu.</p>
              ) : (
                docResults.map((d) => (
                  <div
                    key={d.documentId}
                    className={`p-2.5 rounded-lg border space-y-1.5 ${
                      dark ? "bg-slate-800/60 border-slate-700" : "bg-slate-50 border-slate-200"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold truncate">{d.filename}</span>
                      <span className="opacity-60 text-[10px] shrink-0">{d.pageCount} trang</span>
                    </div>
                    <div className="space-y-1">
                      {d.matches.slice(0, 10).map((m) => (
                        <button
                          key={`${d.documentId}-${m.pageNumber}`}
                          type="button"
                          disabled={!m.pageId}
                          onClick={() => m.pageId && onSelectPage(m.pageId)}
                          className={`w-full text-left px-2 py-1 rounded text-[11px] transition ${
                            dark ? "hover:bg-slate-700/70" : "hover:bg-blue-50"
                          } disabled:opacity-50`}
                        >
                          <span className="font-medium text-blue-600 dark:text-blue-400 mr-1.5">Tr.{m.pageNumber}</span>
                          <span className="opacity-80 line-clamp-1">{m.snippet || "(Trang hình ảnh)"}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

        </div>

        {tab !== "chat" && (
          <button type="button" className="studio-dock-toggle" onClick={() => setSplitChat((value) => !value)}
            aria-pressed={splitChat}>
            {splitChat ? <PanelBottomClose size={16} /> : <PanelBottomOpen size={16} />}
            {splitChat ? "Thu gọn chat" : "Ghim Hỏi AI"}
          </button>
        )}
        <div hidden={tab !== "chat" && !showDockedChat}
          className={`studio-panel-chat${showDockedChat ? " studio-panel-chat-docked" : ""}`}>
          {renderChat(open && (tab === "chat" || showDockedChat))}
        </div>
      </div>
    </aside>
  );
};
