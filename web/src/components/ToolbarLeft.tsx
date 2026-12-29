import React from "react";
import {
  ArrowRight,
  Brush,
  Circle,
  Eraser,
  Hand,
  HelpCircle,
  Highlighter,
  Lasso,
  Minus,
  MousePointer2,
  Pen,
  Sigma,
  Sparkles,
  Square,
  StickyNote,
  Type,
} from "lucide-react";
import type { ToolType } from "../types";

const COLORS = [
  { hex: "#0f172a", label: "Đen (Nội dung chính)" },
  { hex: "#2563eb", label: "Xanh dương (Giải thích)" },
  { hex: "#16a34a", label: "Xanh lá (Đúng)" },
  { hex: "#dc2626", label: "Đỏ (Lỗi cần chú ý)" },
  { hex: "#ea580c", label: "Cam (Đang phân tích)" },
  { hex: "#7c3aed", label: "Tím (Công thức quan trọng)" },
];

const TOOLS: Array<{ id: ToolType; label: string; shortcut: string; icon: React.ReactNode }> = [
  { id: "select", label: "Chọn vùng / đối tượng", shortcut: "V", icon: <MousePointer2 size={17} /> },
  { id: "lasso", label: "Khoanh vùng (Lasso)", shortcut: "L", icon: <Lasso size={17} /> },
  { id: "pan", label: "Di chuyển bảng", shortcut: "H", icon: <Hand size={17} /> },
  { id: "pen", label: "Bút viết", shortcut: "P", icon: <Pen size={17} /> },
  { id: "marker", label: "Bút dạ (Marker)", shortcut: "M", icon: <Brush size={17} /> },
  { id: "highlighter", label: "Highlight", shortcut: "G", icon: <Highlighter size={17} /> },
  { id: "question_pen", label: "Bút hỏi AI (khoanh để hỏi)", shortcut: "Q", icon: <HelpCircle size={17} /> },
  { id: "eraser", label: "Tẩy", shortcut: "E", icon: <Eraser size={17} /> },
  { id: "laser", label: "Con trỏ laser", shortcut: "K", icon: <Sparkles size={17} /> },
  { id: "rect", label: "Hình chữ nhật", shortcut: "R", icon: <Square size={17} /> },
  { id: "circle", label: "Hình tròn / elip", shortcut: "O", icon: <Circle size={17} /> },
  { id: "line", label: "Đường thẳng", shortcut: "N", icon: <Minus size={17} /> },
  { id: "arrow", label: "Mũi tên", shortcut: "A", icon: <ArrowRight size={17} /> },
  { id: "text", label: "Văn bản", shortcut: "T", icon: <Type size={17} /> },
  { id: "formula", label: "Công thức (KaTeX)", shortcut: "F", icon: <Sigma size={17} /> },
  { id: "sticky", label: "Ghi chú dán", shortcut: "S", icon: <StickyNote size={17} /> },
];

interface ToolbarLeftProps {
  tool: ToolType;
  color: string;
  strokeWidth: number;
  dark: boolean;
  onSelectTool: (t: ToolType) => void;
  onSelectColor: (c: string) => void;
  onChangeWidth: (w: number) => void;
}

export const ToolbarLeft: React.FC<ToolbarLeftProps> = ({
  tool,
  color,
  strokeWidth,
  dark,
  onSelectTool,
  onSelectColor,
  onChangeWidth,
}) => {
  return (
    <aside
      className={`w-12 py-2 flex flex-col items-center gap-1 border-r shrink-0 z-20 overflow-y-auto ${
        dark ? "bg-slate-900 border-slate-700 text-slate-200" : "bg-white border-slate-200 text-slate-700"
      }`}
    >
      {TOOLS.map((t) => {
        const active = tool === t.id;
        return (
          <button
            key={t.id}
            onClick={() => onSelectTool(t.id)}
            title={`${t.label} (${t.shortcut})`}
            className={`w-9 h-9 rounded-lg flex items-center justify-center transition ${
              active
                ? "bg-blue-600 text-white shadow-sm"
                : t.id === "question_pen"
                ? dark
                  ? "text-amber-400 hover:bg-amber-950/50"
                  : "text-amber-600 hover:bg-amber-50"
                : dark
                ? "hover:bg-slate-800"
                : "hover:bg-slate-100"
            }`}
          >
            {t.icon}
          </button>
        );
      })}

      <div className="w-7 h-px bg-slate-300/60 my-1" />

      <div className="flex flex-col gap-1.5 items-center">
        {COLORS.map((c) => (
          <button
            key={c.hex}
            onClick={() => onSelectColor(c.hex)}
            title={c.label}
            className={`w-5 h-5 rounded-full border transition ${
              color === c.hex ? "ring-2 ring-blue-500 ring-offset-1 scale-110" : "border-slate-300"
            }`}
            style={{ backgroundColor: c.hex }}
          />
        ))}
      </div>

      <div className="w-7 h-px bg-slate-300/60 my-1.5" />

      <div className="flex flex-col items-center gap-1" title={`Độ dày nét: ${strokeWidth}px`}>
        <input
          type="range"
          min={1}
          max={14}
          step={0.5}
          value={strokeWidth}
          onChange={(e) => onChangeWidth(parseFloat(e.target.value))}
          className="w-9 accent-blue-600 cursor-pointer"
        />
        <span className="text-[10px] opacity-70">{strokeWidth}px</span>
      </div>
    </aside>
  );
};
