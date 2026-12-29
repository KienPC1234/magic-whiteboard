import React, { useState } from "react";
import { Send, Sparkles, Trash2, X } from "lucide-react";

const QUICK_ACTIONS = [
  { type: "explain", label: "Giải thích", prompt: "Giải thích chỗ này giúp mình." },
  { type: "why", label: "Tại sao?", prompt: "Tại sao lại có bước/kết quả này?" },
  { type: "simpler", label: "Dễ hơn", prompt: "Giải thích phần này dễ hiểu hơn." },
  { type: "prove", label: "Chứng minh", prompt: "Chứng minh công thức hoặc khẳng định trong vùng chọn." },
  { type: "example", label: "Ví dụ", prompt: "Cho mình một ví dụ minh họa cho phần này." },
  { type: "find_error", label: "Tôi sai ở đâu?", prompt: "Kiểm tra giúp mình bài làm trong vùng chọn sai ở đâu?" },
  { type: "hint", label: "Gợi ý", prompt: "Chỉ gợi ý hướng đi tiếp theo, đừng giải hết." },
  { type: "solve_next", label: "Giải tiếp", prompt: "Giải tiếp từ bước này trên bảng bên cạnh." },
];

interface ContextToolbarProps {
  screenX: number;
  screenY: number;
  selectedCount: number;
  dark: boolean;
  onAsk: (actionType: string, prompt: string) => void;
  onDelete: () => void;
  onClose: () => void;
}

export const ContextToolbar: React.FC<ContextToolbarProps> = ({
  screenX,
  screenY,
  selectedCount,
  dark,
  onAsk,
  onDelete,
  onClose,
}) => {
  const [customText, setCustomText] = useState("");
  const clampedX = Math.max(64, Math.min(screenX, window.innerWidth - 460));
  const clampedY = Math.max(58, Math.min(screenY, window.innerHeight - 165));

  return (
    <div
      className={`fixed z-40 rounded-xl shadow-xl border p-2.5 w-[390px] max-w-[92vw] ${
        dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
      }`}
      style={{ left: clampedX, top: clampedY }}
      onMouseDown={(e) => e.stopPropagation()}
    >
      <div className="flex items-center justify-between mb-1.5">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-blue-600">
          <Sparkles size={13} />
          <span>Hỏi AI về vùng chọn ({selectedCount} đối tượng)</span>
        </div>
        <div className="flex items-center gap-1">
          {selectedCount > 0 && (
            <button
              onClick={onDelete}
              className="p-1 rounded hover:bg-red-500/10 text-red-500"
              title="Xóa đối tượng đã chọn"
            >
              <Trash2 size={13} />
            </button>
          )}
          <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/10" title="Đóng">
            <X size={13} />
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-1 mb-2">
        {QUICK_ACTIONS.map((a) => (
          <button
            key={a.type}
            onClick={() => onAsk(a.type, a.prompt)}
            className={`px-2 py-1 rounded-md text-xs border transition ${
              dark
                ? "bg-slate-800 border-slate-700 hover:bg-blue-900/60 hover:border-blue-600"
                : "bg-slate-50 border-slate-200 hover:bg-blue-50 hover:border-blue-400 hover:text-blue-700"
            }`}
          >
            {a.label}
          </button>
        ))}
      </div>

      <form
        className="flex gap-1.5"
        onSubmit={(e) => {
          e.preventDefault();
          const trimmed = customText.trim();
          if (!trimmed) return;
          onAsk("ask", trimmed);
          setCustomText("");
        }}
      >
        <input
          value={customText}
          onChange={(e) => setCustomText(e.target.value)}
          placeholder="Nhập câu hỏi khác về vùng này..."
          className={`flex-1 text-xs px-2.5 py-1.5 rounded-lg border outline-none ${
            dark
              ? "bg-slate-800 border-slate-700 focus:border-blue-500"
              : "bg-white border-slate-300 focus:border-blue-500"
          }`}
        />
        <button
          type="submit"
          className="px-2.5 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium inline-flex items-center gap-1 hover:bg-blue-700"
        >
          <Send size={12} />
          Gửi
        </button>
      </form>
    </div>
  );
};
