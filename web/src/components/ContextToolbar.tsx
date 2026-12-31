import { useLayoutEffect, useRef, useState } from "react";
import { Loader2, MessageSquare, Send, Sparkles, X } from "lucide-react";
import type { BBox, Viewport } from "../types";
import type { ChatMessage } from "./ChatSidebar";
import { RichText } from "./RichText";

const explain = { type: "explain", label: "Giải thích", prompt: "Giải thích chỗ này giúp mình." };
const hint = { type: "hint", label: "Gợi ý", prompt: "Chỉ gợi ý hướng đi tiếp theo, đừng giải hết." };
const example = { type: "example", label: "Ví dụ", prompt: "Cho mình một ví dụ cụ thể về phần này." };
const quickActions = {
  formula: [
    { ...explain, label: "Ý nghĩa", prompt: "Giải thích ý nghĩa từng phần của công thức này." },
    { type: "why", label: "Tại sao?", prompt: "Tại sao bước biến đổi hoặc công thức này lại đúng?" },
    example,
  ],
  graph: [
    { ...explain, label: "Phân tích đồ thị", prompt: "Đồ thị này cho thấy điều gì? Hãy giải thích các điểm và đường quan trọng." },
    { type: "predict", label: "Thử thay đổi", prompt: "Nếu thay đổi tham số quan trọng của đồ thị này thì điều gì xảy ra?" },
  ],
  simulation: [
    { ...explain, label: "Giải thích hiện tượng", prompt: "Giải thích hiện tượng với các thông số hiện tại của mô phỏng." },
    { type: "predict", label: "Dự đoán", prompt: "Gợi ý một thay đổi tham số và giải thích điều gì có thể xảy ra." },
  ],
  document: [
    explain,
    { type: "summarize", label: "Tóm tắt", prompt: "Tóm tắt ý chính trong vùng tài liệu này." },
    { type: "visualize", label: "Minh họa", prompt: "Minh họa nội dung vùng tài liệu này bằng hình trên bảng." },
  ],
  student: [
    { type: "find_error", label: "Kiểm tra", prompt: "Kiểm tra bài làm trong vùng chọn và chỉ rõ nếu có bước chưa đúng." },
    hint,
    { type: "solve_next", label: "Giải tiếp", prompt: "Giải tiếp từ bước này và viết lời giải bên cạnh vùng chọn." },
  ],
  concept: [explain, example, hint],
};

export type ContextKind = keyof typeof quickActions;

interface ContextToolbarProps {
  box: BBox;
  viewport: Viewport;
  selectedCount: number;
  kind: ContextKind;
  explanations: Array<{ id: string; title: string; primary: boolean }>;
  turn?: { prompt: string; actionType: string; answer?: ChatMessage; error?: string; cancelled?: boolean };
  onAsk: (actionType: string, prompt: string) => void;
  onCancel: () => void;
  onOpenChat: () => void;
  onOpenExplanation: (id: string) => void;
  onSaveExplanation?: () => void;
  explanationSaved?: boolean;
  onClose: () => void;
}

export function ContextToolbar({
  box, viewport, selectedCount, kind, explanations, turn, onAsk, onCancel, onOpenChat, onOpenExplanation,
  onSaveExplanation, explanationSaved, onClose,
}: ContextToolbarProps) {
  const [draft, setDraft] = useState("");
  const panelRef = useRef<HTMLElement>(null);
  const answerRef = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const cancelled = turn?.cancelled || turn?.answer?.status === "cancelled";
  const waiting = Boolean(turn && !cancelled && !turn.error && (!turn.answer || turn.answer.status === "streaming"));
  const answer = turn?.answer;
  const x = viewport.x + box.x * viewport.zoom;
  const y = viewport.y + box.y * viewport.zoom;
  const lowerY = y + box.height * viewport.zoom;
  const rightX = x + box.width * viewport.zoom;

  useLayoutEffect(() => {
    const panel = panelRef.current;
    const bounds = panel?.parentElement;
    if (!panel || !bounds) return;

    const position = () => {
      const margin = 8;
      const { offsetWidth: width, offsetHeight: height } = panel;
      const below = lowerY + margin;
      const above = y - height - margin;
      const fitsBelow = below + height <= bounds.clientHeight - margin;
      const fitsAbove = above >= margin;
      const right = rightX + margin;
      const left = x - width - margin;
      const sideX = right + width <= bounds.clientWidth - margin ? right : left >= margin ? left : null;
      const useSide = !fitsBelow && !fitsAbove && sideX !== null;
      const preferredY = useSide ? y : fitsBelow || !fitsAbove ? below : above;
      panel.style.left = `${Math.max(margin, Math.min(useSide ? sideX : x, bounds.clientWidth - width - margin))}px`;
      panel.style.top = `${Math.max(margin, Math.min(preferredY, bounds.clientHeight - height - margin))}px`;
    };

    position();
    const observer = new ResizeObserver(position);
    observer.observe(panel);
    observer.observe(bounds);
    return () => observer.disconnect();
  }, [x, y, lowerY, rightX]);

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

      {explanations.length === 1 && (
        <button type="button" className="studio-button studio-primary self-start" title={explanations[0].title}
          onClick={() => onOpenExplanation(explanations[0].id)}>
          Xem giải thích
        </button>
      )}
      {explanations.length > 1 && (
        <div className="studio-context-links" aria-label="Bài giảng liên quan">
          {explanations.map((step) => (
            <button key={step.id} type="button" className={`studio-button${step.primary ? " studio-primary" : ""}`}
              onClick={() => onOpenExplanation(step.id)}>
              {step.title}
            </button>
          ))}
        </div>
      )}
      {!turn && (
        <div className="flex flex-wrap gap-1">
          {quickActions[kind].map((action) => (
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
            {cancelled && <p role="status">Đã dừng phản hồi</p>}
          </div>
          {waiting && <button type="button" className="studio-button self-start" onClick={onCancel}>Dừng</button>}
          {!waiting && answer?.status === "completed" && answer.content && (
            <div className="flex flex-wrap gap-1">
              <button type="button" className="studio-button" onClick={() =>
                submit("write_to_board", "Ghi ý chính của lời giải thích vừa rồi lên bảng, bên cạnh phần mình chọn.")}>
                Ghi lên bảng
              </button>
              {onSaveExplanation && (
                <button type="button" className="studio-button" disabled={explanationSaved} onClick={onSaveExplanation}>
                  {explanationSaved ? "Đã lưu vào bài giảng" : "Lưu vào bài giảng"}
                </button>
              )}
            </div>
          )}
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
