import { useEffect, useRef, useState } from "react";
import { type SimulationParams, useSimulationParams } from "./useSimulationParams";

type PlotlyState = SimulationParams & {
  title: string;
  data: Array<Record<string, unknown>>;
  layout: Record<string, unknown>;
};

const DEFAULTS: PlotlyState = {
  title: "",
  data: [],
  layout: {},
};

function apply(current: PlotlyState, patch: SimulationParams): PlotlyState {
  return {
    title: typeof patch.title === "string" ? patch.title : current.title,
    data: Array.isArray(patch.data) ? (patch.data as Array<Record<string, unknown>>).slice(0, 16) : current.data,
    layout: patch.layout && typeof patch.layout === "object" ? (patch.layout as Record<string, unknown>) : current.layout,
  };
}

interface PlotlyWidgetProps {
  dark: boolean;
  externalState?: SimulationParams;
  initialState?: SimulationParams;
  onStateChange?: (state: Record<string, unknown>) => void;
}

export function PlotlyWidget({ dark, externalState, initialState, onStateChange }: PlotlyWidgetProps) {
  const [params] = useSimulationParams(DEFAULTS, apply, initialState, externalState, onStateChange);
  const hostRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const el = hostRef.current;
    if (!el || params.data.length === 0) return;
    let cancelled = false;
    let plotlyMod: typeof import("plotly.js-dist-min") | null = null;

    const renderPlot = async () => {
      try {
        plotlyMod = await import("plotly.js-dist-min");
        if (cancelled || !hostRef.current) return;
        const Plotly = (plotlyMod as { default?: typeof import("plotly.js-dist-min") }).default || plotlyMod;
        const bg = dark ? "#0f172a" : "#ffffff";
        const fg = dark ? "#e2e8f0" : "#0f172a";
        const gridColor = dark ? "rgba(148,163,184,0.22)" : "rgba(15,23,42,0.12)";
        const mergedLayout = {
          autosize: true,
          margin: { l: 48, r: 24, t: params.title ? 38 : 16, b: 44 },
          paper_bgcolor: bg,
          plot_bgcolor: bg,
          font: { color: fg, size: 11 },
          xaxis: { gridcolor: gridColor, zerolinecolor: gridColor },
          yaxis: { gridcolor: gridColor, zerolinecolor: gridColor },
          scene: {
            bgcolor: bg,
            xaxis: { gridcolor: gridColor, color: fg },
            yaxis: { gridcolor: gridColor, color: fg },
            zaxis: { gridcolor: gridColor, color: fg },
          },
          ...params.layout,
        };
        await Plotly.react(hostRef.current, params.data, mergedLayout, {
          responsive: true,
          displaylogo: false,
          modeBarButtonsToRemove: ["sendDataToCloud", "lasso2d", "select2d"],
        });
        setError(null);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Không vẽ được biểu đồ Plotly.");
        }
      }
    };

    void renderPlot();

    const observer = new ResizeObserver(() => {
      if (hostRef.current && plotlyMod) {
        const Plotly = (plotlyMod as { default?: typeof import("plotly.js-dist-min") }).default || plotlyMod;
        Plotly.Plots.resize(hostRef.current);
      }
    });
    observer.observe(el);

    return () => {
      cancelled = true;
      observer.disconnect();
      if (hostRef.current && plotlyMod) {
        const Plotly = (plotlyMod as { default?: typeof import("plotly.js-dist-min") }).default || plotlyMod;
        Plotly.purge(hostRef.current);
      }
    };
  }, [params, dark]);

  return (
    <section className="studio-native flex flex-col h-full min-h-0" aria-label={params.title || "Plotly"}>
      {params.title && (
        <div className="px-3 py-1.5 border-b border-slate-200 dark:border-slate-700/70 text-xs font-semibold text-slate-900 dark:text-slate-100">
          {params.title}
        </div>
      )}
      {error && (
        <p role="alert" className="px-3 py-1.5 text-xs text-rose-600 dark:text-rose-400">
          {error}
        </p>
      )}
      <div ref={hostRef} className="flex-1 min-h-[220px] w-full" />
    </section>
  );
}
