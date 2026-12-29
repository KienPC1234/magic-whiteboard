import React, { useEffect, useState } from "react";
import { Activity, BookOpen, Brain, Check, Clock, FileText, MessageSquare, Pencil, RefreshCw, Send, X } from "lucide-react";
import { api } from "../api";
import type { BoardEvent, LectureInfo, LectureStep, QuestionRecord, SimulationActionButton } from "../types";
import { LectureSidebar } from "./LectureSidebar";

interface SimPreset {
  key: string;
  title: string;
  url: string;
  desc: string;
  supportsPostMessage?: boolean;
}

interface MemoryItem {
  id: string;
  filename: string;
  title: string;
  content: string;
  empty: boolean;
}

interface RightPanelProps {
  width: number;
  questions: QuestionRecord[];
  documents: Array<{ id: string; filename: string; pageCount: number; createdAt: string }>;
  events: BoardEvent[];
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
  onSubmitGeneralQuestion: (prompt: string) => void;
  onEmbedSimulation: (title: string, url: string, simKey: string) => void;
  onOpenImport: () => void;
}

export const RightPanel: React.FC<RightPanelProps> = ({
  width,
  questions,
  documents,
  events,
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
  onSubmitGeneralQuestion,
  onEmbedSimulation,
  onOpenImport,
}) => {
  const [tab, setTab] = useState<"lecture" | "ai" | "sim" | "docs" | "memory" | "history">("lecture");
  const [prompt, setPrompt] = useState("");
  const [simPresets, setSimPresets] = useState<SimPreset[]>([]);
  const [memoryItems, setMemoryItems] = useState<MemoryItem[]>([]);
  const [expandedMem, setExpandedMem] = useState<string | null>("learning-progress.md");
  const [memLoading, setMemLoading] = useState(false);
  const [editingMemId, setEditingMemId] = useState<string | null>(null);
  const [editingMemDraft, setEditingMemDraft] = useState("");
  const [memSaving, setMemSaving] = useState(false);

  const loadRegistry = () => {
    api
      .getRegistry()
      .then((reg) => {
        const comps: SimPreset[] = (reg.components || []).map((c) => ({
          key: c.id,
          title: c.title,
          url: c.url,
          desc: c.parameters?.length ? `${c.category} | Tham số: ${c.parameters.join(", ")}` : c.category,
          supportsPostMessage: Boolean(c.supportsPostMessage),
        }));
        const lessons: SimPreset[] = (reg.lessons || []).map((l) => ({
          key: l.id,
          title: l.title,
          url: l.url,
          desc: "Bài giảng HTML / KaTeX",
          supportsPostMessage: false,
        }));
        setSimPresets([...comps, ...lessons]);
      })
      .catch(() => {});
  };

  const loadMemory = () => {
    setMemLoading(true);
    api
      .getMemory()
      .then((res) => setMemoryItems(res.items || []))
      .catch(() => {})
      .finally(() => setMemLoading(false));
  };

  useEffect(() => {
    if (tab === "sim" && simPresets.length === 0) loadRegistry();
    if (tab === "memory" && memoryItems.length === 0) loadMemory();
  }, [tab, simPresets.length, memoryItems.length]);

  const tabBtn = (id: typeof tab, label: string, icon: React.ReactNode, badge?: number) => (
    <button
      onClick={() => setTab(id)}
      className={`flex-1 py-2 text-[11px] font-medium flex flex-col items-center gap-0.5 border-b-2 transition relative ${
        tab === id
          ? "border-blue-600 text-blue-600"
          : dark
          ? "border-transparent text-slate-400 hover:text-slate-200"
          : "border-transparent text-slate-500 hover:text-slate-800"
      }`}
    >
      {icon}
      <span>{label}</span>
      {badge !== undefined && badge > 0 && (
        <span className="absolute top-1 right-1 px-1 rounded-full bg-amber-500 text-white text-[9px]">
          {badge}
        </span>
      )}
    </button>
  );

  const pendingCount = questions.filter((q) => q.status === "pending").length;

  return (
    <aside
      style={{ width }}
      className={`relative border-l flex flex-col shrink-0 z-20 ${
        dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
      }`}
    >
      {/* Drag resize handle */}
      <div
        onMouseDown={onStartResize}
        title="Kéo để thay đổi chiều rộng sidebar"
        className="absolute left-0 top-0 bottom-0 w-1.5 -ml-0.5 cursor-col-resize hover:bg-blue-500/40 z-30"
      />

      <div className={`flex border-b shrink-0 ${dark ? "border-slate-700" : "border-slate-200"}`}>
        {tabBtn("lecture", "Bài giảng", <BookOpen size={14} />, newStepBadge)}
        {tabBtn("ai", "Hỏi AI", <MessageSquare size={14} />, pendingCount)}
        {tabBtn("sim", "Mô phỏng", <Activity size={14} />)}
        {tabBtn("memory", "Bộ nhớ", <Brain size={14} />)}
        {tabBtn("docs", "Tài liệu", <FileText size={14} />)}
        {tabBtn("history", "Lịch sử", <Clock size={14} />)}
      </div>

      {tab === "lecture" ? (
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
          />
        </div>
      ) : (
      <div className="flex-1 overflow-y-auto p-3 space-y-2.5 text-xs">
        {tab === "ai" && (
          <>
            <div
              className={`p-2.5 rounded-lg border text-[11px] leading-relaxed ${
                dark ? "bg-slate-800/80 border-slate-700 text-slate-300" : "bg-blue-50/70 border-blue-200 text-slate-700"
              }`}
            >
              Câu hỏi gửi từ bảng sẽ vào hàng đợi <strong>Waiting for Agent</strong>. Trong Antigravity CLI, bạn chỉ cần nhắn{" "}
              <code className="px-1 rounded bg-slate-500/20">xem bảng</code> hoặc{" "}
              <code className="px-1 rounded bg-slate-500/20">đọc câu hỏi trên bảng</code>.
            </div>

            <form
              className="flex gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                const t = prompt.trim();
                if (!t) return;
                onSubmitGeneralQuestion(t);
                setPrompt("");
              }}
            >
              <input
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Gửi câu hỏi về bảng hiện tại..."
                className={`flex-1 px-2.5 py-1.5 rounded-lg border text-xs outline-none ${
                  dark ? "bg-slate-800 border-slate-700" : "bg-white border-slate-300"
                }`}
              />
              <button type="submit" className="px-2.5 py-1.5 rounded-lg bg-blue-600 text-white hover:bg-blue-700">
                <Send size={13} />
              </button>
            </form>

            {questions.length === 0 ? (
              <p className="opacity-60 text-center py-6">Chưa có câu hỏi nào. Hãy khoanh vùng trên bảng hoặc dùng Bút hỏi AI (Q).</p>
            ) : (
              questions.map((q) => (
                <div
                  key={q.id}
                  className={`p-2.5 rounded-lg border space-y-1 ${
                    dark ? "bg-slate-800/60 border-slate-700" : "bg-slate-50 border-slate-200"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                        q.status === "answered"
                          ? "bg-emerald-500/15 text-emerald-600"
                          : q.status === "processing"
                          ? "bg-blue-500/15 text-blue-600"
                          : "bg-amber-500/15 text-amber-600"
                      }`}
                    >
                      {q.status === "answered"
                        ? "Đã trả lời"
                        : q.status === "processing"
                        ? "Đang xử lý"
                        : "Waiting for Agent"}
                    </span>
                    <span className="opacity-50 text-[10px]">{q.actionType}</span>
                  </div>
                  <div className="font-medium">{q.prompt}</div>
                  {q.contextText && (
                    <div className="text-[11px] opacity-70 truncate" title={q.contextText}>
                      Ngữ cảnh: {q.contextText}
                    </div>
                  )}
                  {q.agentResponse && (
                    <div className="text-[11px] text-blue-600 dark:text-blue-400 pt-1 border-t border-slate-300/40">
                      AI: {q.agentResponse}
                    </div>
                  )}
                </div>
              ))
            )}
          </>
        )}

        {tab === "sim" && (
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <p className="opacity-70 text-[11px]">Tải động từ registry.json ({simPresets.length} mục):</p>
              <button
                onClick={loadRegistry}
                className="p-1 rounded hover:bg-slate-500/15"
                title="Tải lại danh sách mô phỏng"
              >
                <RefreshCw size={12} />
              </button>
            </div>
            {simPresets.length === 0 ? (
              <p className="opacity-60 text-center py-6">Đang tải danh sách mô phỏng...</p>
            ) : (
              simPresets.map((s) => (
                <div
                  key={s.key}
                  className={`p-2.5 rounded-lg border flex flex-col gap-1 ${
                    dark ? "bg-slate-800/60 border-slate-700" : "bg-slate-50 border-slate-200"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold">{s.title}</div>
                    {s.supportsPostMessage && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-600 text-[9px] shrink-0">
                        Sync
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] opacity-70">{s.desc}</div>
                  <button
                    onClick={() => onEmbedSimulation(s.title, s.url, s.key)}
                    className="mt-1 self-start px-2.5 py-1 rounded-md bg-blue-600 text-white text-[11px] hover:bg-blue-700"
                  >
                    Chèn lên bảng
                  </button>
                </div>
              ))
            )}
          </div>
        )}

        {tab === "memory" && (
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <p className="opacity-70 text-[11px]">Đồng bộ từ thư mục memory/*.md</p>
              <button
                onClick={loadMemory}
                className="p-1 rounded hover:bg-slate-500/15"
                title="Làm mới bộ nhớ học tập"
              >
                <RefreshCw size={12} className={memLoading ? "animate-spin" : ""} />
              </button>
            </div>
            {memoryItems.length === 0 ? (
              <p className="opacity-60 text-center py-6">{memLoading ? "Đang tải..." : "Không có tệp bộ nhớ nào."}</p>
            ) : (
              memoryItems.map((m) => {
                const isOpen = expandedMem === m.id;
                return (
                  <div
                    key={m.id}
                    className={`rounded-lg border overflow-hidden ${
                      dark ? "bg-slate-800/60 border-slate-700" : "bg-slate-50 border-slate-200"
                    }`}
                  >
                    <button
                      onClick={() => setExpandedMem(isOpen ? null : m.id)}
                      className="w-full px-2.5 py-2 flex items-center justify-between gap-2 text-left font-semibold hover:bg-slate-500/10"
                    >
                      <span>{m.title}</span>
                      <span
                        className={`px-1.5 py-0.5 rounded text-[9px] font-medium ${
                          m.empty ? "bg-slate-500/15 opacity-70" : "bg-blue-500/15 text-blue-600"
                        }`}
                      >
                        {m.empty ? "Trống" : "Có dữ liệu"}
                      </span>
                    </button>
                    {isOpen && (
                      <div className={`px-2.5 pb-2.5 pt-1.5 border-t ${dark ? "border-slate-700" : "border-slate-200"}`}>
                        {editingMemId === m.id ? (
                          <div className="space-y-1.5">
                            <textarea
                              rows={10}
                              value={editingMemDraft}
                              onChange={(e) => setEditingMemDraft(e.target.value)}
                              className={`w-full p-2 rounded border text-[11px] font-mono outline-none ${
                                dark ? "bg-slate-900 border-slate-600 text-slate-100" : "bg-white border-slate-300 text-slate-900"
                              }`}
                            />
                            <div className="flex items-center gap-1.5 justify-end">
                              <button
                                onClick={() => setEditingMemId(null)}
                                className="px-2 py-1 rounded border text-[11px] inline-flex items-center gap-1 hover:bg-slate-500/10"
                              >
                                <X size={11} /> Hủy
                              </button>
                              <button
                                disabled={memSaving}
                                onClick={async () => {
                                  setMemSaving(true);
                                  try {
                                    const res = await api.saveMemory(m.filename, editingMemDraft);
                                    setMemoryItems((prev) => prev.map((it) => (it.id === m.id ? res.item : it)));
                                    setEditingMemId(null);
                                    onCopyToast(`Đã lưu ${m.title}`);
                                  } catch (err: any) {
                                    onCopyToast(`Lỗi lưu ${m.filename}: ${err.message}`);
                                  } finally {
                                    setMemSaving(false);
                                  }
                                }}
                                className="px-2 py-1 rounded bg-blue-600 text-white text-[11px] inline-flex items-center gap-1 hover:bg-blue-700 disabled:opacity-50"
                              >
                                <Check size={11} /> {memSaving ? "Đang lưu..." : "Lưu"}
                              </button>
                            </div>
                          </div>
                        ) : (
                          <div>
                            <div className="flex justify-end mb-1">
                              <button
                                onClick={() => {
                                  setEditingMemId(m.id);
                                  setEditingMemDraft(m.content);
                                }}
                                className="px-2 py-0.5 rounded border text-[10px] inline-flex items-center gap-1 hover:bg-slate-500/10"
                              >
                                <Pencil size={10} /> Chỉnh sửa
                              </button>
                            </div>
                            <pre
                              className={`text-[11px] whitespace-pre-wrap font-mono overflow-x-auto ${
                                dark ? "text-slate-300" : "text-slate-700"
                              }`}
                            >
                              {m.content}
                            </pre>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        )}

        {tab === "docs" && (
          <div className="space-y-2">
            <button
              onClick={onOpenImport}
              className="w-full py-2 rounded-lg border border-dashed border-blue-500 text-blue-600 font-medium hover:bg-blue-500/10"
            >
              + Nhập PDF hoặc Ảnh (PNG/JPG/SVG)
            </button>
            {documents.length === 0 ? (
              <p className="opacity-60 text-center py-6">Chưa có tài liệu nào trong phiên này.</p>
            ) : (
              documents.map((d) => (
                <div
                  key={d.id}
                  className={`p-2.5 rounded-lg border ${dark ? "bg-slate-800/60 border-slate-700" : "bg-slate-50 border-slate-200"}`}
                >
                  <div className="font-medium truncate">{d.filename}</div>
                  <div className="opacity-60 text-[11px]">{d.pageCount} trang</div>
                </div>
              ))
            )}
          </div>
        )}

        {tab === "history" && (
          <div className="space-y-1.5">
            {events.length === 0 ? (
              <p className="opacity-60 text-center py-6">Chưa có sự kiện nào.</p>
            ) : (
              [...events].reverse().slice(0, 60).map((ev, i) => (
                <div
                  key={ev.id ?? i}
                  className={`px-2 py-1.5 rounded border text-[11px] flex items-center justify-between gap-2 ${
                    dark ? "bg-slate-800/50 border-slate-700" : "bg-slate-50 border-slate-200"
                  }`}
                >
                  <div>
                    <span
                      className={`font-semibold mr-1.5 ${
                        ev.author === "agent"
                          ? "text-blue-500"
                          : ev.author === "student"
                          ? "text-emerald-600"
                          : "opacity-60"
                      }`}
                    >
                      [{ev.author}]
                    </span>
                    <span>{ev.eventType}</span>
                  </div>
                  <span className="opacity-50 text-[10px]">
                    {ev.createdAt.slice(11, 19)}
                  </span>
                </div>
              ))
            )}
          </div>
        )}
      </div>
      )}
    </aside>
  );
};
