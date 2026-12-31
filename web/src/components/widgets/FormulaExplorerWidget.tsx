import { useMemo } from "react";
import { PlotWidget, type PlotSpec } from "./PlotWidget";
import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

interface PresetDef {
  label: string;
  values: Record<string, number>;
}

interface PlotConfig {
  xKey: string;
  outputIndex?: number;
  samples?: number;
}

interface SliderDef {
  key: string;
  label: string;
  min: number;
  max: number;
  step: number;
  value: number;
  unit?: string;
}

interface OutputDef {
  label: string;
  expr: string;
  unit?: string;
  digits?: number;
}

type ExplorerState = SimulationParams & {
  title: string;
  formulaNote: string;
  sliders: SliderDef[];
  outputs: OutputDef[];
  presets: PresetDef[];
  plot?: PlotConfig;
  values: Record<string, number>;
};

const DEFAULTS: ExplorerState = {
  title: "",
  formulaNote: "",
  sliders: [],
  outputs: [],
  presets: [],
  plot: undefined,
  values: {},
};

const ALLOWED_MATH = new Set([
  "sin", "cos", "tan", "asin", "acos", "atan", "sqrt", "abs", "exp", "log", "log10", "pow", "min", "max", "floor", "ceil", "round",
]);
const ALLOWED_CONST = new Set(["pi", "e", "PI", "E"]);
const SAFE_KEY = /^[A-Za-z_][A-Za-z0-9_]*$/;

function compileFormula(raw: string, varKeys: string[]): ((vars: Record<string, number>) => number | null) | null {
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > 240) return null;
  if (!/^[0-9A-Za-z_+\-*/^().,\s]+$/.test(trimmed)) return null;

  const varSet = new Set(varKeys);
  const transformed = trimmed
    .replace(/\^/g, "**")
    .replace(/\b([A-Za-z_][A-Za-z0-9_]*)\b/g, (word) => {
      if (varSet.has(word)) return `v.${word}`;
      if (ALLOWED_MATH.has(word)) return `Math.${word}`;
      if (ALLOWED_CONST.has(word)) return `Math.${word.toUpperCase()}`;
      return `__INVALID__${word}`;
    });

  if (transformed.includes("__INVALID__")) return null;
  try {
    // eslint-disable-next-line no-new-func
    const fn = new Function("v", `"use strict"; return (${transformed});`) as (vars: Record<string, number>) => unknown;
    return (vars) => {
      try {
        const res = fn(vars);
        return typeof res === "number" && Number.isFinite(res) ? res : null;
      } catch {
        return null;
      }
    };
  } catch {
    return null;
  }
}

function normalizeSliders(value: unknown): SliderDef[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, 8).flatMap((raw) => {
    if (!raw || typeof raw !== "object") return [];
    const item = raw as Record<string, unknown>;
    const key = typeof item.key === "string" ? item.key.trim() : "";
    if (!SAFE_KEY.test(key) || ALLOWED_MATH.has(key) || ALLOWED_CONST.has(key)) return [];
    const min = typeof item.min === "number" && Number.isFinite(item.min) ? item.min : 0;
    const maxRaw = typeof item.max === "number" && Number.isFinite(item.max) ? item.max : min + 10;
    const max = maxRaw > min ? maxRaw : min + 1;
    const step = typeof item.step === "number" && Number.isFinite(item.step) && item.step > 0 ? item.step : (max - min) / 100;
    const val = finiteParam(item.value, (min + max) / 2, min, max);
    return [{
      key,
      label: typeof item.label === "string" && item.label.trim() ? item.label.trim().slice(0, 80) : key,
      min,
      max,
      step,
      value: val,
      unit: typeof item.unit === "string" ? item.unit.trim().slice(0, 20) : undefined,
    }];
  });
}

function normalizeOutputs(value: unknown): OutputDef[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, 8).flatMap((raw) => {
    if (!raw || typeof raw !== "object") return [];
    const item = raw as Record<string, unknown>;
    if (typeof item.expr !== "string" || !item.expr.trim()) return [];
    const digits = typeof item.digits === "number" && Number.isFinite(item.digits)
      ? Math.max(0, Math.min(6, Math.round(item.digits)))
      : 2;
    return [{
      label: typeof item.label === "string" && item.label.trim() ? item.label.trim().slice(0, 80) : "Kết quả",
      expr: item.expr.trim().slice(0, 240),
      unit: typeof item.unit === "string" ? item.unit.trim().slice(0, 20) : undefined,
      digits,
    }];
  });
}

