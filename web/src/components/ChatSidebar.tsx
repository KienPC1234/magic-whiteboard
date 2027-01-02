import { useLayoutEffect, useRef, useState } from "react";
import { Loader2, MessageSquarePlus, Paperclip, RotateCcw, Send, Settings2, Square, X } from "lucide-react";
import { RichText } from "./RichText";

export interface AttachedElementRef {
  id: string;
  type: string;
  label: string;
  preview: string;
}

export interface ChatMessage {
  id: string;
  sessionId: string;
  requestId?: string | null;
  role: "user" | "assistant" | "system";
  content: string;
  status: string;
  streamSequence?: number;
  context?: {
    attachedElements?: AttachedElementRef[];
    highlightedText?: string;
    [key: string]: any;
  };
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
  currentTask?: { tool?: string } | null;
  queueLength: number;
  lastError?: string | null;
}

interface ChatSidebarProps {
  messages: ChatMessage[];
  agent: AgentSnapshot | null;
  selectionSummary: string | null;
  ready: boolean;
  visible: boolean;
  onSend: (prompt: string) => Promise<boolean>;
  onCancel: () => Promise<void>;
  onClearSelection: () => void;
  onFocusElement?: (elementId: string) => void;
  onOpenLLMSettings?: () => void;
  onImport: () => void;
  onNewChat: () => Promise<boolean>;
}

