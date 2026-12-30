import React, { useMemo, useState } from "react";
import { Button, Input, Modal, Select } from "./ui";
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
    <Modal open={open} onClose={onClose} title="Chèn đồ thị" maxWidthClass="max-w-2xl"
      footer={<>
        <Button onClick={onClose}>Hủy</Button>
        <Button variant="primary" disabled={!spec} onClick={() => { if (spec) { onInsert(spec); onClose(); } }}>Chèn lên bảng</Button>
      </>}>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
          <label>
            <span className="block mb-0.5 font-medium">Tiêu đề đồ thị</span>
            <Input size="sm" value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            <span className="block mb-0.5 font-medium">Loại biểu đồ</span>
            <Select<"line" | "area" | "bar">
              label="Loại biểu đồ" value={kind} onValueChange={setKind}
              options={[
                { value: "line", label: "Đường" },
                { value: "area", label: "Miền" },
                { value: "bar", label: "Cột" },
              ]}
            />
          </label>
          <label>
            <span className="block mb-0.5 font-medium text-blue-500">f(x) =</span>
            <Input size="sm" value={expr1} onChange={(e) => setExpr1(e.target.value)} className="font-mono" />
          </label>
          <label>
            <span className="block mb-0.5 font-medium text-orange-500">g(x) = (tùy chọn)</span>
            <Input size="sm" value={expr2} onChange={(e) => setExpr2(e.target.value)} className="font-mono" />
          </label>
          <div className="grid grid-cols-3 gap-2 md:col-span-2">
            <label><span className="block mb-0.5">xMin</span><Input size="sm" type="number" step="0.5" value={xMin} onChange={(e) => setXMin(Number(e.target.value))} /></label>
            <label><span className="block mb-0.5">xMax</span><Input size="sm" type="number" step="0.5" value={xMax} onChange={(e) => setXMax(Number(e.target.value))} /></label>
            <label><span className="block mb-0.5">Số điểm</span><Input size="sm" type="number" min={20} max={400} value={samples} onChange={(e) => setSamples(Number(e.target.value))} /></label>
          </div>
        </div>

        <div className="studio-preview-surface h-56 mt-3 overflow-hidden">
          {spec ? (
            <PlotWidget spec={spec} dark={dark} />
          ) : (
            <div className="w-full h-full flex items-center justify-center text-xs text-red-500">{error}</div>
          )}
        </div>

    </Modal>
  );
};