function normalizePresets(value: unknown): PresetDef[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, 6).flatMap((raw) => {
    if (!raw || typeof raw !== "object") return [];
    const item = raw as Record<string, unknown>;
    const label = typeof item.label === "string" && item.label.trim() ? item.label.trim().slice(0, 48) : "";
    if (!label || !item.values || typeof item.values !== "object" || Array.isArray(item.values)) return [];
    const vals: Record<string, number> = {};
    for (const [k, v] of Object.entries(item.values as Record<string, unknown>)) {
      if (typeof v === "number" && Number.isFinite(v)) vals[k] = v;
    }
    return Object.keys(vals).length > 0 ? [{ label, values: vals }] : [];
  });
}

function normalizePlot(value: unknown): PlotConfig | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const item = value as Record<string, unknown>;
  const xKey = typeof item.xKey === "string" ? item.xKey.trim() : "";
  if (!xKey) return undefined;
  const outputIndex = typeof item.outputIndex === "number" && Number.isFinite(item.outputIndex)
    ? Math.max(0, Math.round(item.outputIndex))
    : 0;
  const samples = typeof item.samples === "number" && Number.isFinite(item.samples)
    ? Math.max(12, Math.min(120, Math.round(item.samples)))
    : 40;
  return { xKey, outputIndex, samples };
}

function applyExplorer(current: ExplorerState, values: SimulationParams): ExplorerState {
  const sliders = normalizeSliders(values.sliders) ?? current.sliders;
  const outputs = normalizeOutputs(values.outputs) ?? current.outputs;
  const presets = normalizePresets(values.presets) ?? current.presets;
  const plot = values.plot === null ? undefined : (normalizePlot(values.plot) ?? current.plot);
  const patchValues = values.values && typeof values.values === "object" && !Array.isArray(values.values)
    ? (values.values as Record<string, unknown>)
    : {};

  const nextValues: Record<string, number> = {};
  for (const s of sliders) {
    const incoming = patchValues[s.key] ?? values[s.key];
    const base = current.values[s.key] ?? s.value;
    nextValues[s.key] = finiteParam(incoming, base, s.min, s.max);
  }

  return {
    title: typeof values.title === "string" ? values.title.trim().slice(0, 120) : current.title,
    formulaNote: typeof values.formulaNote === "string" ? values.formulaNote.trim().slice(0, 400) : current.formulaNote,
    sliders,
    outputs,
    presets,
    plot,
    values: nextValues,
  };
}

interface FormulaExplorerWidgetProps {
  dark: boolean;
  initialState?: SimulationParams;
  externalState?: SimulationParams;
  onStateChange?: (state: SimulationParams) => void;
}

