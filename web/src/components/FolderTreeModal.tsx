import React, { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  FilePlus2,
  Folder,
  FolderOpen,
  FolderPlus,
  GripVertical,
  MessageSquareOff,
  Pencil,
  Trash2,
  X,
} from "lucide-react";
import type { FolderInfo, SessionInfo } from "../types";

interface FolderTreeModalProps {
  open: boolean;
  dark: boolean;
  folders: FolderInfo[];
  sessions: SessionInfo[];
  activeSessionId: string;
  onSelectSession: (id: string) => void;
  onCreateSession: (folderId: string | null) => void;
  onDeleteSession: (id: string) => void;
  onClearChat: (id: string) => void;
  onMoveSession: (sessionId: string, targetFolderId: string | null) => void;
  onCreateFolder: (name: string, parentId: string | null, color?: string) => Promise<void> | void;
  onRenameFolder: (folderId: string, name: string) => Promise<void> | void;
  onMoveFolder: (folderId: string, targetParentId: string | null) => Promise<void> | void;
  onDeleteFolder: (folderId: string) => Promise<void> | void;
  onClose: () => void;
}

type DragPayload =
  | { kind: "session"; id: string }
  | { kind: "folder"; id: string };

const FOLDER_COLORS = ["#2563eb", "#7c3aed", "#16a34a", "#ea580c", "#dc2626", "#0891b2"];

