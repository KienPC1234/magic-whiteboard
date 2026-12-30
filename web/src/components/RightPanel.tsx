import React, { useEffect, useState } from "react";
import {
  Activity,
  BookOpen,
  ClipboardCheck,
  FileText,
  MessageSquare,
  PanelBottomClose,
  PanelBottomOpen,
  Search,
} from "lucide-react";
import { api } from "../api";
import type { LectureInfo, LectureStep, SimulationActionButton } from "../types";
import { LectureSidebar } from "./LectureSidebar";
import { PracticePanel, type ExerciseItem } from "./PracticePanel";
import { SimulationLibrary, type EmbedSimulation } from "./SimulationLibrary";

export type SidebarTab = "lecture" | "chat" | "practice" | "sim" | "docs";

interface RightPanelProps {
  open: boolean;
  tab: SidebarTab;
  chat: React.ReactNode;
  onTabChange: (tab: SidebarTab) => void;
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
  onSubmitExercise: (exerciseId: string, answer: string) => Promise<void>;
  onRequestExercises: (difficulty: string) => void;
  onAskExerciseHelp: (ex: ExerciseItem) => void;
}

export const RightPanel: React.FC<RightPanelProps> = ({
  width,
  open,
  tab,
  chat,
  onTabChange,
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
        <span className="absolute top-1 right-1 px-1 rounded-full bg-amber-500 text-white text-[9px]">{badge}</span>
      )}
    </button>
  );

  const pendingExerciseCount = exercises.filter((e) => e.verdict !== "correct").length;
  const showDockedChat = splitChat && tab !== "chat";

  return (
    <aside
      id="classroom-sidebar"
      aria-label="Công cụ học tập"
      style={{ "--sidebar-width": `${width}px` } as React.CSSProperties}
      className={`${
        open ? "flex" : "hidden"
      } absolute inset-y-0 right-0 w-full max-w-[min(100%,416px)] min-[900px]:w-[var(--sidebar-width)] min-[900px]:relative min-[900px]:max-w-[60%] border-l flex-col min-h-0 shrink-0 z-30 studio-panel`}
    >
      <div
        onMouseDown={onStartResize}
        title="Kéo để thay đổi chiều rộng sidebar"
        className="hidden min-[900px]:block absolute left-0 top-0 bottom-0 w-1.5 -ml-0.5 cursor-col-resize hover:bg-blue-500/40 z-30"
      />

      <nav className="studio-panel-nav" aria-label="Nội dung bài học">
        <div className="studio-panel-main">
          {tabBtn("lecture", "Bài giảng", <BookOpen size={15} />, newStepBadge)}
          {tabBtn("practice", "Luyện tập", <ClipboardCheck size={15} />, pendingExerciseCount)}
          {tabBtn("chat", "Hỏi AI", <MessageSquare size={15} />)}
        </div>
        <div className="studio-panel-more">
          {tabBtn("sim", "Mô phỏng", <Activity size={13} />)}
          {tabBtn("docs", "Tài liệu", <FileText size={13} />)}
          {tab !== "chat" && (
            <button
              type="button"
              onClick={() => setSplitChat((v) => !v)}
              aria-pressed={splitChat}
              title="Ghim khung Hỏi AI song song bên dưới"
            >
              {splitChat ? <PanelBottomClose size={13} /> : <PanelBottomOpen size={13} />}
              <span>{splitChat ? "Ẩn chat" : "Ghim chat"}</span>
            </button>
          )}
        </div>
      </nav>

      <div className="flex-1 min-h-0 flex flex-col">
        <div className={tab === "chat" ? "flex-1 min-h-0 flex flex-col" : showDockedChat ? "flex-1 min-h-0 flex flex-col overflow-hidden" : "flex-1 min-h-0 flex flex-col"}>
          <SimulationLibrary visible={open && tab === "sim"} dark={dark} onEmbed={onEmbedSimulation} />

          {tab === "lecture" && (
            <div className="flex-1 min-h-0 flex flex-col">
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
              dark={dark}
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
                className="w-full py-2 rounded-lg border border-dashed border-blue-500 text-blue-600 font-medium hover:bg-blue-500/10"
              >
                + Nhập PDF hoặc Ảnh (PNG/JPG/WEBP)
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

          {tab === "chat" && <div className="flex-1 min-h-0 flex flex-col">{chat}</div>}
        </div>

        {showDockedChat && (
          <div
            className={`h-[44%] min-h-[220px] border-t flex flex-col ${
              dark ? "border-slate-700" : "border-slate-200"
            }`}
          >
            {chat}
          </div>
        )}
      </div>
    </aside>
  );
};
