import { useState } from "react";
import { CheckCircle2, ChevronLeft, ChevronRight, RotateCw, Volume2, XCircle } from "lucide-react";
import { RichText } from "../RichText";
import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

type RecallMode = "flashcard" | "quiz";

export interface RecallItem {
  prompt: string;
  answer: string;
  hint?: string;
  explanation?: string;
  options?: string[];
  answerIndex?: number;
  lang?: string;
}

type RecallState = SimulationParams & {
  mode: RecallMode;
  title: string;
  lang: string;
  items: RecallItem[];
  index: number;
  revealed: boolean;
  selectedOption: number | null;
};

const DEFAULTS: RecallState = {
  mode: "flashcard",
  title: "",
  lang: "en-US",
  items: [],
  index: 0,
  revealed: false,
  selectedOption: null,
};

function normalizeItems(value: unknown): RecallItem[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, 32).flatMap((raw) => {
    if (!raw || typeof raw !== "object") return [];
    const entry = raw as Record<string, unknown>;
    const prompt = typeof entry.prompt === "string" && entry.prompt.trim()
      ? entry.prompt.trim().slice(0, 500)
      : typeof entry.front === "string" && entry.front.trim()
      ? entry.front.trim().slice(0, 500)
      : "";
    if (!prompt) return [];
    const answer = typeof entry.answer === "string"
      ? entry.answer.trim().slice(0, 800)
      : typeof entry.back === "string"
      ? entry.back.trim().slice(0, 800)
      : "";
    const options = Array.isArray(entry.options)
      ? entry.options.slice(0, 8).map((opt) => String(opt).trim().slice(0, 240)).filter(Boolean)
      : undefined;
    const rawAnsIdx = typeof entry.answerIndex === "number" && Number.isFinite(entry.answerIndex)
      ? Math.round(entry.answerIndex)
      : undefined;
    const answerIndex = options && rawAnsIdx !== undefined && rawAnsIdx >= 0 && rawAnsIdx < options.length
      ? rawAnsIdx
      : undefined;
    return [{
      prompt,
      answer,
      hint: typeof entry.hint === "string" ? entry.hint.trim().slice(0, 300) : typeof entry.phonetic === "string" ? entry.phonetic.trim().slice(0, 120) : undefined,
      explanation: typeof entry.explanation === "string" ? entry.explanation.trim().slice(0, 600) : typeof entry.example === "string" ? entry.example.trim().slice(0, 400) : undefined,
      options,
      answerIndex,
      lang: typeof entry.lang === "string" && entry.lang.trim() ? entry.lang.trim().slice(0, 20) : undefined,
    }];
  });
}

function applyRecall(current: RecallState, values: SimulationParams): RecallState {
  const items = normalizeItems(values.items) ?? normalizeItems(values.cards) ?? current.items;
  const last = Math.max(0, items.length - 1);
  const index = Math.round(finiteParam(values.index, Math.min(current.index, last), 0, last));
  const indexChanged = index !== current.index;
  const inferredMode: RecallMode = values.mode === "quiz" || values.mode === "flashcard"
    ? values.mode
    : items[index]?.options && items[index].options!.length > 0
    ? "quiz"
    : current.mode;

  const selectedOption = values.selectedOption === null
    ? null
    : typeof values.selectedOption === "number" && Number.isFinite(values.selectedOption)
    ? Math.round(values.selectedOption)
    : indexChanged
    ? null
    : current.selectedOption;

  const revealed = typeof values.revealed === "boolean"
    ? values.revealed
    : indexChanged
    ? false
    : current.revealed;

  return {
    mode: inferredMode,
    title: typeof values.title === "string" ? values.title.trim().slice(0, 120) : current.title,
    lang: typeof values.lang === "string" && values.lang.trim() ? values.lang.trim().slice(0, 20) : current.lang,
    items,
    index,
    revealed,
    selectedOption,
  };
}

interface RecallCardWidgetProps {
  dark: boolean;
  initialState?: SimulationParams;
  externalState?: SimulationParams;
  onStateChange?: (state: SimulationParams) => void;
}

