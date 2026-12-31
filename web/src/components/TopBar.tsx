import { useEffect, useRef, useState } from "react";
import {
  Award, ChevronDown, Download, Ellipsis, Eye, EyeOff, FileUp, FolderOpen,
  GraduationCap, House, Moon, PanelRightClose, PanelRightOpen, Pencil, PlayCircle, Plus, Redo2, Settings2, Sun, Trash2, Undo2,
} from "lucide-react";
import type { BackgroundType, PageInfo, SessionInfo } from "../types";
import { Select } from "./ui";

interface TopBarProps {
  session: SessionInfo | null;
  pages: PageInfo[];
  activePageId: string;
  wsConnected: boolean;
  agentStatus: string;
  agentBridgeSeenAt?: string | null;
  pendingCount: number;
  dueReviewCount?: number;
  followTeacher: boolean;
  rightOpen: boolean;
  onOpenDashboard?: () => void;
  onOpenWrapup?: () => void;
  onOpenSessions?: () => void;
  onOpenHome?: () => void;
  onNewSession: () => void;
  onSelectPage: (id: string) => void;
  onAddPage: () => void;
  onRenamePage: (page: PageInfo) => void;
  onDeletePage: (page: PageInfo) => void;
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
  onOpenLLMSettings?: () => void;
}

