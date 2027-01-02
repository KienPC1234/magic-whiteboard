import { useEffect, useRef, useState } from "react";
import functionPlot from "function-plot";
import { type SimulationParams, useSimulationParams } from "./useSimulationParams";

interface FunctionCurve {
  fn?: string;
  x?: string;
  y?: string;
  r?: string;
  fnType?: "linear" | "parametric" | "polar" | "implicit" | "points" | "vector";
  graphType?: "interval" | "polyline" | "scatter";
  color?: string;
  closed?: boolean;
  skipTip?: boolean;
  derivative?: { fn: string; x0?: number; updateOnMouseMove?: boolean };
  secants?: Array<{ x0: number; x1?: number; updateOnMouseMove?: boolean }>;
  range?: [number, number];
  points?: Array<[number, number]>;
  vector?: [number, number];
  offset?: [number, number];
}

interface AnnotationSpec {
  x?: number;
  y?: number;
  text: string;
}

type FunctionPlotState = SimulationParams & {
  title: string;
  xDomain: [number, number];
  yDomain: [number, number];
  xLabel: string;
  yLabel: string;
  grid: boolean;
  disableZoom: boolean;
  data: FunctionCurve[];
  annotations: AnnotationSpec[];
};

const DEFAULTS: FunctionPlotState = {
  title: "",
  xDomain: [-6, 6],
  yDomain: [-4, 4],
  xLabel: "x",
  yLabel: "y",
  grid: true,
  disableZoom: false,
  data: [],
  annotations: [],
};

function toDomain(val: unknown, fallback: [number, number]): [number, number] {
  if (Array.isArray(val) && val.length >= 2) {
    const a = Number(val[0]);
    const b = Number(val[1]);
    if (Number.isFinite(a) && Number.isFinite(b) && a < b) return [a, b];
  }
  return fallback;
}

function apply(current: FunctionPlotState, patch: SimulationParams): FunctionPlotState {
  return {
    title: typeof patch.title === "string" ? patch.title : current.title,
    xDomain: toDomain(patch.xDomain, current.xDomain),
    yDomain: toDomain(patch.yDomain, current.yDomain),
    xLabel: typeof patch.xLabel === "string" ? patch.xLabel : current.xLabel,
    yLabel: typeof patch.yLabel === "string" ? patch.yLabel : current.yLabel,
    grid: typeof patch.grid === "boolean" ? patch.grid : current.grid,
    disableZoom: typeof patch.disableZoom === "boolean" ? patch.disableZoom : current.disableZoom,
    data: Array.isArray(patch.data) ? (patch.data as FunctionCurve[]).slice(0, 16) : current.data,
    annotations: Array.isArray(patch.annotations) ? (patch.annotations as AnnotationSpec[]).slice(0, 20) : current.annotations,
  };
}

interface FunctionPlotWidgetProps {
  dark: boolean;
  externalState?: SimulationParams;
  initialState?: SimulationParams;
  onStateChange?: (state: Record<string, unknown>) => void;
  onRendered?: () => void;
  onFailed?: (error: string) => void;
}

export function FunctionPlotWidget({ dark, externalState, initialState, onStateChange, onRendered, onFailed }: FunctionPlotWidgetProps) {
  const [params] = useSimulationParams(DEFAULTS, apply, initialState, externalState, onStateChange);
  const hostRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [size, setSize] = useState({ width: 520, height: 280 });

  useEffect(() => {
    const el = hostRef.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => {
      const w = Math.max(260, Math.floor(entry.contentRect.width));
      const h = Math.max(190, Math.floor(entry.contentRect.height));
      setSize((prev) => (prev.width === w && prev.height === h ? prev : { width: w, height: h }));
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const target = hostRef.current;
    if (!target) return;
    target.innerHTML = "";
    try {
      if (!params.data.length) throw new Error("Đồ thị chưa có hàm số hoặc điểm.");
      const safeData = params.data.map((d) => ({
        ...d,
        fnType: d.fnType || "linear",
      }));
      functionPlot({
        target,
        width: size.width,
        height: size.height,
        grid: params.grid,
        disableZoom: params.disableZoom,
        xAxis: { label: params.xLabel, domain: params.xDomain },
        yAxis: { label: params.yLabel, domain: params.yDomain },
        annotations: params.annotations,
        data: safeData as Parameters<typeof functionPlot>[0]["data"],
      });
      setError(null);
      onRendered?.();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Không vẽ được đồ thị hàm số.";
      setError(message);
      onFailed?.(message);
    }
  }, [params, size, dark]);

  return (
    <section
      className="studio-native flex flex-col h-full min-h-0"
      aria-label={params.title || "Function Plot"}
      style={{ colorScheme: dark ? "dark" : "light" }}
    >
      {params.title && (
        <div className="px-3 py-1.5 border-b border-slate-200 dark:border-slate-700/70 flex items-center justify-between gap-2 text-xs">
          <span className="font-semibold text-slate-900 dark:text-slate-100">{params.title}</span>
          <span className="text-[10px] text-slate-500 dark:text-slate-400">Cuộn để zoom, kéo để di chuyển</span>
        </div>
      )}
      {error && (
        <p role="alert" className="px-3 py-1.5 text-xs text-rose-600 dark:text-rose-400">
          {error}
        </p>
      )}
      <div
        ref={hostRef}
        className={`flex-1 min-h-[200px] w-full overflow-hidden ${dark ? "bg-slate-900 [&_text]:fill-slate-200 [&_.axis_path]:stroke-slate-400 [&_.axis_line]:stroke-slate-400 [&_.grid_line]:stroke-slate-700" : "bg-white"}`}
      />
    </section>
  );
}
