import React, { useMemo, useState } from "react";
import { X } from "lucide-react";
import { PlotWidget, type PlotSpec } from "./widgets/PlotWidget";

interface QuickPlotModalProps {
  open: boolean;
  dark: boolean;
  onInsert: (spec: PlotSpec) => void;
  onClose: () => void;
}

function compileMathExpr(raw: string): ((x: number) => number) | null {
  const sanitized = raw
    .trim()
    .replace(/\bX\b/g, "x")
    .replace(/\^/g, "**")
    .replace(/\b(sin|cos|tan|asin|acos|atan|sqrt|abs|exp|log|pow|min|max|floor|ceil|round)\b/g, "Math.$1")
    .replace(/\bpi\b/gi, "Math.PI")
    .replace(/\be\b/g, "Math.E");
  if (!sanitized) return null;
  if (!/^[0-9x+\-*/().,\sA-Za-z]+$/.test(sanitized)) return null;
  const identifiers = sanitized.match(/[A-Za-z_][A-Za-z0-9_]*/g) ?? [];
  const allowedIds = new Set([
    "x",
    "Math",
    "sin",
    "cos",
    "tan",
    "asin",
    "acos",
    "atan",
    "sqrt",
    "abs",
    "exp",
    "log",
    "pow",
    "min",
    "max",
    "floor",
    "ceil",
    "round",
    "PI",
    "E",
  ]);
  if (identifiers.some((id) => !allowedIds.has(id))) return null;
  try {
    // eslint-disable-next-line no-new-func
    const fn = new Function("x", `"use strict"; return (${sanitized});`) as (x: number) => number;
    const probe = fn(0.5);
    if (typeof probe !== "number") return null;
    return fn;
  } catch {
    return null;
  }
}

export const QuickPlotModal: React.FC<QuickPlotModalProps> = ({ open, dark, onInsert, onClose }) => {
  const [title, setTitle] = useState("Đồ thị hàm số");
  const [expr1, setExpr1] = useState("sin(x)");
  const [expr2, setExpr2] = useState("0.5 * cos(x)");
  const [xMin, setXMin] = useState(-6.28);
  const [xMax, setXMax] = useState(6.28);
  const [samples, setSamples] = useState(120);
  const [kind, setKind] = useState<"line" | "area" | "bar">("line");

  const { spec, error } = useMemo(() => {
    const fn1 = compileMathExpr(expr1);
    if (!fn1) return { spec: null, error: "Biểu thức f(x) không hợp lệ." };
    const has2 = expr2.trim().length > 0;
    const fn2 = has2 ? compileMathExpr(expr2) : null;
    if (has2 && !fn2) return { spec: null, error: "Biểu thức g(x) không hợp lệ." };
    if (xMax <= xMin) return { spec: null, error: "xMax phải lớn hơn xMin." };

    const n = Math.max(20, Math.min(400, samples));
    const data: Array<Record<string, any>> = [];
    for (let i = 0; i <= n; i++) {
      const x = xMin + ((xMax - xMin) * i) / n;
      const row: Record<string, any> = { x: Number(x.toFixed(3)) };
      const y1 = fn1(x);
      row.f = Number.isFinite(y1) && Math.abs(y1) < 1e6 ? Number(y1.toFixed(4)) : null;
      if (fn2) {
        const y2 = fn2(x);
        row.g = Number.isFinite(y2) && Math.abs(y2) < 1e6 ? Number(y2.toFixed(4)) : null;
      }
      data.push(row);
    }

    const series = [
      { key: "f", label: `f(x) = ${expr1.trim()}`, color: "#2563eb", strokeWidth: 2.5 },
      ...(fn2 ? [{ key: "g", label: `g(x) = ${expr2.trim()}`, color: "#ea580c", strokeWidth: 2.2, dashed: true }] : []),
    ];

    return {
      spec: {
        kind,
        title: title.trim() || `f(x) = ${expr1.trim()}`,
        xKey: "x",
        xLabel: "x",
        yLabel: "y",
        series,
        data,
        note: `Miền [${xMin}, ${xMax}], ${n} điểm lấy mẫu (render native Recharts)`,
      } as PlotSpec,
      error: null,
    };
  }, [title, expr1, expr2, xMin, xMax, samples, kind]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/45 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div
        className={`w-full max-w-2xl rounded-2xl border shadow-2xl p-4 flex flex-col gap-3 ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between">
          <div>
            <h3 className="font-semibold text-sm">Chèn đồ thị hàm số trực tiếp (JS / Recharts)</h3>
            <p className="text-[11px] opacity-65">Hỗ trợ: sin, cos, tan, sqrt, abs, exp, log, pow, ^, pi, e.</p>
          </div>
          <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/15"><X size={16} /></button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
          <label>
            <span className="block mb-0.5 font-medium">Tiêu đề đồ thị</span>
            <input value={title} onChange={(e) => setTitle(e.target.value)} className={`w-full px-2.5 py-1.5 rounded-lg border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`} />
          </label>
          <label>
            <span className="block mb-0.5 font-medium">Loại biểu đồ</span>
            <select value={kind} onChange={(e) => setKind(e.target.value as any)} className={`w-full px-2.5 py-1.5 rounded-lg border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`}>
              <option value="line">Đường (Line)</option>
              <option value="area">Miền (Area)</option>
              <option value="bar">Cột (Bar)</option>
            </select>
          </label>
          <label>
            <span className="block mb-0.5 font-medium text-blue-500">f(x) =</span>
            <input value={expr1} onChange={(e) => setExpr1(e.target.value)} className={`w-full font-mono px-2.5 py-1.5 rounded-lg border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`} />
          </label>
          <label>
            <span className="block mb-0.5 font-medium text-orange-500">g(x) = (tùy chọn)</span>
            <input value={expr2} onChange={(e) => setExpr2(e.target.value)} className={`w-full font-mono px-2.5 py-1.5 rounded-lg border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`} />
          </label>
          <div className="grid grid-cols-3 gap-2 md:col-span-2">
            <label><span className="block mb-0.5">xMin</span><input type="number" step="0.5" value={xMin} onChange={(e) => setXMin(Number(e.target.value))} className={`w-full px-2 py-1 rounded border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`} /></label>
            <label><span className="block mb-0.5">xMax</span><input type="number" step="0.5" value={xMax} onChange={(e) => setXMax(Number(e.target.value))} className={`w-full px-2 py-1 rounded border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`} /></label>
            <label><span className="block mb-0.5">Số điểm</span><input type="number" min={20} max={400} value={samples} onChange={(e) => setSamples(Number(e.target.value))} className={`w-full px-2 py-1 rounded border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`} /></label>
          </div>
        </div>

        <div className={`h-60 rounded-xl border overflow-hidden ${dark ? "border-slate-700" : "border-slate-200"}`}>
          {spec ? (
            <PlotWidget spec={spec} dark={dark} />
          ) : (
            <div className="w-full h-full flex items-center justify-center text-xs text-red-500">{error}</div>
          )}
        </div>

        <div className="flex justify-end gap-2">
          <button onClick={onClose} className="px-3 py-1.5 text-xs rounded-lg border border-slate-400/40">Hủy</button>
          <button
            disabled={!spec}
            onClick={() => { if (spec) { onInsert(spec); onClose(); } }}
            className="px-3.5 py-1.5 text-xs rounded-lg bg-blue-600 text-white font-medium hover:bg-blue-700 disabled:opacity-40"
          >
            Chèn lên bảng
          </button>
        </div>
      </div>
    </div>
  );
};