export const FolderTreeModal: React.FC<FolderTreeModalProps> = ({
  open,
  dark,
  folders,
  sessions,
  activeSessionId,
  onSelectSession,
  onCreateSession,
  onDeleteSession,
  onClearChat,
  onMoveSession,
  onCreateFolder,
  onRenameFolder,
  onMoveFolder,
  onDeleteFolder,
  onClose,
}) => {
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [dropTarget, setDropTarget] = useState<string | null>(null); // folderId or "__root__"
  const [dragging, setDragging] = useState<DragPayload | null>(null);
  const [creatingIn, setCreatingIn] = useState<string | null>(null); // parentId or "__root__"
  const [newFolderName, setNewFolderName] = useState("");
  const [newFolderColor, setNewFolderColor] = useState(FOLDER_COLORS[0]);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");

  const childrenByParent = useMemo(() => {
    const map = new Map<string, FolderInfo[]>();
    for (const f of folders) {
      const k = f.parentId || "__root__";
      const list = map.get(k) || [];
      list.push(f);
      map.set(k, list);
    }
    return map;
  }, [folders]);

  const sessionsByFolder = useMemo(() => {
    const map = new Map<string, SessionInfo[]>();
    for (const s of sessions) {
      const k = s.folderId && folders.some((f) => f.id === s.folderId) ? s.folderId : "__root__";
      const list = map.get(k) || [];
      list.push(s);
      map.set(k, list);
    }
    return map;
  }, [sessions, folders]);

  if (!open) return null;

  const isDescendant = (folderId: string, candidateParentId: string | null): boolean => {
    let cur = candidateParentId;
    const seen = new Set<string>([folderId]);
    while (cur) {
      if (seen.has(cur)) return true;
      seen.add(cur);
      const found = folders.find((f) => f.id === cur);
      cur = found?.parentId ?? null;
    }
    return false;
  };

  const handleDrop = async (targetKey: string) => {
    setDropTarget(null);
    const payload = dragging;
    setDragging(null);
    if (!payload) return;
    const targetId = targetKey === "__root__" ? null : targetKey;
    if (payload.kind === "session") {
      onMoveSession(payload.id, targetId);
      if (targetId) setExpanded((p) => ({ ...p, [targetId]: true }));
    } else if (payload.kind === "folder") {
      if (payload.id === targetId || isDescendant(payload.id, targetId)) return;
      await onMoveFolder(payload.id, targetId);
      if (targetId) setExpanded((p) => ({ ...p, [targetId]: true }));
    }
  };

  const submitNewFolder = async () => {
    const name = newFolderName.trim();
    if (!name) {
      setCreatingIn(null);
      return;
    }
    const parentId = creatingIn === "__root__" ? null : creatingIn;
    await onCreateFolder(name, parentId, newFolderColor);
    if (parentId) setExpanded((p) => ({ ...p, [parentId]: true }));
    setNewFolderName("");
    setCreatingIn(null);
  };

  const submitRename = async (folderId: string) => {
    const name = renameDraft.trim();
    if (name) await onRenameFolder(folderId, name);
    setRenamingId(null);
  };

  const q = query.trim().toLowerCase();

  const renderSessionRow = (s: SessionInfo, depth: number) => {
    const active = s.id === activeSessionId;
    return (
      <div
        key={s.id}
        draggable
        onDragStart={(e) => {
          setDragging({ kind: "session", id: s.id });
          e.dataTransfer.effectAllowed = "move";
        }}
        onDragEnd={() => {
          setDragging(null);
          setDropTarget(null);
        }}
        onClick={() => {
          onSelectSession(s.id);
          onClose();
        }}
        style={{ paddingLeft: 12 + depth * 18 }}
        className={`group pr-2.5 py-2 rounded-lg border cursor-pointer flex items-center justify-between gap-2 transition ${
          active
            ? dark
              ? "bg-blue-950/45 border-blue-500 text-blue-100"
              : "bg-blue-50 border-blue-500 text-slate-900"
            : dark
            ? "bg-slate-800/40 border-slate-700/70 hover:border-slate-500"
            : "bg-white border-slate-200 hover:border-blue-300"
        }`}
      >
        <div className="flex items-center gap-1.5 min-w-0">
          <GripVertical size={12} className="opacity-35 group-hover:opacity-80 shrink-0 cursor-grab" />
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-medium truncate">{s.title}</span>
              {active && (
                <span className="px-1.5 py-0.2 rounded bg-blue-600 text-white text-[9px] font-bold shrink-0">
                  Đang mở
                </span>
              )}
            </div>
            <div className="text-[10.5px] opacity-60">
              {s.subject} · {s.updatedAt.slice(0, 16).replace("T", " ")}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
          <button
            onClick={() => onClearChat(s.id)}
            className="p-1 rounded hover:bg-slate-500/15 opacity-60 hover:opacity-100"
            title="Xóa lịch sử chat bài này"
          >
            <MessageSquareOff size={13} />
          </button>
          <button
            onClick={() => onDeleteSession(s.id)}
            className="p-1 rounded hover:bg-red-500/15 text-red-500 opacity-70 hover:opacity-100"
            title="Xóa bài học"
          >
            <Trash2 size={13} />
          </button>
        </div>
      </div>
    );
  };

  const renderFolder = (f: FolderInfo, depth: number) => {
    const isOpen = expanded[f.id] ?? true;
    const isOver = dropTarget === f.id;
    const childFolders = childrenByParent.get(f.id) || [];
    const childSessions = sessionsByFolder.get(f.id) || [];
    const totalCount = childFolders.length + childSessions.length;

    return (
      <div key={f.id} className="space-y-1">
        <div
          draggable
          onDragStart={(e) => {
            e.stopPropagation();
            setDragging({ kind: "folder", id: f.id });
            e.dataTransfer.effectAllowed = "move";
          }}
          onDragEnd={() => {
            setDragging(null);
            setDropTarget(null);
          }}
          onDragOver={(e) => {
            if (!dragging) return;
            if (dragging.kind === "folder" && (dragging.id === f.id || isDescendant(dragging.id, f.id))) return;
            e.preventDefault();
            e.stopPropagation();
            setDropTarget(f.id);
          }}
          onDragLeave={() => {
            if (dropTarget === f.id) setDropTarget(null);
          }}
          onDrop={(e) => {
            e.preventDefault();
            e.stopPropagation();
            handleDrop(f.id);
          }}
          style={{ paddingLeft: 6 + depth * 18 }}
          className={`group pr-2 py-1.5 rounded-lg border flex items-center justify-between gap-2 transition ${
            isOver
              ? "border-blue-500 bg-blue-500/15 ring-2 ring-blue-500/40"
              : dark
              ? "bg-slate-800/75 border-slate-700 hover:border-slate-500"
              : "bg-slate-100/90 border-slate-200 hover:border-slate-300"
          }`}
        >
          <div className="flex items-center gap-1.5 min-w-0 flex-1">
            <GripVertical size={12} className="opacity-35 group-hover:opacity-80 shrink-0 cursor-grab" />
            <button
              onClick={() => setExpanded((p) => ({ ...p, [f.id]: !isOpen }))}
              className="p-0.5 rounded hover:bg-slate-500/15 shrink-0"
            >
              {isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            </button>
            {isOpen ? (
              <FolderOpen size={15} style={{ color: f.color }} className="shrink-0" />
            ) : (
              <Folder size={15} style={{ color: f.color }} className="shrink-0" />
            )}
            {renamingId === f.id ? (
              <input
                autoFocus
                value={renameDraft}
                onChange={(e) => setRenameDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") submitRename(f.id);
                  if (e.key === "Escape") setRenamingId(null);
                }}
                onBlur={() => submitRename(f.id)}
                className={`px-1.5 py-0.5 rounded border text-xs flex-1 outline-none ${
                  dark ? "bg-slate-900 border-blue-500" : "bg-white border-blue-500"
                }`}
              />
            ) : (
              <span
                className="text-xs font-semibold truncate cursor-pointer"
                onClick={() => setExpanded((p) => ({ ...p, [f.id]: !isOpen }))}
                onDoubleClick={() => {
                  setRenamingId(f.id);
                  setRenameDraft(f.name);
                }}
              >
                {f.name}
              </span>
            )}
            <span className="text-[10px] opacity-55 shrink-0">({totalCount})</span>
          </div>

          <div className="flex items-center gap-0.5 shrink-0 opacity-80 group-hover:opacity-100">
            <button
              onClick={() => {
                setCreatingIn(f.id);
                setNewFolderName("");
                setExpanded((p) => ({ ...p, [f.id]: true }));
              }}
              className="p-1 rounded hover:bg-blue-500/15 text-blue-500"
              title="Thêm thư mục con"
            >
              <FolderPlus size={13} />
            </button>
            <button
              onClick={() => {
                onClose();
                onCreateSession(f.id);
              }}
              className="p-1 rounded hover:bg-emerald-500/15 text-emerald-600"
              title="Thêm bài học mới trong thư mục này"
            >
              <FilePlus2 size={13} />
            </button>
            <button
              onClick={() => {
                setRenamingId(f.id);
                setRenameDraft(f.name);
              }}
              className="p-1 rounded hover:bg-slate-500/15"
              title="Đổi tên thư mục"
            >
              <Pencil size={12} />
            </button>
            <button
              onClick={() => onDeleteFolder(f.id)}
              className="p-1 rounded hover:bg-red-500/15 text-red-500"
              title="Xóa thư mục (chuyển nội dung lên cấp cha)"
            >
              <Trash2 size={12} />
            </button>
          </div>
        </div>

        {isOpen && (
          <div className="space-y-1">
            {creatingIn === f.id && (
              <div style={{ paddingLeft: 28 + depth * 18 }} className="flex items-center gap-1.5 py-1">
                <input
                  autoFocus
                  value={newFolderName}
                  onChange={(e) => setNewFolderName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") submitNewFolder();
                    if (e.key === "Escape") setCreatingIn(null);
                  }}
                  placeholder="Tên thư mục con..."
                  className={`flex-1 px-2 py-1 rounded border text-xs outline-none ${
                    dark ? "bg-slate-900 border-blue-500" : "bg-white border-blue-500"
                  }`}
                />
                <button
                  onClick={submitNewFolder}
                  className="px-2 py-1 rounded bg-blue-600 text-white text-xs font-medium"
                >
                  Tạo
                </button>
                <button
                  onClick={() => setCreatingIn(null)}
                  className="px-1.5 py-1 rounded border text-xs"
                >
                  Hủy
                </button>
              </div>
            )}
            {childFolders.map((cf) => renderFolder(cf, depth + 1))}
            {childSessions.map((cs) => renderSessionRow(cs, depth + 1))}
          </div>
        )}
      </div>
    );
  };

  const rootFolders = childrenByParent.get("__root__") || [];
  const rootSessions = sessionsByFolder.get("__root__") || [];
  const searchResults = q
    ? sessions.filter(
        (s) => s.title.toLowerCase().includes(q) || s.subject.toLowerCase().includes(q)
      )
    : [];

  return (
    <div className="fixed inset-0 z-50 bg-black/45 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div
        className={`w-full max-w-2xl max-h-[85vh] flex flex-col rounded-2xl border shadow-2xl p-4 ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2 mb-3">
          <div>
            <h3 className="font-semibold text-sm">Cây thư mục môn học & bài học</h3>
            <p className="text-[11px] opacity-65">
              Kéo thả bài học hoặc thư mục vào nhau để phân cấp tùy ý (Môn học → Chương → Bài).
            </p>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              onClick={() => {
                setCreatingIn("__root__");
                setNewFolderName("");
              }}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-medium inline-flex items-center gap-1 ${
                dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-300 hover:bg-slate-100"
              }`}
            >
              <FolderPlus size={13} /> Thư mục
            </button>
            <button
              onClick={() => {
                onClose();
                onCreateSession(null);
              }}
              className="px-2.5 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium inline-flex items-center gap-1 hover:bg-blue-700"
            >
              <FilePlus2 size={13} /> Bài mới
            </button>
            <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/15">
              <X size={16} />
            </button>
          </div>
        </div>

        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Tìm nhanh bài học theo tên hoặc môn..."
          className={`w-full px-3 py-1.5 rounded-lg border text-xs mb-3 outline-none ${
            dark ? "bg-slate-800 border-slate-700" : "bg-slate-50 border-slate-300"
          }`}
        />

        {creatingIn === "__root__" && (
          <div className="flex items-center gap-2 mb-2.5 p-2 rounded-lg border border-blue-500/50 bg-blue-500/5">
            <input
              autoFocus
              value={newFolderName}
              onChange={(e) => setNewFolderName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") submitNewFolder();
                if (e.key === "Escape") setCreatingIn(null);
              }}
              placeholder="Ví dụ: Vật lý 12, Giải tích 1, Chương 1..."
              className={`flex-1 px-2.5 py-1 rounded border text-xs outline-none ${
                dark ? "bg-slate-900 border-slate-600" : "bg-white border-slate-300"
              }`}
            />
            <div className="flex items-center gap-1">
              {FOLDER_COLORS.map((c) => (
                <button
                  key={c}
                  onClick={() => setNewFolderColor(c)}
                  className={`w-4 h-4 rounded-full ${newFolderColor === c ? "ring-2 ring-offset-1 ring-blue-500" : ""}`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
            <button onClick={submitNewFolder} className="px-2.5 py-1 rounded bg-blue-600 text-white text-xs font-medium">
              Tạo
            </button>
            <button onClick={() => setCreatingIn(null)} className="px-2 py-1 rounded border text-xs">
              Hủy
            </button>
          </div>
        )}

        <div
          className={`flex-1 overflow-y-auto space-y-1.5 p-1 rounded-xl border ${
            dropTarget === "__root__"
              ? "border-blue-500 bg-blue-500/5"
              : "border-transparent"
          }`}
          onDragOver={(e) => {
            if (!dragging) return;
            e.preventDefault();
            setDropTarget("__root__");
          }}
          onDragLeave={(e) => {
            if (e.currentTarget === e.target) setDropTarget(null);
          }}
          onDrop={(e) => {
            e.preventDefault();
            handleDrop("__root__");
          }}
        >
          {q ? (
            searchResults.length === 0 ? (
              <p className="text-center text-xs opacity-60 py-10">Không tìm thấy bài học nào.</p>
            ) : (
              searchResults.map((s) => renderSessionRow(s, 0))
            )
          ) : (
            <>
              {rootFolders.map((f) => renderFolder(f, 0))}
              {rootSessions.length > 0 && rootFolders.length > 0 && (
                <div className="text-[10px] uppercase tracking-wider opacity-50 pt-2 px-1">
                  Chưa phân loại ({rootSessions.length})
                </div>
              )}
              {rootSessions.map((s) => renderSessionRow(s, 0))}
              {rootFolders.length === 0 && rootSessions.length === 0 && (
                <p className="text-center text-xs opacity-60 py-10">
                  Chưa có thư mục hoặc bài học nào. Bấm "+ Thư mục" hoặc "+ Bài mới".
                </p>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