export function RecallCardWidget({ dark, initialState, externalState, onStateChange }: RecallCardWidgetProps) {
  const report = (state: RecallState) => {
    const active = state.items[state.index];
    const isCorrect = state.mode === "quiz" && active?.answerIndex !== undefined && state.selectedOption !== null
      ? state.selectedOption === active.answerIndex
      : undefined;
    onStateChange?.({
      ...state,
      totalItems: state.items.length,
      activePrompt: active?.prompt,
      isCorrect,
    });
  };
  const [state, update] = useSimulationParams(DEFAULTS, applyRecall, initialState, externalState, report);

  const [answers, setAnswers] = useState<Record<number, number>>({});
  const item = state.items[state.index];
  if (!item) {
    return (
      <p className={`p-4 text-sm ${dark ? "text-slate-300" : "text-slate-600"}`}>
        Chưa có thẻ kiểm tra. Truyền danh sách <code>items</code> để bắt đầu.
      </p>
    );
  }

  const quizItems = state.items.filter((it) => Array.isArray(it.options) && it.options.length > 0 && it.answerIndex !== undefined);
  const quizCorrectCount = quizItems.reduce((acc, it) => {
    const idx = state.items.indexOf(it);
    return acc + (answers[idx] === it.answerIndex ? 1 : 0);
  }, 0);
  const quizAnsweredCount = quizItems.reduce((acc, it) => {
    const idx = state.items.indexOf(it);
    return acc + (answers[idx] !== undefined ? 1 : 0);
  }, 0);

  const isQuiz = state.mode === "quiz" && Array.isArray(item.options) && item.options.length > 0;
  const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;
  const speak = (text: string, lang?: string) => {
    if (!canSpeak) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = lang || item.lang || state.lang;
    utter.rate = 0.94;
    window.speechSynthesis.speak(utter);
  };

  const hasAnswered = isQuiz && state.selectedOption !== null;
  const answerCorrect = hasAnswered && item.answerIndex !== undefined && state.selectedOption === item.answerIndex;

  return (
    <div
      className={`h-full w-full flex flex-col p-3 gap-2.5 text-xs overflow-hidden ${
        dark ? "bg-slate-950 text-slate-100" : "bg-slate-50 text-slate-900"
      }`}
    >
      <div className="flex items-center justify-between gap-2 shrink-0">
        <div className="min-w-0">
          <div className="font-semibold text-sm truncate">
            {state.title || (isQuiz ? "Câu hỏi tự kiểm tra" : "Thẻ ôn tập (Active Recall)")}
          </div>
          <div className="opacity-70 text-[11px]">
            Mục {state.index + 1}/{state.items.length}
            {isQuiz && quizItems.length > 0 && quizAnsweredCount > 0 && ` · Đúng ${quizCorrectCount}/${quizAnsweredCount}`}
          </div>
        </div>
        {canSpeak && (
          <button
            type="button"
            className="studio-button studio-button-sm"
            onClick={() => speak(state.revealed && item.explanation ? item.explanation : item.prompt, item.lang)}
            title="Đọc nội dung"
          >
            <Volume2 size={14} />
            <span>Nghe</span>
          </button>
        )}
      </div>

      {isQuiz ? (
        <div className="flex-1 min-h-0 overflow-auto flex flex-col gap-2">
          <div
            className={`p-3 rounded-xl border leading-relaxed text-sm font-medium ${
              dark ? "bg-slate-900 border-slate-700" : "bg-white border-slate-200"
            }`}
          >
            <RichText compact text={item.prompt} />
            {item.hint && <p className="mt-1.5 text-xs font-normal opacity-75">Gợi ý: {item.hint}</p>}
          </div>

          <div className="space-y-1.5">
            {item.options!.map((opt, optIdx) => {
              const chosen = state.selectedOption === optIdx;
              const isRightOpt = item.answerIndex === optIdx;
              const showStatus = hasAnswered && item.answerIndex !== undefined;
              let cls = dark
                ? "bg-slate-900 border-slate-700 hover:border-blue-500"
                : "bg-white border-slate-200 hover:border-blue-400";
              if (showStatus && isRightOpt) {
                cls = dark ? "bg-emerald-950/50 border-emerald-600 text-emerald-100" : "bg-emerald-50 border-emerald-500 text-emerald-900";
              } else if (showStatus && chosen && !isRightOpt) {
                cls = dark ? "bg-red-950/50 border-red-600 text-red-100" : "bg-red-50 border-red-500 text-red-900";
              } else if (chosen) {
                cls = dark ? "bg-blue-950/40 border-blue-500" : "bg-blue-50 border-blue-500";
              }
              return (
                <button
                  key={optIdx}
                  type="button"
                  onClick={() => {
                    setAnswers((prev) => ({ ...prev, [state.index]: optIdx }));
                    update((prev) => applyRecall(prev, { selectedOption: optIdx, revealed: true }));
                  }}
                  className={`w-full text-left px-3 py-2 rounded-lg border flex items-center justify-between gap-2 transition-colors ${cls}`}
                >
                  <span className="flex items-start gap-1.5">
                    <strong>{String.fromCharCode(65 + optIdx)}.</strong>
                    <RichText compact text={opt} />
                  </span>
                  {showStatus && isRightOpt && <CheckCircle2 size={15} className="shrink-0 text-emerald-500" />}
                  {showStatus && chosen && !isRightOpt && <XCircle size={15} className="shrink-0 text-red-500" />}
                </button>
              );
            })}
          </div>

          {hasAnswered && (item.explanation || item.answer) && (
            <div
              className={`p-2.5 rounded-lg border text-xs leading-relaxed ${
                answerCorrect
                  ? dark ? "bg-emerald-950/30 border-emerald-800" : "bg-emerald-50 border-emerald-200"
                  : dark ? "bg-amber-950/30 border-amber-800" : "bg-amber-50 border-amber-200"
              }`}
            >
              <div className="font-semibold mb-0.5">
                {item.answerIndex !== undefined
                  ? answerCorrect ? "Chính xác." : `Chưa đúng. Đáp án đúng là ${String.fromCharCode(65 + item.answerIndex)}.`
                  : "Giải thích"}
              </div>
              <RichText compact text={item.explanation || item.answer} />
            </div>
          )}
        </div>
      ) : (
        <button
          type="button"
          onClick={() => update((prev) => applyRecall(prev, { revealed: !prev.revealed }))}
          className={`flex-1 min-h-[160px] rounded-xl border-2 p-5 flex flex-col items-center justify-center text-center transition-colors shadow-sm overflow-auto ${
            state.revealed
              ? dark ? "bg-emerald-950/35 border-emerald-700/70" : "bg-emerald-50 border-emerald-300"
              : dark ? "bg-slate-900 border-slate-700 hover:border-blue-500" : "bg-white border-slate-200 hover:border-blue-400"
          }`}
        >
          {!state.revealed ? (
            <div className="space-y-2 max-w-md">
              <div className="text-[10px] uppercase tracking-wider font-semibold opacity-60">Câu hỏi / Mặt trước</div>
              <div className="text-xl font-bold tracking-tight whitespace-pre-wrap"><RichText compact text={item.prompt} /></div>
              {item.hint && <div className="text-xs font-mono opacity-75">{item.hint}</div>}
            </div>
          ) : (
            <div className="space-y-2.5 max-w-md">
              <div className="text-[10px] uppercase tracking-wider font-semibold text-emerald-600 dark:text-emerald-400">
                Đáp án / Mặt sau
              </div>
              <div className="text-base font-semibold leading-snug whitespace-pre-wrap"><RichText compact text={item.answer || "(Chưa có đáp án)"} /></div>
              {item.explanation && (
                <div
                  className={`text-xs italic p-2 rounded-lg border ${
                    dark ? "bg-slate-900/70 border-slate-700 text-slate-200" : "bg-white/90 border-emerald-200 text-slate-700"
                  }`}
                >
                  {item.explanation}
                </div>
              )}
            </div>
          )}
        </button>
      )}

      <div className="flex items-center justify-between gap-2 shrink-0">
        <button
          type="button"
          disabled={state.index <= 0}
          onClick={() => update((prev) => applyRecall(prev, { index: prev.index - 1 }))}
          className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1 disabled:opacity-40 ${
            dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-300 bg-white hover:bg-slate-100"
          }`}
        >
          <ChevronLeft size={14} /> Trước
        </button>
        {!isQuiz && (
          <button
            type="button"
            onClick={() => update((prev) => applyRecall(prev, { revealed: !prev.revealed }))}
            className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1.5 ${
              dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-300 bg-white hover:bg-slate-100"
            }`}
          >
            <RotateCw size={13} /> {state.revealed ? "Ẩn đáp án" : "Xem đáp án"}
          </button>
        )}
        <button
          type="button"
          disabled={state.index >= state.items.length - 1}
          onClick={() => update((prev) => applyRecall(prev, { index: prev.index + 1 }))}
          className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1 disabled:opacity-40 ${
            dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-300 bg-white hover:bg-slate-100"
          }`}
        >
          Tiếp <ChevronRight size={14} />
        </button>
      </div>
    </div>
  );
}
