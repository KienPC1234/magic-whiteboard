import React, { useRef, useState } from "react";
import { CheckCircle2, Lightbulb, Send, XCircle } from "lucide-react";
import { api } from "../api";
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
  studentMethod?: string;
  verdict: string;
  feedback: string;
  verifiedByPython: boolean;
  createdAt: string;
}

export interface ExerciseSubmitOptions {
  clientSubmissionId?: string;
  hintCount?: number;
  highestHintLevel?: number;
  solutionRevealed?: boolean;
}

interface PracticePanelProps {
  exercises: ExerciseItem[];
  onSubmitAnswer: (exerciseId: string, answer: string, method: string, options?: ExerciseSubmitOptions) => Promise<void>;
  onRequestExercises: (difficulty: string) => void;
  onAskHelp: (exercise: ExerciseItem, action: "hint" | "solution" | "similar") => void;
  onOpenWrapup?: () => void;
}

export const PracticePanel: React.FC<PracticePanelProps> = ({
  exercises, onSubmitAnswer, onRequestExercises, onAskHelp, onOpenWrapup,
}) => {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [methods, setMethods] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const pending = useRef(false);
  const [revealedHints, setRevealedHints] = useState<Record<string, number>>({});
  const [solutionViewed, setSolutionViewed] = useState<Record<string, boolean>>({});
  const submissionKeysRef = useRef<Record<string, { sig: string; id: string }>>({});

  const handleSubmit = async (exercise: ExerciseItem) => {
    const answer = (drafts[exercise.id] ?? exercise.studentAnswer).trim();
    const method = (methods[exercise.id] ?? exercise.studentMethod ?? "").trim();
    if (!answer || pending.current) return;
    pending.current = true;
    setSubmittingId(exercise.id);
    setErrors((previous) => ({ ...previous, [exercise.id]: "" }));

    // Keep the same clientSubmissionId across retries of the exact same answer/method draft
    const sig = `${answer}\u0000${method}`;
    let entry = submissionKeysRef.current[exercise.id];
    if (!entry || entry.sig !== sig) {
      entry = { sig, id: `sub_${Date.now()}_${Math.random().toString(36).slice(2, 8)}` };
      submissionKeysRef.current[exercise.id] = entry;
    }

    const hintCount = revealedHints[exercise.id] || 0;
    try {
      await onSubmitAnswer(exercise.id, answer, method, {
        clientSubmissionId: entry.id,
        hintCount,
        highestHintLevel: hintCount,
        solutionRevealed: Boolean(solutionViewed[exercise.id]),
      });
      delete submissionKeysRef.current[exercise.id];
    } catch {
      setErrors((previous) => ({ ...previous, [exercise.id]: "Chưa gửi được đáp án. Bạn có thể thử lại." }));
    } finally {
      pending.current = false;
      setSubmittingId(null);
    }
  };

  return (
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3 text-sm">
      {exercises.length === 0 ? (
        <div className="space-y-3 py-4">
          <p className="text-[var(--studio-muted)]">Bảng này chưa có bài tập.</p>
          <button type="button" className="studio-button studio-primary" onClick={() => onRequestExercises("một bài phù hợp")}>
            Cho mình thử một bài
          </button>
        </div>
      ) : exercises.map((exercise, index) => {
        const value = drafts[exercise.id] ?? exercise.studentAnswer;
        const hintCount = revealedHints[exercise.id] || 0;
        const isCorrect = exercise.verdict === "correct";
        const isWrong = exercise.verdict === "incorrect";
        return (
          <section key={exercise.id} className="space-y-3 border-b border-[var(--studio-line)] pb-4">
            {exercises.length > 1 && <h3 className="font-semibold">Bài {index + 1} {exercise.topic && "· " + exercise.topic}</h3>}
            <RichText text={exercise.promptMd} />
            <form className="space-y-2" onSubmit={(event) => { event.preventDefault(); void handleSubmit(exercise); }}>
              <div className="flex gap-2">
                <input type="text" value={value} aria-label="Đáp án" placeholder="Nhập đáp án"
                  className="studio-field min-w-0 flex-1"
                  onChange={(event) => setDrafts((previous) => ({ ...previous, [exercise.id]: event.target.value }))} />
                <button type="submit" disabled={submittingId !== null || !value.trim()} className="studio-button studio-primary">
                  <Send size={14} /> {submittingId === exercise.id ? "Đang chấm…" : "Nộp"}
                </button>
              </div>
              <details>
                <summary className="cursor-pointer text-[var(--studio-muted)]">Thêm cách làm ngắn gọn</summary>
                <textarea aria-label="Cách làm ngắn gọn" className="studio-field mt-2 w-full" rows={2} maxLength={600}
                  value={methods[exercise.id] ?? exercise.studentMethod ?? ""}
                  onChange={(event) => setMethods((previous) => ({ ...previous, [exercise.id]: event.target.value }))} />
              </details>
            </form>
            {errors[exercise.id] && <p role="alert" className="text-red-700 dark:text-red-300">{errors[exercise.id]}</p>}
            {exercise.feedback && (
              <div role="status" className="flex items-start gap-2 rounded-md bg-[var(--studio-soft)] p-2">
                {isCorrect && <CheckCircle2 size={17} className="shrink-0 text-emerald-700 dark:text-emerald-300" />}
                {isWrong && <XCircle size={17} className="shrink-0 text-red-700 dark:text-red-300" />}
                <p>{exercise.feedback}</p>
              </div>
            )}
            {exercise.hints.slice(0, hintCount).map((hint, hintIndex) => (
              <div key={hintIndex} className="rounded-md bg-[var(--studio-soft)] px-3 py-2">
                <RichText text={hint} compact />
              </div>
            ))}
            <div className="flex flex-wrap gap-1.5">
              <button type="button" className="studio-button" onClick={() => {
                if (hintCount < exercise.hints.length) {
                  const nextLevel = hintCount + 1;
                  setRevealedHints((previous) => ({ ...previous, [exercise.id]: nextLevel }));
                  void api.recordExerciseAssistance(exercise.id, {
                    eventType: "predefined_hint",
                    hintLevel: nextLevel,
                    detail: `Opened predefined hint #${nextLevel}`,
                  }).catch(() => {});
                } else {
                  void api.recordExerciseAssistance(exercise.id, {
                    eventType: "ai_hint",
                    hintLevel: Math.min(4, hintCount + 1),
                    detail: "Requested AI hint",
                  }).catch(() => {});
                  onAskHelp(exercise, "hint");
                }
              }}><Lightbulb size={14} /> {hintCount === 0 ? "Gợi ý" : "Gợi ý tiếp"}</button>
              <button type="button" className="studio-button" onClick={() => {
                setSolutionViewed((previous) => ({ ...previous, [exercise.id]: true }));
                void api.recordExerciseAssistance(exercise.id, {
                  eventType: "full_solution",
                  hintLevel: 4,
                  detail: "Requested full solution",
                }).catch(() => {});
                onAskHelp(exercise, "solution");
              }}>Xem lời giải</button>
              <button type="button" className="studio-button" onClick={() => onAskHelp(exercise, "similar")}>Bài tương tự</button>
            </div>
          </section>
        );
      })}
      {onOpenWrapup && exercises.length > 0 && (
        <button type="button" onClick={onOpenWrapup} className="studio-button">Tổng kết buổi học</button>
      )}
    </div>
  );
};