export function ChatSidebar({
  messages, agent, selectionSummary, ready, visible, onSend, onCancel,
  onClearSelection, onFocusElement, onOpenLLMSettings, onNewChat, onImport,
}: ChatSidebarProps) {
  const [draft, setDraft] = useState("");
  const [working, setWorking] = useState(false);
  const historyRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const lastMessage = messages[messages.length - 1];
  const lastPrompt = [...messages].reverse().find((message) => message.role === "user")?.content;
  const busy = Boolean(
    agent?.activeRequestId && !["COMPLETED", "CANCELLED", "ERROR", "IDLE"].includes(agent.status)
    || agent?.status === "CONNECTING"
    || (agent?.queueLength && agent.status !== "ERROR")
    || lastMessage?.status === "streaming"
  );

  useLayoutEffect(() => {
    const history = historyRef.current;
    if (visible && history && stickToBottom.current) {
      history.scrollTop = history.scrollHeight;
    }
  }, [messages, visible, busy]);

  const send = async (prompt: string, clearDraft = false) => {
    if (!ready || !prompt.trim() || working) return;
    setWorking(true);
    try {
      stickToBottom.current = true;
      if (await onSend(prompt.trim()) && clearDraft) {
        setDraft((current) => current === prompt ? "" : current);
      }
    } finally {
      setWorking(false);
    }
  };

  return (
    <section aria-label="Trò chuyện với giáo viên AI" className="studio-chat flex h-full min-h-0 min-w-0 flex-col">
      <header className="flex items-center justify-between gap-3 border-b px-4 py-3">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold">Giáo viên AI</h2>
          <p role="status" className="flex items-start gap-1.5 text-xs text-[var(--studio-muted)]">
            {busy && agent?.status !== "WAITING_FOR_STUDENT" && (
              <Loader2 size={13} className="mt-0.5 shrink-0 animate-spin motion-reduce:animate-none" />
            )}
            <span className="line-clamp-2 break-words">
              {ready
                ? agent?.status === "WAITING_FOR_STUDENT"
                  ? "Đang chờ bạn trả lời…"
                  : agent?.statusMessage || "Sẵn sàng nhận câu hỏi"
                : "Đang tải cuộc trò chuyện…"}
              {busy && agent?.currentTask?.tool && (
                <code className="ml-1.5 text-[0.68rem]">{agent.currentTask.tool}</code>
              )}
            </span>
          </p>
        </div>
        <button
          type="button"
          disabled={!ready || working || (!messages.length && !busy)}
          onClick={async () => {
            setWorking(true);
            try {
              if (await onNewChat()) {
                setDraft("");
                stickToBottom.current = true;
              }
            } finally {
              setWorking(false);
            }
          }}
          className="studio-button studio-button-sm shrink-0"
        >
          <MessageSquarePlus size={15} /> Chat mới
        </button>
      </header>

      <div
        ref={historyRef}
        aria-label="Lịch sử chat"
        tabIndex={0}
        className="flex-1 min-h-0 min-w-0 overflow-y-auto overscroll-contain select-text studio-chat-history p-4"
        onScroll={(event) => {
          const { scrollHeight, scrollTop, clientHeight } = event.currentTarget;
          stickToBottom.current = scrollHeight - scrollTop - clientHeight < 64;
        }}
      >
        {ready && messages.length === 0 && (
          <div className="space-y-3 py-4">
            <p className="text-sm leading-relaxed text-[var(--studio-muted)]">
              Hỏi về bài đang học hoặc chọn một đối tượng trên bảng để gửi kèm câu hỏi.
            </p>
            <div className="flex flex-wrap gap-2">
              {[
                ["Tiếp tục bài giảng", "Tiếp tục bước giảng tiếp theo trên bảng và trong bài giảng."],
                ["Giải thích dễ hơn", "Giải thích phần đang học dễ hiểu hơn."],
                ["Tạo mô phỏng", "Hãy tạo hoặc gợi ý mô phỏng trực quan cho phần này trên bảng."],
              ].map(([label, prompt]) => (
                <button key={label} type="button" disabled={working} onClick={() => void send(prompt)}
                  className="studio-button studio-button-sm">
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="space-y-4">
          {messages.filter((message) => message.status !== "streaming" || message.content).map((message) => (
            <article key={message.id} className={message.role === "user" ? "pl-5" : "pr-2"}>
              <p className="mb-1 text-xs font-medium text-[var(--studio-muted)]">
                {message.role === "user" ? "Bạn" : message.role === "assistant" ? "Giáo viên AI" : "Hệ thống"}
              </p>
              <div className={`min-w-0 break-words rounded-xl px-3 py-2.5 text-sm ${message.role === "user"
                ? "whitespace-pre-wrap studio-chat-outgoing"
                : "studio-chat-incoming"}`}>
                {message.role === "user" && (message.context?.attachedElements?.length || message.context?.highlightedText) && (
                  <div className="mb-2 space-y-1.5">
                    {message.context?.attachedElements?.map((att) => (
                      <button
                        key={att.id}
                        type="button"
                        onClick={() => onFocusElement?.(att.id)}
                        title="Bấm để chuyển tới phần tử này trên bảng"
                        className="w-full text-left rounded-lg border border-white/25 bg-black/15 px-2.5 py-1.5 text-xs hover:bg-black/25 transition"
                      >
                        <div className="text-[10px] uppercase tracking-wide opacity-80 font-semibold">
                          Đính kèm: {att.label}
                        </div>
                        {att.preview && (
                          <div className="mt-0.5 line-clamp-2 opacity-95">
                            <RichText text={att.preview} compact />
                          </div>
                        )}
                      </button>
                    ))}
                    {!message.context?.attachedElements?.length && message.context?.highlightedText && (
                      <div className="rounded-lg border border-white/25 bg-black/15 px-2.5 py-1.5 text-xs">
                        <div className="text-[10px] uppercase tracking-wide opacity-80 font-semibold">
                          Trích từ bài giảng
                        </div>
                        <div className="mt-0.5 line-clamp-2 italic opacity-95">"{message.context.highlightedText}"</div>
                      </div>
                    )}
                  </div>
                )}
                {message.role === "assistant" && message.content
                  ? <RichText text={message.content} compact />
                  : message.content}
                {message.status === "cancelled" && <p className="text-xs opacity-70">Đã dừng phản hồi</p>}
                {message.status === "partial" && (
                  <p className="text-xs opacity-70">Lượt giảng đã chạm giới hạn công cụ. Gửi “Tiếp tục” để nối bài.</p>
                )}
                {message.status === "error" && (
                  <div className="mt-1 space-y-1.5">
                    <p className="text-xs text-red-700 dark:text-red-300">{message.error || "Không nhận được phản hồi."}</p>
                    {onOpenLLMSettings && (
                      <button
                        type="button"
                        onClick={onOpenLLMSettings}
                        className="inline-flex items-center gap-1 rounded border border-red-400/50 bg-red-500/10 px-2 py-1 text-[11px] font-medium text-red-700 hover:bg-red-500/20 dark:text-red-200"
                      >
                        <Settings2 size={12} /> Mở Cài đặt AI
                      </button>
                    )}
                  </div>
                )}
              </div>
            </article>
          ))}
        </div>
      </div>

      <form className="shrink-0 space-y-2 border-t border-slate-200 p-3 dark:border-slate-700" onSubmit={(event) => {
        event.preventDefault();
        void send(draft, true);
      }}>
        {selectionSummary && (
          <div className="flex items-center justify-between gap-2 rounded-md bg-[var(--studio-accent-soft)] px-2.5 py-1.5 text-xs text-[var(--studio-accent)]">
            <span>{selectionSummary}</span>
            <button type="button" onClick={onClearSelection} aria-label="Bỏ vùng chọn khỏi câu hỏi">
              <X size={15} />
            </button>
          </div>
        )}
        {agent?.status === "ERROR" && (lastPrompt || onOpenLLMSettings) && (
          <div className="flex flex-wrap items-center gap-2">
            {lastPrompt && (
              <button type="button" disabled={working || !ready} onClick={() => void send(lastPrompt)}
                className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-red-700 hover:bg-red-500/10 dark:text-red-300">
                <RotateCcw size={13} /> Gửi lại câu hỏi cuối
              </button>
            )}
            {onOpenLLMSettings && (
              <button type="button" onClick={onOpenLLMSettings}
                className="inline-flex items-center gap-1.5 rounded-md border border-red-400/40 px-2 py-1 text-xs text-red-700 hover:bg-red-500/10 dark:text-red-300">
                <Settings2 size={13} /> Cài đặt AI
              </button>
            )}
          </div>
        )}
        <textarea
          rows={2}
          aria-label="Câu hỏi của bạn"
          placeholder="Nhập câu hỏi…"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              void send(draft, true);
            }
          }}
          className="studio-field studio-textarea resize-none"
        />
        <div className="flex flex-wrap items-center justify-end gap-2">
          <button type="button" onClick={onImport} disabled={!ready} title="Nhập PDF hoặc ảnh lên bảng"
            className="studio-button studio-ghost mr-auto">
            <Paperclip size={14} /> Nhập lên bảng
          </button>
          {busy && (
            <button type="button" disabled={working || !ready} onClick={() => void onCancel()}
              className="studio-button studio-danger">
              <Square size={13} /> Dừng
            </button>
          )}
          <button type="submit" disabled={!draft.trim() || working || !ready}
            className="studio-button studio-primary">
            <Send size={14} /> Gửi
          </button>
        </div>
      </form>
    </section>
  );
}
