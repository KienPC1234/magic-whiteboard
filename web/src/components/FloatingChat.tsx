import React, { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Loader2,
  Paperclip,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  X,
} from "lucide-react";

export interface ChatMessage {
  id: string;
  sessionId: string;
  requestId?: string | null;
  role: "user" | "assistant" | "system";
  content: string;
  status: string;
  durationSeconds?: number | null;
  error?: string | null;
  createdAt: string;
}

export interface AgentSnapshot {
  sessionId: string;
  conversationId?: string | null;
  pid?: number | null;
  running: boolean;
  status: string;
  statusMessage: string;
  activeRequestId?: string | null;
  queueLength: number;
  lastError?: string | null;
}

interface FloatingChatProps {
  messages: ChatMessage[];
  agent: AgentSnapshot | null;
  selectionSummary: string | null;
  dark: boolean;
  rightInset?: number;
  onSend: (prompt: string) => void;
  onCancel: () => void;
  onClearSelection: () => void;
  onRetryLast: () => void;
  onAttachFile: () => void;
}

export const FloatingChat: React.FC<FloatingChatProps> = ({
  messages,
  agent,
  selectionSummary,
  dark,
  rightInset = 0,
  onSend,
  onCancel,
  onClearSelection,
  onRetryLast,
  onAttachFile,
}) => {
  const [input, setInput] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const endRef = useRef<HTMLDivElement>(null);

  const isBusy = Boolean(
    agent &&
      [
        "CONNECTING",
        "READING_BOARD",
        "PROCESSING",
        "CALCULATING",
        "WRITING",
        "GENERATING_VISUAL",
        "RENDERING_FORMULA",
        "CREATING_SIMULATION",
        "RUNNING_PYTHON",
        "CHECKING_RESULT",
        "EXPORTING_DOCUMENT",
        "RECONNECTING",
      ].includes(agent.status)
  );

  useEffect(() => {
    if (!isBusy) {
      setElapsed(0);
      return;
    }
    const start = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 500);
    return () => window.clearInterval(timer);
  }, [isBusy, agent?.activeRequestId]);

  useEffect(() => {
    if (expanded) endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, expanded]);

  const submit = () => {
    const t = input.trim();
    if (!t) return;
    onSend(t);
    setInput("");
    setExpanded(true);
  };

  return (
    <div
      className={`fixed bottom-3 z-30 w-[560px] min-w-[280px] rounded-2xl border shadow-2xl transition-all ${
        dark ? "bg-slate-900/95 border-slate-700 text-slate-100" : "bg-white/95 border-slate-200 text-slate-900"
      }`}
      style={{
        backdropFilter: "blur(10px)",
        left: `calc(50% - ${Math.round(rightInset / 2)}px)`,
        transform: "translateX(-50%)",
        maxWidth: `calc(100vw - ${rightInset + 96}px)`,
      }}
      onPointerDown={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
    >
      {/* Honest real-time activity status bar */}
      <div
        className={`px-3 py-1.5 flex items-center justify-between gap-2 text-[11px] border-b ${
          dark ? "border-slate-700/80" : "border-slate-200/80"
        }`}
      >
        <div className="flex items-center gap-1.5 min-w-0">
          {isBusy ? (
            <Loader2 size={12} className="animate-spin text-blue-500 shrink-0" />
          ) : (
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${
                agent?.status === "ERROR"
                  ? "bg-red-500"
                  : agent?.status === "WAITING_APPROVAL"
                  ? "bg-amber-500"
                  : agent?.running
                  ? "bg-emerald-500"
                  : "bg-slate-400"
              }`}
            />
          )}
          <span className="truncate font-medium">
            {agent?.statusMessage || "Chưa kết nối phiên agy — gửi tin để tự khởi động."}
          </span>
          {isBusy && elapsed >= 2 && <span className="opacity-60 font-mono shrink-0">({elapsed}s)</span>}
          {agent && agent.queueLength > 0 && (
            <span className="px-1.5 py-0.2 rounded bg-amber-500/15 text-amber-600 text-[10px] shrink-0">
              +{agent.queueLength} chờ
            </span>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {agent?.pid && (
            <span className="text-[10px] opacity-50 font-mono hidden sm:inline" title={`Conversation: ${agent.conversationId || ""}`}>
              PID {agent.pid}
            </span>
          )}
          <button
            onClick={() => setExpanded((v) => !v)}
            className="p-0.5 rounded hover:bg-slate-500/15"
            title={expanded ? "Thu gọn lịch sử chat" : "Mở lịch sử chat"}
          >
            {expanded ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
          </button>
        </div>
      </div>

      {/* Collapsible chat history */}
      {expanded && (
        <div className="max-h-56 overflow-y-auto px-3 py-2 space-y-2 text-xs">
          {messages.length === 0 ? (
            <p className="text-center opacity-60 py-4">Bắt đầu hỏi giáo viên AI ngay tại đây — không cần quay lại terminal.</p>
          ) : (
            messages.slice(-24).map((m) => (
              <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
                <div
                  className={`max-w-[88%] rounded-xl px-2.5 py-1.5 whitespace-pre-wrap leading-relaxed ${
                    m.role === "user"
                      ? "bg-blue-600 text-white"
                      : m.status === "error"
                      ? "bg-red-500/15 text-red-600 border border-red-400/40"
                      : dark
                      ? "bg-slate-800 text-slate-100"
                      : "bg-slate-100 text-slate-900"
                  }`}
                >
                  {m.content || (m.status === "streaming" ? "Đang trả lời…" : m.error || "")}
                  {m.status === "cancelled" && <span className="ml-1 opacity-60 text-[10px]">(đã hủy)</span>}
                </div>
              </div>
            ))
          )}
          <div ref={endRef} />
        </div>
      )}

      {/* Attached selection chip */}
      {selectionSummary && (
        <div className="px-3 pt-1.5 flex items-center gap-1.5">
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] bg-blue-500/10 text-blue-600 border border-blue-400/30 max-w-full truncate">
            <Sparkles size={11} />
            <span className="truncate">{selectionSummary}</span>
            <button onClick={onClearSelection} className="hover:text-red-500" title="Hủy vùng chọn">
              <X size={11} />
            </button>
          </span>
        </div>
      )}

      {/* Quick shortcut actions */}
      <div className="px-3 pt-1.5 flex items-center gap-1 flex-wrap">
        {[
          { label: "Tiếp tục bài giảng", prompt: "Tiếp tục bước giảng tiếp theo trên bảng và Lecture Script." },
          { label: "Giải thích dễ hơn", prompt: "Giải thích phần đang học dễ hiểu hơn." },
          { label: "Tạo mô phỏng", prompt: "Hãy tạo hoặc gợi ý mô phỏng trực quan cho phần này trên bảng." },
        ].map((q) => (
          <button
            key={q.label}
            onClick={() => onSend(q.prompt)}
            className={`px-2 py-0.5 rounded-md text-[10px] border transition ${
              dark ? "bg-slate-800 border-slate-700 hover:bg-blue-900/50" : "bg-slate-50 border-slate-200 hover:bg-blue-50"
            }`}
          >
            {q.label}
          </button>
        ))}
        {agent?.status === "ERROR" && (
          <button
            onClick={onRetryLast}
            className="px-2 py-0.5 rounded-md text-[10px] border border-red-400/40 text-red-600 inline-flex items-center gap-1"
          >
            <RotateCcw size={10} /> Thử lại
          </button>
        )}
      </div>

      {/* Input row */}
      <div className="p-2 flex items-end gap-1.5">
        <button
          onClick={onAttachFile}
          className={`p-2 rounded-lg border shrink-0 ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
          title="Đính kèm PDF / ảnh"
        >
          <Paperclip size={14} />
        </button>
        <textarea
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder="Hỏi giáo viên AI (Enter gửi, Shift+Enter xuống dòng)..."
          className={`flex-1 resize-none max-h-24 text-xs px-2.5 py-2 rounded-lg border outline-none ${
            dark ? "bg-slate-800 border-slate-700 focus:border-blue-500" : "bg-white border-slate-300 focus:border-blue-500"
          }`}
        />
        {isBusy ? (
          <button
            onClick={onCancel}
            className="p-2 rounded-lg bg-red-600 text-white hover:bg-red-700 shrink-0"
            title="Dừng tạo phản hồi"
          >
            <Square size={14} />
          </button>
        ) : (
          <button
            onClick={submit}
            className="p-2 rounded-lg bg-blue-600 text-white hover:bg-blue-700 shrink-0"
            title="Gửi câu hỏi"
          >
            {messages.length === 0 ? <Play size={14} /> : <Send size={14} />}
          </button>
        )}
      </div>
    </div>
  );
};
