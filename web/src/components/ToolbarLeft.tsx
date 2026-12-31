import { useEffect, useRef, useState } from "react";
import {
  ArrowDownToLine, ArrowRight, ArrowUpToLine, Circle, CircleHelp, Eraser, Hand, Highlighter,
  Lasso, Lock, Minus, MousePointer2, Pen, Pipette, Settings2, Sigma, Square, StickyNote, Type, Unlock,
} from "lucide-react";
import type { ToolType } from "../types";

const tools = [
  { id: "select", name: "Chọn", key: "V", icon: MousePointer2 },
  { id: "pan", name: "Kéo bảng", key: "H", icon: Hand },
  { id: "pen", name: "Bút", key: "P", icon: Pen },
  { id: "eraser", name: "Tẩy", key: "E", icon: Eraser },
  { id: "question_pen", name: "Bút hỏi AI", key: "Q", icon: CircleHelp },
  { id: "highlighter", name: "Tô sáng", key: "G", icon: Highlighter },
  { id: "lasso", name: "Khoanh vùng", key: "L", icon: Lasso },
  { id: "rect", name: "Chữ nhật", key: "R", icon: Square },
  { id: "circle", name: "Hình tròn", key: "O", icon: Circle },
  { id: "line", name: "Đường thẳng", key: "N", icon: Minus },
  { id: "arrow", name: "Mũi tên", key: "A", icon: ArrowRight },
  { id: "text", name: "Văn bản", key: "T", icon: Type },
  { id: "formula", name: "Công thức", key: "F", icon: Sigma },
  { id: "sticky", name: "Ghi chú", key: "S", icon: StickyNote },
  { id: "marker", name: "Bút đậm", key: "M", icon: Pipette },
  { id: "laser", name: "Con trỏ laser", key: "K", icon: Circle },
] as const;

const colors = [
  ["#0f172a", "Đen"], ["#f8fafc", "Trắng"], ["#2563eb", "Xanh dương"],
  ["#16a34a", "Xanh lá"], ["#dc2626", "Đỏ"], ["#ea580c", "Cam"], ["#7c3aed", "Tím"],
];

export function boardToolName(tool: ToolType) {
  return tools.find((item) => item.id === tool)?.name || "Chọn";
}

interface ToolbarLeftProps {
  tool: ToolType;
  color: string;
  strokeWidth: number;
  dashed: boolean;
  fillEnabled: boolean;
  selectedCount: number;
  selectedLocked: boolean;
  onSelectTool: (tool: ToolType) => void;
  onSelectColor: (color: string) => void;
  onChangeWidth: (width: number) => void;
  onToggleDashed: () => void;
  onToggleFill: () => void;
  onToggleLock: () => void;
  onBringFront: () => void;
  onSendBack: () => void;
}

export function ToolbarLeft({
  tool, color, strokeWidth, dashed, fillEnabled, selectedCount, selectedLocked, onSelectTool,
  onSelectColor, onChangeWidth, onToggleDashed, onToggleFill, onToggleLock, onBringFront, onSendBack,
}: ToolbarLeftProps) {
  const [expanded, setExpanded] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!expanded) return;
    const closeOutside = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) setExpanded(false);
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [expanded]);

  const primary = tools.filter((item, index) => index < 5 || item.id === "text");
  const additional = tools.filter((item) => !primary.includes(item));
  const activeExtra = additional.some((item) => item.id === tool);
  const renderTool = ({ id, name, icon: Icon, key }: (typeof tools)[number]) => (
    <button type="button" className="studio-icon" key={id} title={`${name} (${key})`}
      aria-label={name} aria-pressed={tool === id} onClick={() => {
        onSelectTool(id);
        if (additional.some((item) => item.id === id)) {
          setExpanded(false);
          ref.current?.querySelector<HTMLButtonElement>(".studio-style-trigger")?.focus();
        }
      }}>
      <Icon size={19} strokeWidth={1.7} />
    </button>
  );
  return (
    <div className="studio-tools" ref={ref} onKeyDown={(event) => {
      if (event.key !== "Escape" || !expanded) return;
      event.preventDefault();
      setExpanded(false);
      ref.current?.querySelector<HTMLButtonElement>("[aria-controls=board-tool-settings]")?.focus();
    }}>
      <nav className="studio-tool-rail" aria-label="Công cụ bảng trắng">
        <div className="studio-tool-strip">{primary.map(renderTool)}</div>
        <button type="button" className="studio-icon studio-style-trigger" aria-label="Thêm công cụ và kiểu nét"
          aria-expanded={expanded} data-selected={activeExtra} aria-controls="board-tool-settings"
          title="Thêm công cụ và kiểu nét" onClick={() => setExpanded(!expanded)}>
          <Settings2 size={19} strokeWidth={1.7} />
          <span style={{ background: color }} />
        </button>
      </nav>
      {expanded && (
        <section className="studio-popover studio-tool-settings" id="board-tool-settings" aria-label="Công cụ và kiểu nét">
          <h2>Công cụ khác</h2>
          <div className="studio-tool-grid">{additional.map(renderTool)}</div>
          <h2>Màu nét</h2>
          <div className="studio-swatches">
            {colors.map(([hex, label]) => (
              <button type="button" key={hex} title={label} aria-label={label} aria-pressed={hex === color}
                className="studio-swatch" style={{ background: hex }} onClick={() => onSelectColor(hex)} />
            ))}
            <input type="color" aria-label="Màu tùy chọn" value={color} onChange={(event) => onSelectColor(event.target.value)} />
          </div>
          <label className="studio-stroke-width">
            <span>Độ dày</span><output>{strokeWidth} px</output>
            <input type="range" min={1} max={14} step={0.5} value={strokeWidth}
              onChange={(event) => onChangeWidth(Number(event.target.value))} />
          </label>
          <div className="studio-tool-options">
            <button type="button" className="studio-button" aria-pressed={dashed} onClick={onToggleDashed}>Nét đứt</button>
            <button type="button" className="studio-button" aria-pressed={fillEnabled} onClick={onToggleFill}>Tô nền</button>
          </div>
          {selectedCount > 0 && (
            <div className="studio-tool-options studio-layer-options">
              <button type="button" className="studio-icon" onClick={onToggleLock} aria-pressed={selectedLocked} aria-label={selectedLocked ? "Mở khóa" : "Khóa đối tượng"} title={selectedLocked ? "Mở khóa" : "Khóa đối tượng"}>
                {selectedLocked ? <Lock size={17} /> : <Unlock size={17} />}
              </button>
              <button type="button" className="studio-icon" onClick={onBringFront} aria-label="Đưa lên trước" title="Đưa lên trước"><ArrowUpToLine size={17} /></button>
              <button type="button" className="studio-icon" onClick={onSendBack} aria-label="Đưa xuống sau" title="Đưa xuống sau"><ArrowDownToLine size={17} /></button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
