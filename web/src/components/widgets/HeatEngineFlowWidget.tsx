import React from "react";

export interface HeatEngineFlowState {
  Q1: number;
  Q2: number;
  T1: number;
  T2: number;
}

interface HeatEngineFlowWidgetProps {
  dark: boolean;
  initialState?: Partial<HeatEngineFlowState>;
  externalState?: Partial<HeatEngineFlowState>;
  onStateChange?: (state: HeatEngineFlowState & { A: number; H: number; Hmax: number; valid: boolean }) => void;
}

const DEFAULTS: HeatEngineFlowState = { Q1: 1000, Q2: 600, T1: 600, T2: 300 };

export const HeatEngineFlowWidget: React.FC<HeatEngineFlowWidgetProps> = ({
  dark,
  initialState,
  externalState,
  onStateChange,
}) => {
  const [state, setState] = React.useState<HeatEngineFlowState>(() => ({
    ...DEFAULTS,
    ...(initialState || {}),
    ...(externalState || {}),
  }));

  React.useEffect(() => {
    if (!externalState) return;
    setState((prev) => {
      const nextQ1 = typeof externalState.Q1 === "number" ? externalState.Q1 : prev.Q1;
      const nextT1 = typeof externalState.T1 === "number" ? externalState.T1 : prev.T1;
      const nextQ2 = Math.min(nextQ1, typeof externalState.Q2 === "number" ? externalState.Q2 : prev.Q2);
      const nextT2 = Math.min(Math.max(210, nextT1 - 20), typeof externalState.T2 === "number" ? externalState.T2 : prev.T2);
      return { Q1: nextQ1, Q2: nextQ2, T1: nextT1, T2: nextT2 };
    });
  }, [externalState]);

  const A = state.Q1 - state.Q2;
  const H = (A / Math.max(1, state.Q1)) * 100;
  const Hmax = (1 - state.T2 / Math.max(1, state.T1)) * 100;
  const valid = H <= Hmax + 1e-6;
  const gap = Hmax - H;

  const update = (patch: Partial<HeatEngineFlowState>) => {
    setState((prev) => {
      const Q1 = patch.Q1 ?? prev.Q1;
      const T1 = patch.T1 ?? prev.T1;
      const Q2 = Math.min(Q1, patch.Q2 ?? prev.Q2);
      const T2 = Math.min(Math.max(210, T1 - 20), patch.T2 ?? prev.T2);
      const next = { Q1, Q2, T1, T2 };
      const nextA = Q1 - Q2;
      const nextH = (nextA / Math.max(1, Q1)) * 100;
      const nextHmax = (1 - T2 / Math.max(1, T1)) * 100;
      onStateChange?.({
        ...next,
        A: nextA,
        H: Number(nextH.toFixed(1)),
        Hmax: Number(nextHmax.toFixed(1)),
        valid: nextH <= nextHmax + 1e-6,
      });
      return next;
    });
  };

  const wQ1 = Math.max(10, (state.Q1 / 2500) * 44);
  const wA = Math.max(4, (A / Math.max(1, state.Q1)) * wQ1);
  const wQ2 = Math.max(4, (state.Q2 / Math.max(1, state.Q1)) * wQ1);

  const cardCls = dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-slate-50 border-slate-200 text-slate-900";
  const btnCls = dark
    ? "bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700"
    : "bg-white border-slate-300 text-slate-700 hover:bg-slate-100";

  return (
    <div className={`w-full h-full overflow-auto p-3 flex flex-col gap-2.5 text-xs ${dark ? "bg-slate-950 text-slate-100" : "bg-white text-slate-900"}`}>
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3 flex-1 min-h-0">
        {/* SVG Sankey + Efficiency Bar */}
        <div className="md:col-span-7 flex flex-col gap-2 min-w-0">
          <div className={`rounded-xl border p-2 ${cardCls}`}>
            <svg viewBox="0 0 460 250" className="w-full h-auto block">
              {/* Top Flow: Hot -> Engine */}
              <line x1="170" y1="54" x2="170" y2="96" stroke="#dc2626" strokeOpacity="0.82" strokeWidth={wQ1} />
              <text x={170 + wQ1 / 2 + 10} y="80" fill={dark ? "#fca5a5" : "#b91c1c"} fontSize="11" fontWeight="700">
                Q₁ = {state.Q1} J (100%)
              </text>

              {/* Right Flow: Engine -> Work */}
              {A > 0 && (
                <line x1="230" y1="126" x2="322" y2="126" stroke="#16a34a" strokeOpacity="0.85" strokeWidth={wA} />
              )}
              <text x="276" y={126 - wA / 2 - 8} textAnchor="middle" fill={dark ? "#86efac" : "#15803d"} fontSize="11" fontWeight="700">
                A = {A} J ({H.toFixed(1)}%)
              </text>

              {/* Bottom Flow: Engine -> Cold */}
              {state.Q2 > 0 && (
                <line x1="170" y1="156" x2="170" y2="198" stroke="#2563eb" strokeOpacity="0.78" strokeWidth={wQ2} />
              )}
              <text x={170 + wQ2 / 2 + 10} y="182" fill={dark ? "#93c5fd" : "#1d4ed8"} fontSize="11" fontWeight="700">
                Q₂ = {state.Q2} J ({((state.Q2 / state.Q1) * 100).toFixed(1)}%)
              </text>

              {/* Hot Reservoir */}
              <rect x="85" y="10" width="170" height="44" rx="10" fill={dark ? "#450a0a" : "#fee2e2"} stroke="#dc2626" strokeWidth="2" />
              <text x="170" y="29" textAnchor="middle" fill={dark ? "#fecaca" : "#0f172a"} fontSize="12" fontWeight="700">Nguồn nóng</text>
              <text x="170" y="45" textAnchor="middle" fill={dark ? "#fca5a5" : "#475569"} fontSize="11" fontWeight="600">T₁ = {state.T1} K</text>

              {/* Engine */}
              <rect x="108" y="96" width="124" height="60" rx="10" fill={dark ? "#451a03" : "#fef3c7"} stroke="#d97706" strokeWidth="2" />
              <text x="170" y="122" textAnchor="middle" fill={dark ? "#fde68a" : "#0f172a"} fontSize="12" fontWeight="700">Động cơ nhiệt</text>
              <text x="170" y="140" textAnchor="middle" fill={dark ? "#fcd34d" : "#475569"} fontSize="10.5">Chất công tác</text>

              {/* Cold Reservoir */}
              <rect x="85" y="198" width="170" height="44" rx="10" fill={dark ? "#172554" : "#dbeafe"} stroke="#2563eb" strokeWidth="2" />
              <text x="170" y="217" textAnchor="middle" fill={dark ? "#bfdbfe" : "#0f172a"} fontSize="12" fontWeight="700">Nguồn lạnh</text>
              <text x="170" y="233" textAnchor="middle" fill={dark ? "#93c5fd" : "#475569"} fontSize="11" fontWeight="600">T₂ = {state.T2} K</text>

              {/* Work Box */}
              <rect x="322" y="98" width="126" height="56" rx="10" fill={dark ? "#052e16" : "#dcfce7"} stroke="#16a34a" strokeWidth="2" />
              <text x="385" y="122" textAnchor="middle" fill={dark ? "#bbf7d0" : "#0f172a"} fontSize="12" fontWeight="700">Công có ích</text>
              <text x="385" y="140" textAnchor="middle" fill={dark ? "#86efac" : "#166534"} fontSize="11.5" fontWeight="700">A = {A} J</text>
            </svg>
          </div>

          {/* Efficiency Bars */}
          <div className={`rounded-xl border p-2.5 space-y-2 ${cardCls}`}>
            {[
              { label: "Nhiệt nhận Q₁", pct: 100, color: "bg-red-500", text: `${state.Q1} J (100%)` },
              { label: "Công có ích A", pct: Math.max(0, Math.min(100, H)), color: "bg-emerald-500", text: `${A} J (${H.toFixed(1)}%)` },
              { label: "Nhiệt thải Q₂", pct: Math.max(0, Math.min(100, (state.Q2 / state.Q1) * 100)), color: "bg-blue-500", text: `${state.Q2} J (${((state.Q2 / state.Q1) * 100).toFixed(1)}%)` },
            ].map((row) => (
              <div key={row.label} className="grid grid-cols-12 items-center gap-2">
                <span className="col-span-4 text-[11px] font-medium opacity-80 truncate">{row.label}</span>
                <div className={`col-span-8 h-5 rounded-md relative overflow-hidden ${dark ? "bg-slate-800" : "bg-slate-200"}`}>
                  <div className={`h-full transition-all duration-150 ${row.color}`} style={{ width: `${row.pct}%` }} />
                  <div
                    className="absolute top-0 bottom-0 w-0.5 bg-amber-500"
                    style={{ left: `${Math.max(0, Math.min(100, Hmax))}%` }}
                    title={`Giới hạn Carnot ${Hmax.toFixed(1)}%`}
                  />
                  <span className={`absolute inset-y-0 left-2 flex items-center text-[10px] font-bold ${dark ? "text-white" : "text-slate-900"}`}>
                    {row.text}
                  </span>
                </div>
              </div>
            ))}
            <div className="text-[10px] text-amber-600 dark:text-amber-400 text-right font-semibold">
              Vạch vàng = Giới hạn Carnot ({Hmax.toFixed(1)}%)
            </div>
          </div>
        </div>

        {/* Controls & Live KPIs */}
        <div className="md:col-span-5 flex flex-col gap-2 min-w-0">
          <div className="flex flex-wrap gap-1">
            <button onClick={() => update({ Q1: 1000, Q2: 600, T1: 600, T2: 300 })} className={`px-2 py-1 rounded-md border text-[10.5px] font-medium ${btnCls}`}>
              Chuẩn (40%)
            </button>
            <button onClick={() => update({ Q1: 1200, Q2: 900, T1: 600, T2: 300 })} className={`px-2 py-1 rounded-md border text-[10.5px] font-medium ${btnCls}`}>
              Động cơ xăng (25%)
            </button>
            <button onClick={() => update({ Q1: 1000, Q2: 300, T1: 800, T2: 300 })} className={`px-2 py-1 rounded-md border text-[10.5px] font-medium ${btnCls}`}>
              Vượt Carnot (70%)
            </button>
          </div>

          <div className={`rounded-xl border p-2.5 space-y-2 ${cardCls}`}>
            <label className="block">
              <div className="flex justify-between mb-0.5"><span className="font-medium">Q₁ nhận vào</span><span className="font-mono font-bold text-red-500">{state.Q1} J</span></div>
              <input type="range" min={200} max={2500} step={50} value={state.Q1} onChange={(e) => update({ Q1: Number(e.target.value) })} className="w-full accent-red-500" />
            </label>
            <label className="block">
              <div className="flex justify-between mb-0.5"><span className="font-medium">Q₂ thải ra</span><span className="font-mono font-bold text-blue-500">{state.Q2} J</span></div>
              <input type="range" min={50} max={state.Q1} step={10} value={state.Q2} onChange={(e) => update({ Q2: Number(e.target.value) })} className="w-full accent-blue-500" />
            </label>
            <div className="border-t border-slate-500/20 pt-2 space-y-2">
              <label className="block">
                <div className="flex justify-between mb-0.5"><span className="font-medium">T₁ nguồn nóng</span><span className="font-mono font-bold">{state.T1} K ({state.T1 - 273}°C)</span></div>
                <input type="range" min={350} max={1200} step={10} value={state.T1} onChange={(e) => update({ T1: Number(e.target.value) })} className="w-full accent-amber-500" />
              </label>
              <label className="block">
                <div className="flex justify-between mb-0.5"><span className="font-medium">T₂ nguồn lạnh</span><span className="font-mono font-bold">{state.T2} K ({state.T2 - 273}°C)</span></div>
                <input type="range" min={200} max={Math.max(210, state.T1 - 20)} step={10} value={state.T2} onChange={(e) => update({ T2: Number(e.target.value) })} className="w-full accent-sky-500" />
              </label>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-1.5">
            <div className={`rounded-lg border p-2 ${cardCls}`}>
              <div className="text-[10px] opacity-65">Công A = Q₁ − Q₂</div>
              <div className="text-sm font-bold text-emerald-500 font-mono">{A} J</div>
            </div>
            <div className={`rounded-lg border p-2 ${cardCls}`}>
              <div className="text-[10px] opacity-65">Hiệu suất H</div>
              <div className="text-sm font-bold text-blue-500 font-mono">{H.toFixed(1)}%</div>
            </div>
            <div className={`rounded-lg border p-2 ${cardCls}`}>
              <div className="text-[10px] opacity-65">Giới hạn Carnot</div>
              <div className="text-sm font-bold text-amber-500 font-mono">{Hmax.toFixed(1)}%</div>
            </div>
            <div className={`rounded-lg border p-2 ${cardCls}`}>
              <div className="text-[10px] opacity-65">Hmax − H</div>
              <div className={`text-sm font-bold font-mono ${valid ? "text-emerald-500" : "text-red-500"}`}>{gap.toFixed(1)}%</div>
            </div>
          </div>

          <div
            className={`rounded-lg border px-2.5 py-2 text-[11px] leading-snug ${
              valid
                ? dark
                  ? "bg-emerald-950/50 border-emerald-700/60 text-emerald-200"
                  : "bg-emerald-50 border-emerald-300 text-emerald-800"
                : dark
                ? "bg-amber-950/50 border-amber-700/60 text-amber-200"
                : "bg-amber-50 border-amber-300 text-amber-900"
            }`}
          >
            {valid
              ? `Hợp lệ nhiệt động lực học: H (${H.toFixed(1)}%) ≤ Hmax (${Hmax.toFixed(1)}%).`
              : `Vi phạm Carnot: H (${H.toFixed(1)}%) > Hmax (${Hmax.toFixed(1)}%) ở T₁=${state.T1} K, T₂=${state.T2} K.`}
          </div>
        </div>
      </div>
    </div>
  );
};
