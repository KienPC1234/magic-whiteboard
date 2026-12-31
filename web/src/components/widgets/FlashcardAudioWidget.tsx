import React, { useState } from "react";
import { ChevronLeft, ChevronRight, RotateCw, Volume2 } from "lucide-react";
import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

export interface FlashcardEntry {
  front: string;
  phonetic?: string;
  back: string;
  example?: string;
  lang?: string;
}

interface FlashcardAudioWidgetProps {
  dark: boolean;
  initialState?: SimulationParams;
  externalState?: SimulationParams;
  onStateChange?: (state: SimulationParams) => void;
}

const DEFAULT_CARDS: FlashcardEntry[] = [
  {
    front: "intuition",
    phonetic: "/ˌɪn.tjuːˈɪʃ.ən/",
    back: "Trực giác; khả năng hiểu bản chất nhanh không cần suy luận dài.",
    example: "Start with geometric intuition before memorizing the formula.",
    lang: "en-US",
  },
  {
    front: "converge",
    phonetic: "/kənˈvɜːdʒ/",
    back: "Hội tụ về một giá trị hoặc một điểm.",
    example: "The sequence converges to zero as n grows large.",
    lang: "en-US",
  },
  {
    front: "trade-off",
    phonetic: "/ˈtreɪd.ɒf/",
    back: "Sự đánh đổi giữa hai yếu tố (ví dụ: thời gian và bộ nhớ).",
    example: "Hash tables offer a classic space-time trade-off.",
    lang: "en-US",
  },
];

type FlashcardState = SimulationParams & {
  title: string;
  lang: string;
  cards: FlashcardEntry[];
  index: number;
  flipped: boolean;
};

const DEFAULTS: FlashcardState = {
  title: "Flashcard Từ vựng & Phát âm",
  lang: "en-US",
  cards: DEFAULT_CARDS,
  index: 0,
  flipped: false,
};

function applyFlashcard(current: FlashcardState, values: SimulationParams): FlashcardState {
  const title = typeof values.title === "string" && values.title.trim() ? values.title.trim().slice(0, 120) : current.title;
  const lang = typeof values.lang === "string" && values.lang.trim() ? values.lang.trim().slice(0, 20) : current.lang;
  const cards = Array.isArray(values.cards) && values.cards.length > 0 ? (values.cards as FlashcardEntry[]) : current.cards;
  const last = Math.max(0, cards.length - 1);
  const index = Math.round(finiteParam(values.index, Math.min(current.index, last), 0, last));
  const flipped = typeof values.flipped === "boolean" ? values.flipped : index !== current.index ? false : current.flipped;
  return { title, lang, cards, index, flipped };
}

export const FlashcardAudioWidget: React.FC<FlashcardAudioWidgetProps> = ({
  dark,
  initialState,
  externalState,
  onStateChange,
}) => {
  const report = (state: FlashcardState) => {
    onStateChange?.({
      ...state,
      totalCards: state.cards.length,
    });
  };
  const [state, update] = useSimulationParams(DEFAULTS, applyFlashcard, initialState, externalState, report);
  const { title, lang: defaultLang, cards, index, flipped } = state;
  const [speaking, setSpeaking] = useState(false);

  const safeIdx = Math.min(Math.max(0, index), cards.length - 1);
  const card = cards[safeIdx];

  const speak = (text: string, lang?: string) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = lang || card.lang || defaultLang;
    utter.rate = 0.92;
    utter.onstart = () => setSpeaking(true);
    utter.onend = () => setSpeaking(false);
    utter.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utter);
  };

  return (
    <div
      className={`h-full w-full flex flex-col p-3 gap-3 text-xs ${
        dark ? "bg-slate-950 text-slate-100" : "bg-slate-50 text-slate-900"
      }`}
    >
      <div className="flex items-center justify-between gap-2 shrink-0">
        <div>
          <div className="font-semibold text-sm">{title}</div>
          <div className="opacity-70 text-[11px]">
            Thẻ {safeIdx + 1}/{cards.length} · Bấm vào thẻ để lật mặt
          </div>
        </div>
        <button
          type="button"
          onClick={() => speak(flipped && card.example ? card.example : card.front, card.lang)}
          disabled={speaking}
          className="studio-button studio-button-sm studio-primary"
          title="Đọc phát âm bằng giọng trình duyệt"
        >
          <Volume2 size={14} />
          <span>{speaking ? "Đang đọc…" : "Nghe phát âm"}</span>
        </button>
      </div>

      <button
        type="button"
        onClick={() => update((prev) => applyFlashcard(prev, { flipped: !prev.flipped }))}
        className={`flex-1 min-h-[180px] rounded-xl border-2 p-5 flex flex-col items-center justify-center text-center transition-colors shadow-sm ${
          flipped
            ? dark
              ? "bg-emerald-950/35 border-emerald-700/70"
              : "bg-emerald-50 border-emerald-300"
            : dark
            ? "bg-slate-900 border-slate-700 hover:border-blue-500"
            : "bg-white border-slate-200 hover:border-blue-400"
        }`}
      >
        {!flipped ? (
          <div className="space-y-2">
            <div className="text-[10px] uppercase tracking-wider font-semibold opacity-60">Mặt trước</div>
            <div className="text-2xl font-bold tracking-tight">{card.front}</div>
            {card.phonetic && <div className="text-sm font-mono opacity-75">{card.phonetic}</div>}
          </div>
        ) : (
          <div className="space-y-2.5 max-w-md">
            <div className="text-[10px] uppercase tracking-wider font-semibold text-emerald-600 dark:text-emerald-400">
              Nghĩa & Ví dụ
            </div>
            <div className="text-base font-semibold leading-snug">{card.back}</div>
            {card.example && (
              <div
                className={`text-xs italic p-2 rounded-lg border ${
                  dark ? "bg-slate-900/70 border-slate-700 text-slate-200" : "bg-white/90 border-emerald-200 text-slate-700"
                }`}
              >
                “{card.example}”
              </div>
            )}
          </div>
        )}
      </button>

      <div className="flex items-center justify-between gap-2 shrink-0">
        <button
          type="button"
          disabled={safeIdx <= 0}
          onClick={() => update((prev) => applyFlashcard(prev, { index: prev.index - 1 }))}
          className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1 disabled:opacity-40 ${
            dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-300 bg-white hover:bg-slate-100"
          }`}
        >
          <ChevronLeft size={14} /> Trước
        </button>
        <button
          type="button"
          onClick={() => update((prev) => applyFlashcard(prev, { flipped: !prev.flipped }))}
          className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1.5 ${
            dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-300 bg-white hover:bg-slate-100"
          }`}
        >
          <RotateCw size={13} /> Lật thẻ
        </button>
        <button
          type="button"
          disabled={safeIdx >= cards.length - 1}
          onClick={() => update((prev) => applyFlashcard(prev, { index: prev.index + 1 }))}
          className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1 disabled:opacity-40 ${
            dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-300 bg-white hover:bg-slate-100"
          }`}
        >
          Tiếp <ChevronRight size={14} />
        </button>
      </div>
    </div>
  );
};
