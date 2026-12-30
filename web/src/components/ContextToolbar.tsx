import { useLayoutEffect, useRef, useState } from "react";
import { Loader2, MessageSquare, Send, Sparkles, X } from "lucide-react";
import type { BBox, Viewport } from "../types";
import type { ChatMessage } from "./ChatSidebar";
import { RichText } from "./RichText";

const QUICK_ACTIONS = [
  { type: "explain", label: "Giải thích", prompt: "Giải thích chỗ này giúp mình." },
  { type: "hint", label: "Gợi ý", prompt: "Chỉ gợi ý hướng đi tiếp theo, đừng giải hết." },
  { type: "find_error", label: "Tìm lỗi", prompt: "Kiểm tra bài làm trong vùng khoanh và chỉ ra chỗ sai nếu có." },
  { type: "solve_next", label: "Giải tiếp trên bảng", prompt: "Giải tiếp từ bước này và viết lời giải trên bảng cạnh vùng chọn." },
];

interface ContextToolbarProps {
  box: BBox;
  viewport: Viewport;
  selectedCount: number;
  turn?: { prompt: string; actionType: string; answer?: ChatMessage; error?: string };
  onAsk: (actionType: string, prompt: string) => void;
  onOpenChat: () => void;
  onClose: () => void;
}

export function ContextToolbar({
  box, viewport, selectedCount, turn, onAsk, onOpenChat, onClose,
}: ContextToolbarProps) {
  const [draft, setDraft] = useState("");
  const panelRef = useRef<HTMLElement>(null);
  const answerRef = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const waiting = Boolean(turn && !turn.error && (!turn.answer || turn.answer.status === "streaming"));
  const answer = turn?.answer;
  const x = viewport.x + box.x * viewport.zoom;
  const y = viewport.y + box.y * viewport.zoom;
  const lowerY = y + box.height * viewport.zoom;

  useLayoutEffect(() => {
    const panel = panelRef.current;
    const bounds = panel?.parentElement;
    if (!panel || !bounds) return;

    const position = () => {
      const margin = 8;
      const { offsetWidth: width, offsetHeight: height } = panel;
      const below = lowerY + margin;
      const above = y - height - margin;
      const preferredY = below + height <= bounds.clientHeight - margin || above < margin ? below : above;
      panel.style.left = `${Math.max(margin, Math.min(x, bounds.clientWidth - width - margin))}px`;
      panel.style.top = `${Math.max(margin, Math.min(preferredY, bounds.clientHeight - height - margin))}px`;
    };

    position();
    const observer = new ResizeObserver(position);
    observer.observe(panel);
    observer.observe(bounds);
    return () => observer.disconnect();
  }, [x, y, lowerY]);

  useLayoutEffect(() => {
    const scroller = answerRef.current;
    if (scroller && atBottom.current) scroller.scrollTop = scroller.scrollHeight;
  }, [answer?.content]);

  const submit = (type: string, prompt: string) => {
    if (waiting || !prompt.trim()) return;
    atBottom.current = true;
    onAsk(type, prompt.trim());
  };

  return (
    <section
      ref={panelRef}
      aria-label="Hỏi AI tại vùng chọn"
      className="studio-context-card"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
        }
      }}
    >
      <header className="flex shrink-0 items-center gap-1">
        <Sparkles size={15} className="shrink-0" />
        <h2 className="min-w-0 flex-1 truncate text-xs font-semibold">
          Hỏi AI {selectedCount > 0 ? `· ${selectedCount} đối tượng` : "· Vùng khoanh"}
        </h2>
        {turn && (
          <button type="button" className="studio-icon" aria-label="Mở cuộc trò chuyện" title="Mở cuộc trò chuyện" onClick={onOpenChat}>
            <MessageSquare size={15} />
          </button>
        )}
        <button type="button" className="studio-icon" aria-label="Đóng câu hỏi trên bảng" onClick={onClose}>
          <X size={16} />
        </button>
      </header>

      {!turn && (
        <div className="flex flex-wrap gap-1">
          {QUICK_ACTIONS.map((action) => (
            <button key={action.type} type="button" className="studio-button"
              onClick={() => submit(action.type, action.prompt)}>
              {action.label}
            </button>
          ))}
        </div>
      )}

      {turn && (
        <>
          <p className="studio-context-prompt truncate" title={turn.prompt}>{turn.prompt}</p>
          <div
            ref={answerRef}
            className="studio-context-answer select-text"
            tabIndex={0}
            aria-label="Phản hồi của giáo viên AI"
            onScroll={(event) => {
              const body = event.currentTarget;
              atBottom.current = body.scrollHeight - body.clientHeight - body.scrollTop < 28;
            }}
          >
            {answer?.content && <RichText text={answer.content} compact />}
            {waiting && !answer?.content && (
              <p role="status" className="flex items-center gap-2">
                <Loader2 size={14} className="animate-spin motion-reduce:animate-none" /> Đang chờ giáo viên AI…
              </p>
            )}
            {(turn.error || answer?.status === "error") && (
              <div className="space-y-1">
                <p role="alert" className="text-red-700 dark:text-red-300">
                  {turn.error || answer?.error || "Chưa nhận được phản hồi."}
                </p>
                <button type="button" className="studio-button" onClick={() => submit(turn.actionType, turn.prompt)}>
                  Gửi lại
                </button>
              </div>
            )}
            {answer?.status === "cancelled" && <p role="status">Đã dừng phản hồi</p>}
          </div>
        </>
      )}

      <form className="flex shrink-0 gap-1" onSubmit={(event) => {
        event.preventDefault();
        if (waiting || !draft.trim()) return;
        submit("ask", draft);
        setDraft("");
      }}>
        <input
          aria-label={turn ? "Hỏi tiếp về vùng này" : "Câu hỏi về vùng chọn"}
          placeholder={turn ? "Hỏi tiếp về vùng này…" : "Nhập câu hỏi về vùng này…"}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
        <button type="submit" className="studio-button studio-primary" disabled={waiting || !draft.trim()} aria-label="Gửi câu hỏi về vùng chọn">
          <Send size={14} />
        </button>
      </form>
    </section>
  );
}
