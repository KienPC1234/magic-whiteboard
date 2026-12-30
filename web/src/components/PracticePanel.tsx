import React, { useState } from "react";
import { Award, CheckCircle2, HelpCircle, Lightbulb, Send, Sparkles, XCircle } from "lucide-react";
import { RichText } from "./RichText";

export interface ExerciseItem {
  id: string;
  sessionId: string;
  subject: string;
  topic: string;
  bloomLevel: string;
  promptMd: string;
  hints: string[];
  expectedSolution: string;
  studentAnswer: string;
  verdict: string;
  feedback: string;
  verifiedByPython: boolean;
  createdAt: string;
}

const BLOOM_LABELS: Record<string, string> = {
  remember: "Nhận biết",
  understand: "Thông hiểu",
  apply: "Vận dụng",
  analyze: "Phân tích",
  create: "Mở rộng",
};

interface PracticePanelProps {
  exercises: ExerciseItem[];
  dark: boolean;
  onSubmitAnswer: (exerciseId: string, answer: string) => Promise<void>;
  onRequestExercises: (difficulty: string) => void;
  onAskHelp: (ex: ExerciseItem) => void;
  onOpenWrapup?: () => void;
}

export const PracticePanel: React.FC<PracticePanelProps> = ({
  exercises,
  dark,
  onSubmitAnswer,
  onRequestExercises,
  onAskHelp,
  onOpenWrapup,
}) => {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [revealedHints, setRevealedHints] = useState<Record<string, number>>({});

  const handleSubmit = async (ex: ExerciseItem) => {
    const ans = (drafts[ex.id] ?? ex.studentAnswer ?? "").trim();
    if (!ans) return;
    setSubmittingId(ex.id);
    try {
      await onSubmitAnswer(ex.id, ans);
    } finally {
      setSubmittingId(null);
    }
  };

  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-3 space-y-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold text-sm">Luyện tập chủ động</h3>
          <p className="opacity-70 text-[11px]">Bài tập phân tầng có kiểm chứng tự động bằng Python/SymPy</p>
        </div>
        <button
          type="button"
          onClick={() => onRequestExercises("phân tầng từ cơ bản đến vận dụng")}
          className="px-2.5 py-1.5 rounded-md bg-blue-600 text-white text-[11px] font-medium hover:bg-blue-700 inline-flex items-center gap-1 shrink-0"
        >
          <Sparkles size={12} /> Tạo bài tập
        </button>
      </div>

      {exercises.length === 0 ? (
        <div
          className={`p-5 rounded-lg border border-dashed text-center space-y-2.5 ${
            dark ? "border-slate-700 bg-slate-800/40" : "border-slate-300 bg-slate-50"
          }`}
        >
          <p className="opacity-75">Chưa có bài tập nào cho buổi học này.</p>
          <div className="flex flex-wrap justify-center gap-1.5">
            <button
              type="button"
              onClick={() => onRequestExercises("2 bài cơ bản (Nhận biết & Thông hiểu)")}
              className="px-2.5 py-1 rounded border text-[11px] hover:bg-blue-500/10 hover:border-blue-500"
            >
              + 2 bài cơ bản
            </button>
            <button
              type="button"
              onClick={() => onRequestExercises("2 bài vận dụng có đáp án SymPy để tự chấm")}
              className="px-2.5 py-1 rounded border text-[11px] hover:bg-blue-500/10 hover:border-blue-500"
            >
              + 2 bài vận dụng
            </button>
          </div>
        </div>
      ) : (
        exercises.map((ex, idx) => {
          const val = drafts[ex.id] ?? ex.studentAnswer ?? "";
          const hintCount = revealedHints[ex.id] || 0;
          const isCorrect = ex.verdict === "correct";
          const isWrong = ex.verdict === "incorrect";
          return (
            <div
              key={ex.id}
              className={`p-3 rounded-lg border space-y-2.5 ${
                isCorrect
                  ? dark
                    ? "border-emerald-700/70 bg-emerald-950/20"
                    : "border-emerald-300 bg-emerald-50/50"
                  : isWrong
                  ? dark
                    ? "border-rose-700/70 bg-rose-950/20"
                    : "border-rose-300 bg-rose-50/50"
                  : dark
                  ? "border-slate-700 bg-slate-800/50"
                  : "border-slate-200 bg-white"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">
                  Bài {idx + 1}
                  {ex.topic ? `: ${ex.topic}` : ""}
                </span>
                <span className="px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-600 dark:text-blue-400 text-[10px] font-medium">
                  {BLOOM_LABELS[ex.bloomLevel] || ex.bloomLevel}
                </span>
              </div>

              <div className="text-[12.5px] leading-relaxed">
                <RichText text={ex.promptMd} />
              </div>

              {ex.hints.length > 0 && (
                <div className="space-y-1">
                  {ex.hints.slice(0, hintCount).map((h, hi) => (
                    <div
                      key={hi}
                      className={`px-2 py-1.5 rounded text-[11px] border ${
                        dark ? "bg-amber-950/30 border-amber-800/60 text-amber-200" : "bg-amber-50 border-amber-200 text-amber-900"
                      }`}
                    >
                      <strong>Gợi ý {hi + 1}:</strong> <RichText text={h} />
                    </div>
                  ))}
                  {hintCount < ex.hints.length && (
                    <button
                      type="button"
                      onClick={() => setRevealedHints((prev) => ({ ...prev, [ex.id]: hintCount + 1 }))}
                      className="text-[11px] text-amber-600 dark:text-amber-400 hover:underline inline-flex items-center gap-1"
                    >
                      <Lightbulb size={12} /> Xem gợi ý ({hintCount}/{ex.hints.length})
                    </button>
                  )}
                </div>
              )}

              <div className="flex gap-1.5">
                <input
                  type="text"
                  value={val}
                  onChange={(e) => setDrafts((prev) => ({ ...prev, [ex.id]: e.target.value }))}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void handleSubmit(ex);
                  }}
                  placeholder="Nhập đáp án (vd: 2*x + 3 hoặc 8/3)..."
                  className={`flex-1 px-2.5 py-1.5 rounded border text-xs outline-none ${
                    dark
                      ? "bg-slate-900 border-slate-600 text-slate-100 focus:border-blue-500"
                      : "bg-white border-slate-300 text-slate-900 focus:border-blue-500"
                  }`}
                />
                <button
                  type="button"
                  disabled={submittingId === ex.id || !val.trim()}
                  onClick={() => void handleSubmit(ex)}
                  className="px-2.5 py-1.5 rounded bg-blue-600 text-white text-xs font-medium hover:bg-blue-700 disabled:opacity-50 inline-flex items-center gap-1"
                >
                  <Send size={12} /> {submittingId === ex.id ? "Đang chấm..." : "Nộp"}
                </button>
              </div>

              {ex.feedback && (
                <div
                  className={`p-2 rounded text-[11px] flex items-start gap-1.5 ${
                    isCorrect
                      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                      : isWrong
                      ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                      : "bg-slate-500/10"
                  }`}
                >
                  {isCorrect ? (
                    <CheckCircle2 size={14} className="shrink-0 mt-0.5" />
                  ) : isWrong ? (
                    <XCircle size={14} className="shrink-0 mt-0.5" />
                  ) : null}
                  <div className="flex-1">
                    <div>{ex.feedback}</div>
                    {ex.verifiedByPython && (
                      <div className="text-[10px] opacity-75 mt-0.5">Kiểm chứng bởi Python Sandbox</div>
                    )}
                  </div>
                </div>
              )}

              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => onAskHelp(ex)}
                  className="text-[11px] opacity-75 hover:opacity-100 hover:text-blue-600 inline-flex items-center gap-1"
                >
                  <HelpCircle size={12} /> Hỏi AI chữa bài này
                </button>
              </div>
            </div>
          );
        })
      )}
      {onOpenWrapup && exercises.length > 0 && (
        <div className={`pt-2 border-t ${dark ? "border-slate-700/70" : "border-slate-200"}`}>
          <button
            type="button"
            onClick={onOpenWrapup}
            className="w-full py-2 px-3 rounded-lg bg-emerald-600 text-white text-xs font-medium hover:bg-emerald-700 inline-flex items-center justify-center gap-1.5"
          >
            <Award size={14} /> Tổng kết buổi học & Lên lịch ôn tập
          </button>
        </div>
      )}
    </div>
  );
};