export function FormulaExplorerWidget({ dark, initialState, externalState, onStateChange }: FormulaExplorerWidgetProps) {
  const report = (state: ExplorerState) => {
    onStateChange?.({ ...state.values, title: state.title });
  };
  const [state, update] = useSimulationParams(DEFAULTS, applyExplorer, initialState, externalState, report);

  const varKeys = useMemo(() => state.sliders.map((s) => s.key), [state.sliders]);
  const compiled = useMemo(
    () => state.outputs.map((out) => ({ out, fn: compileFormula(out.expr, varKeys) })),
    [state.outputs, varKeys]
  );

  const plotSpec = useMemo<PlotSpec | null>(() => {
    if (!state.plot) return null;
    const xSlider = state.sliders.find((s) => s.key === state.plot!.xKey);
    const target = compiled[state.plot.outputIndex ?? 0];
    if (!xSlider || !target?.fn) return null;
    const count = state.plot.samples ?? 40;
    const data: Array<Record<string, any>> = [];
    for (let i = 0; i <= count; i++) {
      const xv = xSlider.min + ((xSlider.max - xSlider.min) * i) / count;
      const yv = target.fn({ ...state.values, [xSlider.key]: xv });
      data.push({
        x: Number(xv.toFixed(3)),
        y: yv !== null ? Number(yv.toFixed(target.out.digits ?? 3)) : null,
      });
    }
    return {
      kind: "line",
      title: `${target.out.label} theo ${xSlider.label}`,
      xKey: "x",
      xLabel: xSlider.unit ? `${xSlider.key} (${xSlider.unit})` : xSlider.key,
      yLabel: target.out.unit,
      series: [{ key: "y", label: target.out.label, color: dark ? "#60a5fa" : "#2563eb", strokeWidth: 2.3 }],
      data,
      referenceLines: [
        {
          x: Number((state.values[xSlider.key] ?? xSlider.value).toFixed(3)),
          color: dark ? "#fbbf24" : "#d97706",
          label: `${xSlider.key}`,
        },
      ],
    };
  }, [compiled, dark, state.plot, state.sliders, state.values]);

  if (state.sliders.length === 0 && state.outputs.length === 0) {
    return (
      <p className={`p-4 text-sm ${dark ? "text-slate-300" : "text-slate-600"}`}>
        Chưa có cấu hình tham số. Truyền <code>sliders</code> và <code>outputs</code> để khám phá công thức.
      </p>
    );
  }

  const cardCls = dark ? "bg-slate-900 border-slate-700" : "bg-slate-50 border-slate-200";

  return (
    <div
      className={`h-full w-full flex flex-col p-3 gap-3 text-xs overflow-auto ${
        dark ? "bg-slate-950 text-slate-100" : "bg-white text-slate-900"
      }`}
    >
      {(state.title || state.formulaNote) && (
        <div className="shrink-0 space-y-0.5">
          {state.title && <div className="font-semibold text-sm">{state.title}</div>}
          {state.formulaNote && <div className="opacity-75 font-mono text-[11px]">{state.formulaNote}</div>}
        </div>
      )}

      {compiled.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 shrink-0">
          {compiled.map(({ out, fn }, idx) => {
            const val = fn ? fn(state.values) : null;
            return (
              <div key={`${out.label}-${idx}`} className={`rounded-xl border p-2.5 ${cardCls}`}>
                <div className="text-[11px] opacity-70 truncate">{out.label}</div>
                <div className="mt-0.5 font-mono text-lg font-bold text-blue-600 dark:text-blue-400">
                  {val === null ? "Không xác định" : `${val.toFixed(out.digits ?? 2)}${out.unit ? ` ${out.unit}` : ""}`}
                </div>
                <div className="text-[10px] font-mono opacity-55 truncate">{out.expr}</div>
              </div>
            );
          })}
        </div>
      )}

      {state.presets.length > 0 && (
        <div className="flex flex-wrap gap-1.5 shrink-0">
          {state.presets.map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => update((prev) => applyExplorer(prev, { values: { ...prev.values, ...preset.values } }))}
              className="studio-button studio-button-sm"
            >
              {preset.label}
            </button>
          ))}
        </div>
      )}

      <div className="space-y-2.5">
        {state.sliders.map((slider) => {
          const val = state.values[slider.key] ?? slider.value;
          return (
            <label key={slider.key} className="block space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{slider.label}</span>
                <output className="font-mono opacity-85">
                  {val.toFixed(slider.step < 1 ? 2 : 0)}{slider.unit ? ` ${slider.unit}` : ""}
                </output>
              </div>
              <input
                type="range"
                className="w-full accent-blue-600"
                aria-label={slider.label}
                min={slider.min}
                max={slider.max}
                step={slider.step}
                value={val}
                onChange={(event) => {
                  const next = Number(event.target.value);
                  update((prev) => applyExplorer(prev, { values: { ...prev.values, [slider.key]: next } }));
                }}
              />
              <div className="flex justify-between text-[10px] opacity-50 font-mono">
                <span>{slider.min}</span>
                <span>{slider.max}</span>
              </div>
            </label>
          );
        })}
      </div>

      {plotSpec && (
        <div className={`h-48 shrink-0 rounded-xl border overflow-hidden ${cardCls}`}>
          <PlotWidget spec={plotSpec} dark={dark} />
        </div>
      )}
    </div>
  );
}