export function TopBar({
  session, pages, activePageId, wsConnected, agentStatus, agentBridgeSeenAt, pendingCount, dueReviewCount = 0,
  followTeacher, rightOpen, onOpenDashboard, onOpenWrapup, onOpenSessions, onOpenHome, onNewSession, onSelectPage, onAddPage,
  onRenamePage, onDeletePage, onChangeBg,
  onUndoStudent, onRedoStudent, onUndoAgent, onToggleTheme, onToggleFollowTeacher,
  onOpenImport, onOpenExport, onToggleReplay, onToggleRight, onOpenLLMSettings,
}: TopBarProps) {
  const [menu, setMenu] = useState<"pages" | "actions" | null>(null);
  const headerRef = useRef<HTMLElement>(null);
  const pagesRef = useRef<HTMLDivElement>(null);
  const actionsRef = useRef<HTMLDivElement>(null);
  const activePage = pages.find((page) => page.id === activePageId);
  const pageIndex = pages.findIndex((page) => page.id === activePageId);
  const dark = session?.theme === "dark";

  useEffect(() => {
    if (!menu) return;
    const region = menu === "pages" ? pagesRef.current : actionsRef.current;
    const closeOutside = (event: PointerEvent) => {
      if (!(event.target as Element).closest(".studio-select-menu") && !region?.contains(event.target as Node)) setMenu(null);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setMenu(null);
      region?.querySelector("button")?.focus();
    };
    document.addEventListener("pointerdown", closeOutside);
    headerRef.current?.addEventListener("keydown", closeOnEscape);
    const header = headerRef.current;
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      header?.removeEventListener("keydown", closeOnEscape);
    };
  }, [menu]);

  const status = !wsConnected ? "Mất kết nối" : agentStatus === "processing" ? "AI đang viết"
    : pendingCount > 0 ? `${pendingCount} câu hỏi đang chờ` : agentBridgeSeenAt ? "AI đã kết nối" : "Đã kết nối";

  const actions = [
    { label: "Về bảng trắng", icon: House, run: onOpenHome },
    { label: dueReviewCount > 0 ? `Tổng quan học tập (${dueReviewCount} mục cần ôn)` : "Tổng quan học tập",
      icon: GraduationCap, run: onOpenDashboard },
    { label: "Hoàn tác nét vẽ", icon: Undo2, run: onUndoStudent, compact: true },
    { label: "Làm lại nét vẽ", icon: Redo2, run: onRedoStudent, compact: true },
    { label: "Tổng kết buổi học", icon: Award, run: onOpenWrapup },
    { label: "Hoàn tác của AI", icon: Undo2, run: onUndoAgent },
    { label: "Xem lại bài giảng", icon: PlayCircle, run: onToggleReplay },
    { label: "Nhập PDF hoặc ảnh", icon: FileUp, run: onOpenImport },
    { label: "Xuất PNG, PDF hoặc JSON", icon: Download, run: onOpenExport },
    { label: "Cài đặt AI", icon: Settings2, run: onOpenLLMSettings },
    { label: dark ? "Giao diện sáng" : "Giao diện tối", icon: dark ? Sun : Moon, run: onToggleTheme },
  ];

  return (
    <header className="studio-topbar" ref={headerRef}>
      <div className="studio-session">
        <button type="button" onClick={onOpenSessions} className="studio-button studio-session-title"
          aria-label={`Chọn bài học. ${session?.title || "Chưa chọn bài học"}`} title={session?.title || "Chọn bài học"}>
          <FolderOpen size={17} />
          <span>{session?.title || "Chọn bài học"}</span>
          <ChevronDown size={13} />
        </button>
        <button type="button" className="studio-icon studio-new-board"
          onClick={onNewSession} aria-label="Tạo bảng mới" title="Tạo bảng mới">
          <Plus size={18} />
        </button>
        <div ref={pagesRef} className="studio-pages">
          <button type="button" onClick={() => setMenu(menu === "pages" ? null : "pages")}
            className="studio-button studio-page-button" aria-expanded={menu === "pages"}
            aria-label="Chuyển trang trong bài học" title={activePage?.title}>
            <span className="studio-page-index">{pageIndex < 0 ? "—" : `${pageIndex + 1}/${pages.length}`}</span>
            <span className="studio-page-name">{activePage?.title || "Trang"}</span>
            <ChevronDown size={13} />
          </button>
          {menu === "pages" && (
            <div className="studio-popover studio-page-menu">
              <p className="studio-menu-title">Các trang trong bài học</p>
              <div className="studio-page-list">
                {pages.map((page, index) => (
                  <button type="button" key={page.id} className="studio-menu-row"
                    aria-current={page.id === activePageId ? "page" : undefined}
                    onClick={() => { onSelectPage(page.id); setMenu(null); pagesRef.current?.querySelector("button")?.focus(); }}>
                    <span className="studio-page-index">{index + 1}</span>
                    <span>{page.title}</span>
                  </button>
                ))}
              </div>
              <button type="button" className="studio-menu-row" onClick={() => { onAddPage(); setMenu(null); pagesRef.current?.querySelector("button")?.focus(); }}>
                <Plus size={16} /> Thêm trang mới
              </button>
              {activePage && (
                <>
                  <button type="button" className="studio-menu-row" onClick={() => { setMenu(null); onRenamePage(activePage); }}>
                    <Pencil size={16} /> Đổi tên trang này
                  </button>
                  <button type="button" className="studio-menu-row" disabled={pages.length < 2}
                    title={pages.length < 2 ? "Bài học cần giữ ít nhất một trang" : undefined}
                    onClick={() => { setMenu(null); onDeletePage(activePage); }}>
                    <Trash2 size={16} /> Xóa trang này
                  </button>
                </>
              )}
            </div>
          )}
        </div>
      </div>
      <div className="studio-header-actions">
        <div className="studio-status" data-online={wsConnected} role="status" title={status}>
          <span /> <span className="studio-status-label">{status}</span>
        </div>
        <div className="studio-edit-actions">
          <button type="button" className="studio-icon" title="Hoàn tác (Ctrl+Z)" aria-label="Hoàn tác" onClick={onUndoStudent}><Undo2 size={17} /></button>
          <button type="button" className="studio-icon" title="Làm lại (Ctrl+Y)" aria-label="Làm lại" onClick={onRedoStudent}><Redo2 size={17} /></button>
        </div>
        <div ref={actionsRef} className="studio-actions-menu">
          <button type="button" className="studio-icon" aria-label="Tùy chọn bảng" title="Tùy chọn bảng"
            aria-expanded={menu === "actions"} onClick={() => setMenu(menu === "actions" ? null : "actions")}>
            <Ellipsis size={20} />
          </button>
          {menu === "actions" && (
            <div className="studio-popover studio-more-menu">
              <label className="studio-background-setting">
                <span>Nền bảng</span>
                <Select<BackgroundType>
                  label="Nền bảng"
                  size="sm"
                  className="studio-background-select"
                  value={activePage?.background || "grid"}
                  onValueChange={onChangeBg}
                  options={[
                    { value: "grid", label: "Ô vuông" },
                    { value: "dotted", label: "Chấm" },
                    { value: "ruled", label: "Kẻ ngang" },
                    { value: "blank", label: "Trơn" },
                  ]}
                />
              </label>
              <button type="button" className="studio-menu-row" onClick={onToggleFollowTeacher} aria-pressed={followTeacher}>
                {followTeacher ? <Eye size={16} /> : <EyeOff size={16} />} Theo dõi giáo viên
              </button>
              {actions.map(({ label, icon: Icon, run, compact }) => run && (
                <button type="button" key={label} className={`studio-menu-row${compact ? " studio-compact-action" : ""}`} onClick={() => {
                  setMenu(null);
                  actionsRef.current?.querySelector("button")?.focus();
                  run();
                }}>
                  <Icon size={16} /> {label}
                </button>
              ))}
            </div>
          )}
        </div>
        <button type="button" onClick={onToggleRight} className="studio-button studio-sidebar-toggle" id="classroom-sidebar-toggle"
          aria-controls="classroom-sidebar" aria-expanded={rightOpen}
          aria-label={rightOpen ? "Đóng thanh bên" : "Mở thanh bên"} title={rightOpen ? "Đóng thanh bên" : "Mở thanh bên"}>
          {rightOpen ? <PanelRightClose size={17} /> : <PanelRightOpen size={17} />}
          <span>Bài học</span>
        </button>
      </div>
    </header>
  );
}
