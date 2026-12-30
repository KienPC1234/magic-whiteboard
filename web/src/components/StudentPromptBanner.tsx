import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  CheckCircle2,
  Crosshair,
  HelpCircle,
  Lightbulb,
  Loader2,
  Send,
  SkipForward,
  X,
} from "lucide-react";
import type { StudentPrompt, StudentPromptAction } from "../types";
import { RichText } from "./RichText";

interface StudentPromptBannerProps {
  prompt: StudentPrompt | null;
  dark: boolean;
  onRespond: (action: StudentPromptAction, response?: string) => Promise<void>;
  onFocusElements?: (elementIds: string[]) => void;
}

export function StudentPromptBanner({
  prompt,
  dark,
  onRespond,
  onFocusElements,
}: StudentPromptBannerProps) {
  const [answer, setAnswer] = useState("");
  const [showHint, setShowHint] = useState(false);
  const [submitting, setSubmitting] = useState<StudentPromptAction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    setAnswer("");
    setShowHint(false);
    setSubmitting(null);
    setError(null);
  }, [prompt?.id]);

  const handleAction = async (action: StudentPromptAction, text?: string) => {
    if (!prompt || submitting) return;
    if (action === "answer" && !text?.trim()) {
      setError("Hãy nhập câu trả lời trước khi gửi.");
      textareaRef.current?.focus();
      return;
    }
    setSubmitting(action);
    setError(null);
    try {
      await onRespond(action, text);
      if (action === "answer") {
        setAnswer("");
      }
    } catch (err: any) {
      setError(err?.message || "Chưa gửi được phản hồi. Vui lòng thử lại.");
    } finally {
      setSubmitting(null);
    }
  };

  const disabled = submitting !== null;

  return (
    <AnimatePresence>
      {prompt && (
        <motion.div
          key={prompt.id}
          initial={{ opacity: 0, y: 18, scale: 0.98 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 14, scale: 0.98 }}
          transition={{ duration: 0.2, ease: "easeOut" }}
          className="pointer-events-none absolute inset-x-0 bottom-3 z-20 flex justify-center px-3 sm:px-4"
        >
          <section
            role="region"
            aria-label="Câu hỏi từ giáo viên AI"
            className={`pointer-events-auto w-full max-w-2xl rounded-2xl border shadow-2xl backdrop-blur-md transition-colors ${
              dark
                ? "border-amber-500/40 bg-slate-900/92 text-slate-100"
                : "border-amber-400/70 bg-white/95 text-slate-900"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 px-3.5 py-2 dark:border-slate-700/80">
              <div className="flex min-w-0 items-center gap-2">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                    dark
                      ? "bg-amber-500/20 text-amber-200"
                      : "bg-amber-100 text-amber-800"
                  }`}
                >
                  <HelpCircle size={13} className="shrink-0" />
                  Giáo viên đang chờ bạn trả lời
                </span>
              </div>

              <div className="flex items-center gap-1">
                {prompt.focusElementIds.length > 0 && onFocusElements && (
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => onFocusElements(prompt.focusElementIds)}
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition disabled:opacity-45 ${
                      dark
                        ? "text-blue-300 hover:bg-blue-500/15"
                        : "text-blue-700 hover:bg-blue-50"
                    }`}
                    title="Chuyển góc nhìn tới vùng liên quan trên bảng"
                  >
                    <Crosshair size={13} />
                    Xem vùng liên quan
                  </button>
                )}
                {prompt.hint.trim().length > 0 && (
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => {
                      const next = !showHint;
                      setShowHint(next);
                      if (next) {
                        void onRespond("hint").catch(() => {});
                      }
                    }}
                    aria-expanded={showHint}
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition disabled:opacity-45 ${
                      dark
                        ? "text-amber-300 hover:bg-amber-500/15"
                        : "text-amber-700 hover:bg-amber-50"
                    }`}
                  >
                    <Lightbulb size={13} />
                    {showHint ? "Ẩn gợi ý" : "Xem gợi ý"}
                  </button>
                )}
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => void handleAction("cancel")}
                  aria-label="Hủy câu hỏi"
                  title="Hủy"
                  className="inline-flex h-6 w-6 items-center justify-center rounded-md text-slate-500 transition hover:bg-slate-500/15 hover:text-slate-700 disabled:opacity-45 dark:text-slate-400 dark:hover:text-slate-200"
                >
                  <X size={14} />
                </button>
              </div>
            </div>

            <div className="space-y-2.5 px-3.5 py-2.5">
              <div className="max-h-28 overflow-y-auto text-sm leading-relaxed">
                <RichText text={prompt.question} compact />
              </div>

              {showHint && prompt.hint.trim().length > 0 && (
                <div
                  role="note"
                  className={`rounded-lg border px-3 py-2 text-xs leading-relaxed ${
                    dark
                      ? "border-amber-500/30 bg-amber-500/10 text-amber-100"
                      : "border-amber-300 bg-amber-50 text-amber-900"
                  }`}
                >
                  <span className="font-semibold">Gợi ý: </span>
                  <RichText text={prompt.hint} compact className="inline" />
                </div>
              )}

              <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                <textarea
                  ref={textareaRef}
                  rows={2}
                  disabled={disabled}
                  value={answer}
                  onChange={(e) => {
                    setAnswer(e.target.value);
                    if (error) setError(null);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      void handleAction("answer", answer.trim());
                    }
                  }}
                  placeholder="Nhập câu trả lời của bạn… (Enter để gửi, Shift+Enter xuống dòng)"
                  aria-label="Câu trả lời của bạn"
                  className={`min-h-[44px] w-full flex-1 resize-none rounded-lg border px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/25 disabled:opacity-55 ${
                    dark
                      ? "border-slate-700 bg-slate-800/80 text-slate-100 placeholder:text-slate-400"
                      : "border-slate-300 bg-slate-50 text-slate-900 placeholder:text-slate-500"
                  }`}
                />
                <button
                  type="button"
                  disabled={disabled || !answer.trim()}
                  onClick={() => void handleAction("answer", answer.trim())}
                  className="studio-button studio-primary shrink-0"
                >
                  {submitting === "answer" ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <Send size={14} />
                  )}
                  Gửi trả lời
                </button>
              </div>

              {error && (
                <p role="alert" className="text-xs text-red-600 dark:text-red-300">
                  {error}
                </p>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Bạn vẫn có thể vẽ hoặc viết trực tiếp lên bảng bên trên.
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => void handleAction("board_submit", answer.trim() || undefined)}
                    className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-medium transition disabled:opacity-45 ${
                      dark
                        ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200 hover:bg-emerald-500/20"
                        : "border-emerald-600/40 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
                    }`}
                  >
                    {submitting === "board_submit" ? (
                      <Loader2 size={13} className="animate-spin" />
                    ) : (
                      <CheckCircle2 size={13} />
                    )}
                    Nộp bài trên bảng
                  </button>
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => void handleAction("skip")}
                    className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-medium transition disabled:opacity-45 ${
                      dark
                        ? "border-slate-700 text-slate-300 hover:bg-slate-800"
                        : "border-slate-300 text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    {submitting === "skip" ? (
                      <Loader2 size={13} className="animate-spin" />
                    ) : (
                      <SkipForward size={13} />
                    )}
                    Bỏ qua
                  </button>
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => void handleAction("cancel")}
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition disabled:opacity-45 ${
                      dark
                        ? "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                        : "text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                    }`}
                  >
                    Hủy
                  </button>
                </div>
              </div>
            </div>
          </section>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
