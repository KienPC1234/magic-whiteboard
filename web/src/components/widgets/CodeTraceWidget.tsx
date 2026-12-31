import React, { useEffect, useMemo, useState } from "react";
import { Pause, Play, RotateCcw, SkipBack, SkipForward } from "lucide-react";
import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

export interface TraceStep {
  line: number;
  note?: string;
  vars: Record<string, any>;
}

interface CodeTraceWidgetProps {
  dark: boolean;
  initialState?: SimulationParams;
  externalState?: SimulationParams;
  onStateChange?: (state: SimulationParams) => void;
}

const DEFAULT_CODE = `def binary_search(arr, target):
    left, right = 0, len(arr) - 1
    while left <= right:
        mid = (left + right) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            left = mid + 1
        else:
            right = mid - 1
    return -1`;

const DEFAULT_STEPS: TraceStep[] = [
  { line: 2, note: "Khởi tạo biên tìm kiếm [0, 5] cho mảng [2, 5, 8, 12, 16, 23], target = 16.", vars: { left: 0, right: 5, mid: "-", "arr[mid]": "-" } },
  { line: 4, note: "Tính chỉ số giữa mid = (0 + 5) // 2 = 2.", vars: { left: 0, right: 5, mid: 2, "arr[mid]": 8 } },
  { line: 7, note: "8 < 16 nên loại nửa trái, dịch left = mid + 1 = 3.", vars: { left: 3, right: 5, mid: 2, "arr[mid]": 8 } },
  { line: 4, note: "Tính lại chỉ số giữa mid = (3 + 5) // 2 = 4.", vars: { left: 3, right: 5, mid: 4, "arr[mid]": 16 } },
  { line: 6, note: "arr[4] == 16 khớp mục tiêu, trả về chỉ số 4.", vars: { left: 3, right: 5, mid: 4, "arr[mid]": 16, return: 4 } },
];

type CodeTraceState = SimulationParams & {
  title: string;
  language: string;
  code: string;
  steps: TraceStep[];
  stepIdx: number;
};

const DEFAULTS: CodeTraceState = {
  title: "Binary Search (Tìm kiếm nhị phân)",
  language: "python",
  code: DEFAULT_CODE,
  steps: DEFAULT_STEPS,
  stepIdx: 0,
};

function applyTrace(current: CodeTraceState, values: SimulationParams): CodeTraceState {
  const title = typeof values.title === "string" && values.title.trim() ? values.title.trim().slice(0, 120) : current.title;
  const language = typeof values.language === "string" && values.language.trim() ? values.language.trim().slice(0, 32) : current.language;
  const code = typeof values.code === "string" && values.code.trim() ? values.code : current.code;
  const steps = Array.isArray(values.steps) && values.steps.length > 0 ? (values.steps as TraceStep[]) : current.steps;
  const last = Math.max(0, steps.length - 1);
  const stepIdx = Math.round(finiteParam(values.stepIdx ?? values.index, Math.min(current.stepIdx, last), 0, last));
  return { title, language, code, steps, stepIdx };
}

