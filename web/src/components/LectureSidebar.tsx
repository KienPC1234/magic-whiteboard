import React, { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import katex from "katex";
import {
  AlertCircle,
  Award,
  Bookmark,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Copy,
  Download,
  Maximize2,
  Minimize2,
  Play,
  RotateCcw,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import type { ExplanationLevel, LectureInfo, LectureStep, SimulationActionButton } from "../types";
import { RichText } from "./RichText";

const LEVEL_META: Record<ExplanationLevel, { label: string; cls: string }> = {
  intuition: { label: "Trực giác", cls: "bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-400/30" },
  basic: { label: "Cơ bản", cls: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-400/30" },
  detailed: { label: "Chi tiết", cls: "bg-blue-500/10 text-blue-700 dark:text-blue-300 border-blue-400/30" },
  proof: { label: "Chứng minh", cls: "bg-purple-500/10 text-purple-700 dark:text-purple-300 border-purple-400/30" },
  application: { label: "Thực tế", cls: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-400/30" },
  advanced: { label: "Nâng cao", cls: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-400/30" },
};

const TEXT_ACTIONS = [
  { type: "simpler", label: "Giải thích dễ hơn" },
  { type: "deeper", label: "Giải thích sâu hơn" },
  { type: "why", label: "Tại sao?" },
  { type: "example", label: "Ví dụ khác" },
  { type: "illustrate", label: "Vẽ minh họa" },
  { type: "prove", label: "Chứng minh" },
  { type: "real_world", label: "Thực tế" },
  { type: "confusing", label: "Tôi chưa hiểu" },
  { type: "review", label: "Đánh dấu ôn tập" },
  { type: "note", label: "Ghi chú cá nhân" },
];

interface LectureSidebarProps {
  lecture: LectureInfo | null;
  steps: LectureStep[];
  activeStepId: string | null;
  dark: boolean;
  newStepBadge: number;
  onClearNewBadge: () => void;
  onSelectStep: (step: LectureStep, replay?: boolean) => void;
  onChangeMode: (mode: "step" | "all") => void;
  onUpdateStep: (stepId: string, patch: Partial<LectureStep>) => void;
  onAskFromText: (stepId: string, selectedText: string, actionType: string) => void;
  onRunSimAction: (action: SimulationActionButton) => void;
  onSaveScroll: (scrollY: number) => void;
  onExportLecture: (format: "pdf" | "html" | "markdown") => void;
  onCopyToast: (msg: string) => void;
  onGenerateLecture?: () => void;
  onOpenWrapup?: () => void;
}

export const LectureSidebar: React.FC<LectureSidebarProps> = ({
  lecture,
  steps,
  activeStepId,
  dark,
  newStepBadge,
  onClearNewBadge,
  onSelectStep,
  onChangeMode,
  onUpdateStep,
  onAskFromText,
  onRunSimAction,
  onSaveScroll,
  onExportLecture,
  onCopyToast,
  onGenerateLecture,
  onOpenWrapup,
}) => {
  const [fontSize, setFontSize] = useState(14.5);
  const [lineHeight, setLineHeight] = useState(1.72);
  const [search, setSearch] = useState("");
  const [onlyBookmarked, setOnlyBookmarked] = useState(false);
  const [showPrefs, setShowPrefs] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [showExplanations, setShowExplanations] = useState(true);
  const [openExpIds, setOpenExpIds] = useState<Record<string, boolean>>({});
  const [editingNoteStepId, setEditingNoteStepId] = useState<string | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [textSelMenu, setTextSelMenu] = useState<{ stepId: string; text: string; x: number; y: number } | null>(null);

  const scrollRef = useRef<HTMLDivElement>(null);
  const scrollTimerRef = useRef<number | undefined>(undefined);
  const restoredForRef = useRef<string | null>(null);

  // Exit fullscreen reader with Escape
  useEffect(() => {
    if (!fullscreen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setFullscreen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fullscreen]);

  // Restore scroll position once per lecture load (never hijack while reading)
  useEffect(() => {
    if (!lecture || !scrollRef.current) return;
    if (restoredForRef.current === lecture.id) return;
    restoredForRef.current = lecture.id;
    scrollRef.current.scrollTop = lecture.scrollY || 0;
  }, [lecture]);

  const activeIdx = useMemo(() => {
    if (!steps.length) return -1;
    const found = steps.findIndex((s) => s.stepId === activeStepId);
    return found >= 0 ? found : 0;
  }, [steps, activeStepId]);

  const visibleSteps = useMemo(() => {
    if (!steps.length) return [];
    let list = steps;
    if (lecture?.readingMode === "step" && activeIdx >= 0) {
      list = [steps[activeIdx]];
    }
    if (onlyBookmarked) {
      list = list.filter((s) => s.bookmarked);
    }
    const q = search.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (s) =>
          s.title.toLowerCase().includes(q) ||
          s.narration.toLowerCase().includes(q) ||
          s.formulas.some((f) => f.toLowerCase().includes(q)) ||
          s.explanations.some((e) => e.content.toLowerCase().includes(q))
      );
    }
    return list;
  }, [steps, lecture?.readingMode, activeIdx, onlyBookmarked, search]);

  const handleScroll = () => {
    if (!scrollRef.current) return;
    const y = scrollRef.current.scrollTop;
    if (scrollTimerRef.current) window.clearTimeout(scrollTimerRef.current);
    scrollTimerRef.current = window.setTimeout(() => onSaveScroll(y), 500);
  };

  const handleMouseUpInStep = (stepId: string) => {
    const sel = window.getSelection();
    const txt = sel?.toString().trim() || "";
    if (txt.length < 2) {
      return;
    }
    try {
      const range = sel!.getRangeAt(0);
      const rect = range.getBoundingClientRect();
      setTextSelMenu({
        stepId,
        text: txt.slice(0, 600),
        x: Math.max(16, Math.min(rect.left, window.innerWidth - 360)),
        y: Math.max(60, Math.min(rect.bottom + 8, window.innerHeight - 190)),
      });
    } catch {
      // ignore empty range
    }
  };

  const jumpToLatest = () => {
    onClearNewBadge();
    if (!steps.length) return;
    const last = steps[steps.length - 1];
    onSelectStep(last);
    if (scrollRef.current) {
      scrollRef.current.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
    }
  };

  if (!lecture) {
    return (
      <div className="px-5 py-7 space-y-3">
        <span className="studio-subject-icon w-10"><BookOpen size={20} strokeWidth={1.7} /></span>
        <h2 className="text-lg font-semibold">Chưa có bài giảng trên trang này</h2>
        <p className="text-sm text-[var(--studio-muted)] leading-relaxed">
          Bạn có thể để AI tự soạn bài giảng theo từng bước, vẽ trực quan lên bảng và tạo bài tập luyện tập ngay.
        </p>
        {onGenerateLecture && (
          <button
            type="button"
            onClick={onGenerateLecture}
            className="studio-button studio-primary mt-1"
          >
            Nhờ AI soạn bài giảng & vẽ bảng ngay
          </button>
        )}
      </div>
    );
  }

  const understoodCount = steps.filter((s) => s.status === "understood").length;
  const pct = steps.length ? Math.round((understoodCount / steps.length) * 100) : 0;

  const content = (
    <div
      className={`flex flex-col min-h-0 ${
        fullscreen
          ? `fixed inset-0 z-[110] h-screen w-screen ${dark ? "bg-slate-950 text-slate-100" : "bg-white text-slate-900"}`
          : "h-full"
      }`}
    >
      {/* Header */}
      <div className={`px-3.5 py-2.5 border-b shrink-0 ${dark ? "border-slate-700" : "border-slate-200"}`}>
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="text-xs font-medium text-[var(--studio-muted)]">
              {lecture.subject}
            </div>
            <h2 className="text-sm font-bold leading-snug truncate" title={lecture.title}>
              {lecture.title}
            </h2>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              onClick={() => setShowPrefs((v) => !v)}
              className={`p-1 rounded border ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
              title="Cỡ chữ, giãn dòng & lọc"
            >
              <SlidersHorizontal size={13} />
            </button>
            {fullscreen ? (
              <button
                onClick={() => setFullscreen(false)}
                className="px-2.5 py-1 rounded-md bg-blue-600 text-white text-xs font-medium hover:bg-blue-700 inline-flex items-center gap-1 shadow-sm"
                title="Thu nhỏ về sidebar (Esc)"
              >
                <Minimize2 size={13} />
                <span>Thu nhỏ</span>
              </button>
            ) : (
              <button
                onClick={() => setFullscreen(true)}
                className={`p-1 rounded border ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
                title="Đọc toàn màn hình"
              >
                <Maximize2 size={13} />
              </button>
            )}
          </div>
        </div>

        {/* Progress bar */}
        <div className="mt-2 flex items-center gap-2 text-[11px]">
          <div className={`flex-1 h-1.5 rounded-full overflow-hidden ${dark ? "bg-slate-800" : "bg-slate-200"}`}>
            <div className="h-full bg-emerald-500 transition-all" style={{ width: `${pct}%` }} />
          </div>
          <span className="opacity-70 font-mono">
            {understoodCount}/{steps.length} đã hiểu
          </span>
        </div>

        {/* Step Navigation & Mode */}
        <div className="mt-2 flex items-center justify-between gap-1.5 flex-wrap">
          <div className="flex items-center gap-1">
            <button
              disabled={activeIdx <= 0}
              onClick={() => activeIdx > 0 && onSelectStep(steps[activeIdx - 1])}
              className={`px-1.5 py-0.5 text-xs rounded border disabled:opacity-35 ${
                dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"
              }`}
              title="Bước trước"
            >
              <ChevronLeft size={13} />
            </button>
            <select
              value={steps[activeIdx]?.stepId || ""}
              onChange={(e) => {
                const target = steps.find((s) => s.stepId === e.target.value);
                if (target) onSelectStep(target);
              }}
              className={`text-[11px] rounded border px-1.5 py-0.5 max-w-[130px] truncate ${
                dark ? "bg-slate-800 border-slate-700" : "bg-slate-50 border-slate-200"
              }`}
              title="Chuyển nhanh tới bước"
            >
              {steps.map((s, i) => (
                <option key={s.stepId} value={s.stepId}>
                  {i + 1}. {s.title.replace(/^\d+\.\s*/, "")}
                </option>
              ))}
            </select>
            <button
              disabled={activeIdx < 0 || activeIdx >= steps.length - 1}
              onClick={() => activeIdx < steps.length - 1 && onSelectStep(steps[activeIdx + 1])}
              className={`px-1.5 py-0.5 text-xs rounded border disabled:opacity-35 ${
                dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"
              }`}
              title="Bước tiếp"
            >
              <ChevronRight size={13} />
            </button>
          </div>

          <div className="flex items-center gap-1">
            <button
              onClick={() => onChangeMode(lecture.readingMode === "all" ? "step" : "all")}
              className={`px-2 py-0.5 text-[11px] rounded border ${
                lecture.readingMode === "step"
                  ? "bg-blue-600 text-white border-blue-600"
                  : dark
                  ? "border-slate-700 hover:bg-slate-800"
                  : "border-slate-200 hover:bg-slate-100"
              }`}
            >
              {lecture.readingMode === "all" ? "Từng bước" : "Hiện tất cả"}
            </button>
            <button
              onClick={() => setShowExplanations((v) => !v)}
              className={`px-2 py-0.5 text-[11px] rounded border ${
                dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"
              }`}
              title="Ẩn/hiện phần giải thích mở rộng"
            >
              {showExplanations ? "Ẩn giải thích" : "Hiện giải thích"}
            </button>
          </div>
        </div>

        {/* Reading preferences & search */}
        {showPrefs && (
          <div className={`mt-2.5 p-2.5 rounded-lg border text-[11px] space-y-2 ${dark ? "bg-slate-800/80 border-slate-700" : "bg-slate-50 border-slate-200"}`}>
            <div className="flex items-center gap-1.5">
              <Search size={12} className="opacity-60" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Tìm kiếm trong bài giảng..."
                className={`flex-1 px-2 py-1 rounded border outline-none ${dark ? "bg-slate-900 border-slate-700" : "bg-white border-slate-300"}`}
              />
              <button
                onClick={() => setOnlyBookmarked((v) => !v)}
                className={`p-1 rounded border ${onlyBookmarked ? "bg-amber-500 text-white border-amber-500" : "border-slate-400/40"}`}
                title="Chỉ hiện đoạn đã Bookmark"
              >
                <Bookmark size={12} />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="flex flex-col gap-0.5">
                <span>Cỡ chữ: {fontSize.toFixed(1)}px</span>
                <input type="range" min={12} max={21} step={0.5} value={fontSize} onChange={(e) => setFontSize(parseFloat(e.target.value))} className="accent-blue-600" />
              </label>
              <label className="flex flex-col gap-0.5">
                <span>Giãn dòng: {lineHeight.toFixed(2)}</span>
                <input type="range" min={1.35} max={2.15} step={0.05} value={lineHeight} onChange={(e) => setLineHeight(parseFloat(e.target.value))} className="accent-blue-600" />
              </label>
            </div>
            <div className="flex items-center gap-1.5 pt-1">
              <Download size={12} className="opacity-60" />
              <span className="opacity-70">Xuất bài giảng:</span>
              <button onClick={() => onExportLecture("pdf")} className="px-2 py-0.5 rounded border border-slate-400/40 hover:bg-blue-500/15">PDF</button>
              <button onClick={() => onExportLecture("html")} className="px-2 py-0.5 rounded border border-slate-400/40 hover:bg-blue-500/15">HTML</button>
              <button onClick={() => onExportLecture("markdown")} className="px-2 py-0.5 rounded border border-slate-400/40 hover:bg-blue-500/15">MD</button>
            </div>
          </div>
        )}
      </div>

      {/* Non-intrusive notification when agent adds new steps */}
      {newStepBadge > 0 && (
        <button
          onClick={jumpToLatest}
          className="mx-3 mt-2 px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium shadow hover:bg-blue-700 transition shrink-0"
        >
          Có {newStepBadge} bước giảng mới từ AI — bấm để chuyển đến
        </button>
      )}

      {/* Reading stream */}
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className={`flex-1 overflow-y-auto px-4 py-3 space-y-4 select-text ${fullscreen ? "max-w-3xl w-full mx-auto" : ""}`}
        style={{ fontSize, lineHeight }}
      >
        {visibleSteps.length === 0 ? (
          <p className="text-center text-xs opacity-60 py-10">Không tìm thấy bước giảng nào phù hợp.</p>
        ) : (
          visibleSteps.map((s) => {
            const isActive = s.stepId === activeStepId;
            return (
              <article
                key={s.stepId}
                id={`lecture-step-${s.stepId}`}
                onClick={() => onSelectStep(s)}
                onMouseUp={() => handleMouseUpInStep(s.stepId)}
                className="studio-lecture-step p-4 cursor-pointer space-y-3"
                data-current={isActive}
              >
                <div className="flex items-start justify-between gap-2 pb-2 border-b border-slate-300/40 dark:border-slate-700/60">
                  <div className="flex items-start gap-2 min-w-0">
                    <span className="shrink-0 mt-0.5 px-1.5 py-0.5 rounded bg-blue-600/12 text-blue-600 dark:text-blue-400 text-[11px] font-bold tabular-nums">
                      {String(s.indexOrder + 1).padStart(2, "0")}
                    </span>
                    <h3 className="font-semibold text-[1.04em] leading-snug text-[var(--studio-accent)]">
                      {s.title.replace(/^\d+\.\s*/, "")}
                    </h3>
                  </div>
                  <div className="flex items-center gap-0.5 shrink-0" onClick={(e) => e.stopPropagation()}>
                    <button
                      onClick={() => onUpdateStep(s.stepId, { status: s.status === "understood" ? "unread" : "understood" })}
                      className={`p-1 rounded ${s.status === "understood" ? "text-emerald-600" : "opacity-45 hover:opacity-100"}`}
                      title="Đánh dấu đã hiểu"
                    >
                      <CheckCircle2 size={15} />
                    </button>
                    <button
                      onClick={() => onUpdateStep(s.stepId, { status: s.status === "confusing" ? "unread" : "confusing" })}
                      className={`p-1 rounded ${s.status === "confusing" ? "text-amber-500" : "opacity-45 hover:opacity-100"}`}
                      title="Đánh dấu còn rối / chưa hiểu"
                    >
                      <AlertCircle size={15} />
                    </button>
                    <button
                      onClick={() => onUpdateStep(s.stepId, { bookmarked: !s.bookmarked })}
                      className={`p-1 rounded ${s.bookmarked ? "text-blue-600 fill-blue-600" : "opacity-45 hover:opacity-100"}`}
                      title="Bookmark bước này"
                    >
                      <Bookmark size={14} />
                    </button>
                    <button
                      onClick={() => onSelectStep(s, true)}
                      className="p-1 rounded opacity-45 hover:opacity-100"
                      title="Replay bước này trên bảng"
                    >
                      <RotateCcw size={13} />
                    </button>
                    <button
                      onClick={() => {
                        navigator.clipboard?.writeText(`${s.title}\n\n${s.narration}`).catch(() => {});
                        onCopyToast("Đã sao chép lời giảng");
                      }}
                      className="p-1 rounded opacity-45 hover:opacity-100"
                      title="Sao chép đoạn văn"
                    >
                      <Copy size={13} />
                    </button>
                  </div>
                </div>

                {/* Main narration */}
                <RichText text={s.narration} className="space-y-2 text-[0.96em]" />

                {/* Rendered formulas */}
                {s.formulas.length > 0 && (
                  <div
                    className={`mt-3 px-3.5 py-3 rounded-xl border overflow-x-auto space-y-3 ${
                      dark ? "bg-slate-900/80 border-slate-700/80" : "bg-slate-50/90 border-slate-200/90"
                    }`}
                  >
                    {s.formulas.map((latex, idx) => (
                      <div
                        key={idx}
                        className="katex-formula py-1 min-w-max"
                        dangerouslySetInnerHTML={{
                          __html: katex.renderToString(latex, { displayMode: true, throwOnError: false }),
                        }}
                      />
                    ))}
                  </div>
                )}

                {/* Safe declarative simulation action buttons */}
                {s.simulationActions && s.simulationActions.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5" onClick={(e) => e.stopPropagation()}>
                    {s.simulationActions.map((act, idx) => (
                      <button
                        key={idx}
                        onClick={() => onRunSimAction(act)}
                        title={`Chuyển tới và điều khiển mô phỏng: ${act.target}`}
                        className="studio-button studio-lecture-action"
                      >
                        <Play size={11} className="fill-current" />
                        <span>{act.label}</span>
                      </button>
                    ))}
                  </div>
                )}

                {/* Progressive explanation accordions */}
                {showExplanations && s.explanations && s.explanations.length > 0 && (
                  <div className="mt-3 space-y-1.5" onClick={(e) => e.stopPropagation()}>
                    {s.explanations.map((exp) => {
                      const isOpen = openExpIds[exp.id] ?? true;
                      const meta = LEVEL_META[exp.level] || LEVEL_META.detailed;
                      return (
                        <div key={exp.id} className={`rounded-lg border ${meta.cls}`}>
                          <button
                            onClick={() => setOpenExpIds((prev) => ({ ...prev, [exp.id]: !isOpen }))}
                            className="w-full px-2.5 py-1.5 flex items-center justify-between text-xs font-semibold text-left"
                          >
                            <span>
                              {meta.label}
                              {exp.title ? `: ${exp.title}` : ""}
                            </span>
                            {isOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                          </button>
                          {isOpen && (
                            <div className={`px-2.5 pb-2 pt-0.5 text-[0.92em] ${dark ? "text-slate-100" : "text-slate-800"}`}>
                              <RichText text={exp.content} className="space-y-0.5" />
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Thinking question */}
                {s.thinkingQuestion && (
                  <div className={`mt-2.5 p-2.5 rounded-lg border-l-4 border-emerald-500 text-[0.92em] ${dark ? "bg-emerald-950/30" : "bg-emerald-50/70"}`}>
                    <strong className="text-emerald-700 dark:text-emerald-400">Câu hỏi suy nghĩ:</strong>{" "}
                    <RichText text={s.thinkingQuestion} className="inline [&>p]:inline" />
                  </div>
                )}

                {/* Personal notes */}
                <div className="mt-2" onClick={(e) => e.stopPropagation()}>
                  {editingNoteStepId === s.stepId ? (
                    <div className="space-y-1.5 mt-1">
                      <textarea
                        rows={2}
                        value={noteDraft}
                        onChange={(e) => setNoteDraft(e.target.value)}
                        placeholder="Ghi chú cá nhân của bạn..."
                        className={`w-full text-xs p-2 rounded border outline-none ${dark ? "bg-slate-900 border-slate-700" : "bg-white border-slate-300"}`}
                      />
                      <div className="flex gap-1.5 justify-end">
                        <button onClick={() => setEditingNoteStepId(null)} className="px-2 py-0.5 text-xs rounded border border-slate-400/40">Hủy</button>
                        <button
                          onClick={() => {
                            onUpdateStep(s.stepId, { personalNotes: noteDraft });
                            setEditingNoteStepId(null);
                          }}
                          className="px-2.5 py-0.5 text-xs rounded bg-blue-600 text-white"
                        >
                          Lưu ghi chú
                        </button>
                      </div>
                    </div>
                  ) : s.personalNotes ? (
                    <div
                      onClick={() => { setEditingNoteStepId(s.stepId); setNoteDraft(s.personalNotes); }}
                      className={`mt-1.5 px-2.5 py-1.5 rounded border text-xs cursor-pointer ${
                        dark ? "bg-amber-950/25 border-amber-700/50 text-amber-200" : "bg-amber-50 border-amber-200 text-amber-900"
                      }`}
                    >
                      <strong>Ghi chú:</strong> {s.personalNotes}
                    </div>
                  ) : null}
                </div>

                {/* User highlighted snippets */}
                {s.userHighlights && s.userHighlights.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {s.userHighlights.map((h, hi) => (
                      <span
                        key={hi}
                        className="px-1.5 py-0.5 rounded bg-amber-300/35 text-[11px] border border-amber-400/50 max-w-full truncate"
                        title={h.text}
                      >
                        ★ {h.text}
                      </span>
                    ))}
                  </div>
                )}
              </article>
            );
          })
        )}
        {onOpenWrapup && steps.length > 0 && (
          <div className="pt-2">
            <button
              type="button"
              onClick={onOpenWrapup}
              className="w-full py-2.5 px-3 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 inline-flex items-center justify-center gap-1.5 shadow-sm"
            >
              <Award size={15} /> Tổng kết buổi học & Lên lịch ôn tập
            </button>
          </div>
        )}
      </div>

      {/* Interactive reading floating menu */}
      {textSelMenu && (
        <div
          className={`fixed z-50 rounded-xl shadow-2xl border p-2.5 w-[335px] max-w-[92vw] ${
            dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
          }`}
          style={{ left: textSelMenu.x, top: textSelMenu.y }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-[11px] font-semibold text-blue-600 truncate max-w-[260px]">
              “{textSelMenu.text}”
            </span>
            <button onClick={() => setTextSelMenu(null)} className="p-0.5 rounded hover:bg-slate-500/15">
              <X size={13} />
            </button>
          </div>
          <div className="flex flex-wrap gap-1">
            {TEXT_ACTIONS.map((a) => (
              <button
                key={a.type}
                onClick={() => {
                  if (a.type === "note") {
                    const target = steps.find((st) => st.stepId === textSelMenu.stepId);
                    setEditingNoteStepId(textSelMenu.stepId);
                    setNoteDraft(((target?.personalNotes || "") + `\n• ${textSelMenu.text}`).trim());
                  } else if (a.type === "review") {
                    const target = steps.find((st) => st.stepId === textSelMenu.stepId);
                    onUpdateStep(textSelMenu.stepId, {
                      bookmarked: true,
                      userHighlights: [...(target?.userHighlights || []), { text: textSelMenu.text }],
                    });
                    onCopyToast("Đã đánh dấu ôn tập đoạn vừa chọn");
                  } else {
                    onAskFromText(textSelMenu.stepId, textSelMenu.text, a.type);
                  }
                  setTextSelMenu(null);
                  window.getSelection()?.removeAllRanges();
                }}
                className={`px-2 py-1 rounded text-[11px] border transition ${
                  dark
                    ? "bg-slate-800 border-slate-700 hover:bg-blue-900/60"
                    : "bg-slate-50 border-slate-200 hover:bg-blue-50 hover:border-blue-400"
                }`}
              >
                {a.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );

  return fullscreen ? createPortal(content, document.body) : content;
};
