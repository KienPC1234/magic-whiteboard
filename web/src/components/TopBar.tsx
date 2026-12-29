import React from "react";
import {
  Download,
  FileUp,
  Moon,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Redo2,
  Sun,
  Undo2,
  PlayCircle,
  Eye,
  EyeOff,
} from "lucide-react";
import type { BackgroundType, PageInfo, SessionInfo } from "../types";

interface TopBarProps {
  session: SessionInfo | null;
  sessions: SessionInfo[];
  pages: PageInfo[];
  activePageId: string;
  wsConnected: boolean;
  agentStatus: string;
  agentBridgeSeenAt?: string | null;
  pendingCount: number;
  followTeacher: boolean;
  rightOpen: boolean;
  onSelectSession: (id: string) => void;
  onNewSession: () => void;
  onSelectPage: (id: string) => void;
  onAddPage: () => void;
  onChangeBg: (bg: BackgroundType) => void;
  onUndoStudent: () => void;
  onRedoStudent: () => void;
  onUndoAgent: () => void;
  onToggleTheme: () => void;
  onToggleFollowTeacher: () => void;
  onOpenImport: () => void;
  onOpenExport: () => void;
  onToggleReplay: () => void;
  onToggleRight: () => void;
}

export const TopBar: React.FC<TopBarProps> = ({
  session,
  sessions,
  pages,
  activePageId,
  wsConnected,
  agentStatus,
  agentBridgeSeenAt,
  pendingCount,
  followTeacher,
  rightOpen,
  onSelectSession,
  onNewSession,
  onSelectPage,
  onAddPage,
  onChangeBg,
  onUndoStudent,
  onRedoStudent,
  onUndoAgent,
  onToggleTheme,
  onToggleFollowTeacher,
  onOpenImport,
  onOpenExport,
  onToggleReplay,
  onToggleRight,
}) => {
  const activePage = pages.find((p) => p.id === activePageId);
  const dark = session?.theme === "dark";

  const statusColor = !wsConnected
    ? "bg-red-500"
    : agentStatus === "processing"
    ? "bg-blue-500 animate-pulse"
    : pendingCount > 0
    ? "bg-amber-500"
    : agentBridgeSeenAt
    ? "bg-emerald-500"
    : "bg-slate-400";

  const statusLabel = !wsConnected
    ? "Offline"
    : agentStatus === "processing"
    ? "Agent đang viết..."
    : pendingCount > 0
    ? `Waiting for Agent (${pendingCount})`
    : agentBridgeSeenAt
    ? "Agent bridge ready"
    : "Server connected";

  return (
    <header
      className={`h-12 px-3 flex items-center justify-between gap-2 border-b shrink-0 z-30 ${
        dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
      }`}
    >
      {/* Left: Session & Pages */}
      <div className="flex items-center gap-2 min-w-0">
        <div className="flex items-center gap-1.5 font-semibold text-sm shrink-0">
          <span className="w-2.5 h-2.5 rounded-full bg-blue-600 inline-block" />
          <span className="hidden sm:inline">AI Whiteboard</span>
        </div>

        <select
          value={session?.id || ""}
          onChange={(e) => onSelectSession(e.target.value)}
          className={`text-xs rounded-md px-2 py-1 border max-w-[165px] truncate ${
            dark ? "bg-slate-800 border-slate-700 text-slate-100" : "bg-slate-50 border-slate-200"
          }`}
          title="Chuyển phiên học"
        >
          {sessions.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title}
            </option>
          ))}
        </select>

        <button
          onClick={onNewSession}
          className={`p-1 rounded-md border text-xs ${
            dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"
          }`}
          title="Tạo phiên học mới"
        >
          <Plus size={14} />
        </button>

        <div className="h-5 w-px bg-slate-300/60 mx-1 hidden md:block" />

        <div className="hidden md:flex items-center gap-1 max-w-[300px] overflow-x-auto">
          {pages.map((p) => (
            <button
              key={p.id}
              onClick={() => onSelectPage(p.id)}
              className={`px-2 py-0.5 text-xs rounded whitespace-nowrap border transition ${
                p.id === activePageId
                  ? "bg-blue-600 text-white border-blue-600"
                  : dark
                  ? "bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700"
                  : "bg-slate-50 border-slate-200 text-slate-600 hover:bg-slate-100"
              }`}
            >
              {p.title}
            </button>
          ))}
          <button
            onClick={onAddPage}
            className={`px-1.5 py-0.5 text-xs rounded border ${
              dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"
            }`}
            title="Thêm trang mới"
          >
            +
          </button>
        </div>
      </div>

      {/* Center/Right: Actions & Status */}
      <div className="flex items-center gap-1.5 shrink-0">
        <div
          className={`hidden lg:flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs border ${
            dark ? "bg-slate-800 border-slate-700 text-slate-200" : "bg-slate-50 border-slate-200 text-slate-700"
          }`}
          title="Trạng thái kết nối thực tế"
        >
          <span className={`w-2 h-2 rounded-full ${statusColor}`} />
          <span>{statusLabel}</span>
        </div>

        <select
          value={activePage?.background || "grid"}
          onChange={(e) => onChangeBg(e.target.value as BackgroundType)}
          className={`hidden sm:block text-xs rounded-md px-1.5 py-1 border ${
            dark ? "bg-slate-800 border-slate-700 text-slate-100" : "bg-slate-50 border-slate-200"
          }`}
          title="Nền bảng"
        >
          <option value="grid">Ô vuông</option>
          <option value="dotted">Chấm bi</option>
          <option value="ruled">Kẻ ngang</option>
          <option value="blank">Trắng</option>
        </select>

        <button
          onClick={onUndoStudent}
          className={`p-1.5 rounded-md border ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
          title="Undo nét của bạn (Ctrl+Z)"
        >
          <Undo2 size={14} />
        </button>
        <button
          onClick={onRedoStudent}
          className={`p-1.5 rounded-md border ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
          title="Redo (Ctrl+Y)"
        >
          <Redo2 size={14} />
        </button>
        <button
          onClick={onUndoAgent}
          className={`px-2 py-1 rounded-md border text-xs hidden sm:inline-flex items-center gap-1 ${
            dark
              ? "border-blue-800 bg-blue-950/60 text-blue-300 hover:bg-blue-900/60"
              : "border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100"
          }`}
          title="Hoàn tác nhóm thao tác gần nhất của AI (giữ nguyên nét bạn viết)"
        >
          <Undo2 size={12} />
          AI
        </button>

        <button
          onClick={onToggleFollowTeacher}
          className={`p-1.5 rounded-md border ${
            followTeacher
              ? "bg-blue-600 text-white border-blue-600"
              : dark
              ? "border-slate-700 hover:bg-slate-800"
              : "border-slate-200 hover:bg-slate-100"
          }`}
          title={followTeacher ? "Tắt Follow Teacher" : "Bật Follow Teacher (tự di chuyển camera theo AI)"}
        >
          {followTeacher ? <Eye size={14} /> : <EyeOff size={14} />}
        </button>

        <button
          onClick={onToggleReplay}
          className={`p-1.5 rounded-md border ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
          title="Xem lại quá trình giảng bài (Replay)"
        >
          <PlayCircle size={14} />
        </button>

        <button
          onClick={onOpenImport}
          className={`p-1.5 rounded-md border ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
          title="Chèn PDF / Ảnh"
        >
          <FileUp size={14} />
        </button>
        <button
          onClick={onOpenExport}
          className={`p-1.5 rounded-md border ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
          title="Xuất PNG / PDF / JSON"
        >
          <Download size={14} />
        </button>

        <button
          onClick={onToggleTheme}
          className={`p-1.5 rounded-md border ${dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"}`}
          title="Đổi giao diện Sáng / Tối"
        >
          {dark ? <Sun size={14} /> : <Moon size={14} />}
        </button>

        <button
          onClick={onToggleRight}
          className={`p-1.5 rounded-md border relative ${
            dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-200 hover:bg-slate-100"
          }`}
          title="Ẩn/hiện bảng câu hỏi & công cụ"
        >
          {rightOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}
          {pendingCount > 0 && !rightOpen && (
            <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-amber-500 text-white text-[10px] flex items-center justify-center">
              {pendingCount}
            </span>
          )}
        </button>
      </div>
    </header>
  );
};