export const CodeTraceWidget: React.FC<CodeTraceWidgetProps> = ({
  dark,
  initialState,
  externalState,
  onStateChange,
}) => {
  const report = (state: CodeTraceState) => {
    onStateChange?.({
      ...state,
      totalSteps: state.steps.length,
    });
  };
  const [state, update] = useSimulationParams(DEFAULTS, applyTrace, initialState, externalState, report);
  const { title, language, code, steps, stepIdx } = state;

  const lines = useMemo(() => code.replace(/\r\n/g, "\n").split("\n"), [code]);
  const [playing, setPlaying] = useState(false);

  const safeIdx = Math.min(Math.max(0, stepIdx), Math.max(0, steps.length - 1));
  const current = steps[safeIdx];

  useEffect(() => {
    if (!playing) return;
    if (safeIdx >= steps.length - 1) {
      setPlaying(false);
      return;
    }
    const timer = window.setTimeout(() => {
      update((prev) => applyTrace(prev, { stepIdx: prev.stepIdx + 1 }));
    }, 1100);
    return () => window.clearTimeout(timer);
  }, [playing, safeIdx, steps.length, update]);

  const varEntries = Object.entries(current?.vars || {});

  return (
    <div
      className={`h-full w-full flex flex-col text-xs overflow-hidden ${
        dark ? "bg-slate-950 text-slate-100" : "bg-white text-slate-900"
      }`}
    >
      <div
        className={`px-3 py-2 border-b flex items-center justify-between gap-2 shrink-0 ${
          dark ? "border-slate-800 bg-slate-900/80" : "border-slate-200 bg-slate-50"
        }`}
      >
        <div className="min-w-0">
          <div className="font-semibold truncate">{title}</div>
          <div className="opacity-70 text-[11px]">
            Bước {safeIdx + 1}/{steps.length} · Ngôn ngữ: {language}
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => { setPlaying(false); update((prev) => applyTrace(prev, { stepIdx: 0 })); }}
            title="Về đầu"
            className="studio-icon"
          >
            <RotateCcw size={13} />
          </button>
          <button
            type="button"
            disabled={safeIdx <= 0}
            onClick={() => { setPlaying(false); update((prev) => applyTrace(prev, { stepIdx: prev.stepIdx - 1 })); }}
            title="Bước trước"
            className="studio-icon"
          >
            <SkipBack size={13} />
          </button>
          <button
            type="button"
            onClick={() => {
              if (safeIdx >= steps.length - 1) update((prev) => applyTrace(prev, { stepIdx: 0 }));
              setPlaying((p) => !p);
            }}
            className="studio-button studio-button-sm studio-primary"
          >
            {playing ? <Pause size={13} /> : <Play size={13} />}
            <span>{playing ? "Dừng" : "Chạy"}</span>
          </button>
          <button
            type="button"
            disabled={safeIdx >= steps.length - 1}
            onClick={() => { setPlaying(false); update((prev) => applyTrace(prev, { stepIdx: prev.stepIdx + 1 })); }}
            title="Bước tiếp"
            className="studio-icon"
          >
            <SkipForward size={13} />
          </button>
        </div>
      </div>

      <div className="flex-1 min-h-0 grid grid-cols-1 md:grid-cols-[1.35fr_1fr] overflow-hidden">
        <div
          className={`overflow-auto font-mono text-[11.5px] leading-6 py-2 border-b md:border-b-0 md:border-r ${
            dark ? "border-slate-800 bg-slate-950" : "border-slate-200 bg-slate-50/60"
          }`}
        >
          {lines.map((lineText, idx) => {
            const lineNum = idx + 1;
            const active = current?.line === lineNum;
            return (
              <div
                key={lineNum}
                className={`flex px-2.5 transition-colors ${
                  active
                    ? dark
                      ? "bg-blue-500/25 text-blue-100 border-l-2 border-blue-400"
                      : "bg-blue-100 text-blue-950 border-l-2 border-blue-600"
                    : "border-l-2 border-transparent"
                }`}
              >
                <span className="w-7 shrink-0 select-none opacity-45 text-right pr-2">{lineNum}</span>
                <pre className="m-0 whitespace-pre">{lineText || " "}</pre>
              </div>
            );
          })}
        </div>

        <div className="overflow-auto p-3 space-y-3">
          {current?.note && (
            <div
              className={`p-2.5 rounded-lg border leading-relaxed ${
                dark ? "bg-blue-950/30 border-blue-800/60 text-blue-100" : "bg-blue-50 border-blue-200 text-blue-950"
              }`}
            >
              <div className="text-[10px] font-semibold uppercase tracking-wide opacity-75 mb-0.5">
                Giải thích bước {safeIdx + 1}
              </div>
              {current.note}
            </div>
          )}

          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wide opacity-65 mb-1.5">
              Trạng thái biến (Watch)
            </div>
            {varEntries.length === 0 ? (
              <p className="opacity-60">Không có biến nào ở bước này.</p>
            ) : (
              <div className={`rounded-lg border overflow-hidden ${dark ? "border-slate-800" : "border-slate-200"}`}>
                <table className="w-full text-left border-collapse">
                  <thead className={dark ? "bg-slate-900" : "bg-slate-100"}>
                    <tr>
                      <th className="px-2.5 py-1.5 font-semibold">Biến</th>
                      <th className="px-2.5 py-1.5 font-semibold">Giá trị</th>
                    </tr>
                  </thead>
                  <tbody>
                    {varEntries.map(([k, v]) => (
                      <tr key={k} className={`border-t ${dark ? "border-slate-800" : "border-slate-200"}`}>
                        <td className="px-2.5 py-1.5 font-mono text-blue-600 dark:text-blue-400">{k}</td>
                        <td className="px-2.5 py-1.5 font-mono break-all">
                          {typeof v === "object" ? JSON.stringify(v) : String(v)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
