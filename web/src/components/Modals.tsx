import React, { useMemo, useState } from "react";
import katex from "katex";
import { Plus, Trash2, X } from "lucide-react";
import type { SessionInfo } from "../types";

interface FormulaModalProps {
  open: boolean;
  dark: boolean;
  initialValue?: string;
  onConfirm: (latex: string) => void;
  onClose: () => void;
}

export const FormulaModal: React.FC<FormulaModalProps> = ({ open, dark, initialValue = "", onConfirm, onClose }) => {
  const [latex, setLatex] = useState(initialValue || "f'(x) = \\lim_{h \\to 0} \\frac{f(x+h)-f(x)}{h}");

  const previewHtml = useMemo(() => {
    try {
      return katex.renderToString(latex, { displayMode: true, throwOnError: false });
    } catch {
      return latex;
    }
  }, [latex]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div
        className={`w-full max-w-lg rounded-xl border shadow-2xl p-4 ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-center mb-3">
          <h3 className="font-semibold text-sm">Chèn / Sửa công thức toán (KaTeX)</h3>
          <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/10"><X size={16} /></button>
        </div>
        <textarea
          rows={3}
          value={latex}
          onChange={(e) => setLatex(e.target.value)}
          className={`w-full font-mono text-sm p-2.5 rounded-lg border outline-none ${
            dark ? "bg-slate-800 border-slate-700" : "bg-slate-50 border-slate-300"
          }`}
          placeholder="Ví dụ: \int_0^2 x^2 \, dx = \frac{8}{3}"
        />
        <div
          className={`my-3 p-4 rounded-lg border text-center min-h-[72px] flex items-center justify-center overflow-x-auto ${
            dark ? "bg-slate-800/60 border-slate-700" : "bg-slate-50 border-slate-200"
          }`}
          dangerouslySetInnerHTML={{ __html: previewHtml }}
        />
        <div className="flex justify-end gap-2">
          <button onClick={onClose} className="px-3 py-1.5 text-xs rounded-lg border border-slate-300/60">Hủy</button>
          <button
            onClick={() => { onConfirm(latex.trim()); onClose(); }}
            className="px-3.5 py-1.5 text-xs rounded-lg bg-blue-600 text-white font-medium hover:bg-blue-700"
          >
            Chèn lên bảng
          </button>
        </div>
      </div>
    </div>
  );
};

interface NewSessionOptions {
  autoTeach: boolean;
  level: string;
  goal: string;
  attachmentFile?: File | null;
  pageRange?: string;
}

interface NewSessionModalProps {
  open: boolean;
  dark: boolean;
  onCreate: (title: string, subject: string, options?: NewSessionOptions) => void;
  onClose: () => void;
}

export const NewSessionModal: React.FC<NewSessionModalProps> = ({ open, dark, onCreate, onClose }) => {
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("Toán học");
  const [level, setLevel] = useState("Tiêu chuẩn (trực giác + ví dụ + bài tập)");
  const [goal, setGoal] = useState("");
  const [autoTeach, setAutoTeach] = useState(true);
  const [attachmentFile, setAttachmentFile] = useState<File | null>(null);
  const [pageRange, setPageRange] = useState("");
  if (!open) return null;
  const inputCls = `w-full px-2.5 py-1.5 rounded-lg border outline-none ${
    dark ? "bg-slate-800 border-slate-700 text-slate-100 focus:border-blue-500" : "bg-white border-slate-300 text-slate-900 focus:border-blue-500"
  }`;
  const isPdf = Boolean(attachmentFile?.name.toLowerCase().endsWith(".pdf"));
  const submit = () => {
    const cleanTitle = title.trim() || (attachmentFile ? attachmentFile.name.replace(/\.[^.]+$/, "") : "Buổi học mới");
    onCreate(cleanTitle, subject, {
      autoTeach,
      level,
      goal: goal.trim(),
      attachmentFile,
      pageRange: isPdf ? pageRange.trim() : undefined,
    });
    setTitle("");
    setGoal("");
    setAttachmentFile(null);
    setPageRange("");
    onClose();
  };
  return (
    <div className="fixed inset-0 z-50 bg-black/45 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div
        className={`w-full max-w-md rounded-xl border shadow-2xl p-4 ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-center mb-3">
          <h3 className="font-semibold text-sm">Tạo bài học mới</h3>
          <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/10"><X size={16} /></button>
        </div>
        <div className="space-y-3 text-xs">
          <div>
            <label className="block mb-1 font-medium">Chủ đề muốn học</label>
            <input
              autoFocus
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") submit(); }}
              placeholder="Vd: Đạo hàm cơ bản, Thuật toán Dijkstra, Câu điều kiện Tiếng Anh..."
              className={inputCls}
            />
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block mb-1 font-medium">Môn học</label>
              <select value={subject} onChange={(e) => setSubject(e.target.value)} className={inputCls}>
                <option>Toán học</option>
                <option>Vật lý</option>
                <option>Xác suất Thống kê</option>
                <option>Thuật toán & CTDL</option>
                <option>Lập trình & KHMT</option>
                <option>Trí tuệ nhân tạo</option>
                <option>Tiếng Anh & Ngoại ngữ</option>
                <option>Hóa học</option>
                <option>Sinh học</option>
              </select>
            </div>
            <div>
              <label className="block mb-1 font-medium">Mức độ</label>
              <select value={level} onChange={(e) => setLevel(e.target.value)} className={inputCls}>
                <option>Cơ bản (từ đầu, thật dễ hiểu)</option>
                <option>Tiêu chuẩn (trực giác + ví dụ + bài tập)</option>
                <option>Chuyên sâu (chứng minh chặt chẽ & nâng cao)</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block mb-1 font-medium">Yêu cầu thêm (tùy chọn)</label>
            <input
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              placeholder="Vd: Tập trung vào ví dụ thực tế, có mô phỏng và 2 bài tập tự chấm"
              className={inputCls}
            />
          </div>
          <div>
            <label className="block mb-1 font-medium">Đính kèm ảnh đề bài hoặc PDF SGK (tùy chọn)</label>
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
              onChange={(e) => setAttachmentFile(e.target.files?.[0] ?? null)}
              className={`w-full text-[11px] file:mr-2 file:py-1 file:px-2.5 file:rounded file:border-0 file:text-[11px] file:font-medium ${
                dark
                  ? "file:bg-slate-700 file:text-slate-100 text-slate-300"
                  : "file:bg-slate-200 file:text-slate-800 text-slate-600"
              }`}
            />
            {attachmentFile && (
              <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] opacity-85">
                <span className="truncate">{attachmentFile.name}</span>
                <button
                  type="button"
                  onClick={() => { setAttachmentFile(null); setPageRange(""); }}
                  className="text-red-500 hover:underline shrink-0"
                >
                  Bỏ chọn
                </button>
              </div>
            )}
            {isPdf && (
              <input
                value={pageRange}
                onChange={(e) => setPageRange(e.target.value)}
                placeholder="Khoảng trang hiển thị trên bảng (vd: 1-5, mặc định tối đa 20 trang)"
                className={`${inputCls} mt-1.5`}
              />
            )}
          </div>
          <label className={`flex items-start gap-2 p-2.5 rounded-lg border cursor-pointer ${
            autoTeach
              ? "border-blue-500/60 bg-blue-500/10"
              : dark ? "border-slate-700" : "border-slate-200"
          }`}>
            <input
              type="checkbox"
              checked={autoTeach}
              onChange={(e) => setAutoTeach(e.target.checked)}
              className="mt-0.5 accent-blue-600"
            />
            <div>
              <div className="font-semibold">Tự động nhờ AI soạn bài & vẽ bảng ngay</div>
              <div className="opacity-75 text-[11px]">
                AI sẽ tự tạo Bài giảng theo từng bước, vẽ trực quan lên bảng và đưa sẵn bài tập vào tab Luyện tập.
              </div>
            </div>
          </label>
        </div>
        <div className="flex justify-end gap-2 mt-4">
          <button onClick={onClose} className="px-3 py-1.5 text-xs rounded-lg border border-slate-300/60">Hủy</button>
          <button
            onClick={submit}
            className="px-3.5 py-1.5 text-xs rounded-lg bg-blue-600 text-white font-medium hover:bg-blue-700"
          >
            {autoTeach ? "Tạo & Nhờ AI soạn bài" : "Tạo bảng trống"}
          </button>
        </div>
      </div>
    </div>
  );
};

interface ExportModalProps {
  open: boolean;
  dark: boolean;
  onExportPng: () => void;
  onExportPdf: (mode: "current" | "all" | "teacher_only") => void;
  onExportJson: () => void;
  onClose: () => void;
}

export const ExportModal: React.FC<ExportModalProps> = ({
  open,
  dark,
  onExportPng,
  onExportPdf,
  onExportJson,
  onClose,
}) => {
  if (!open) return null;
  const btnCls = `w-full text-left px-3 py-2 rounded-lg border text-xs transition ${
    dark ? "bg-slate-800 border-slate-700 hover:bg-slate-700" : "bg-slate-50 border-slate-200 hover:bg-blue-50"
  }`;
  return (
    <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div
        className={`w-full max-w-sm rounded-xl border shadow-2xl p-4 ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-center mb-3">
          <h3 className="font-semibold text-sm">Xuất bảng học</h3>
          <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/10"><X size={16} /></button>
        </div>
        <div className="space-y-2">
          <button className={btnCls} onClick={() => { onExportPng(); onClose(); }}>
            <strong>PNG</strong> — Chụp ảnh vùng bảng hiện tại
          </button>
          <button className={btnCls} onClick={() => { onExportPdf("current"); onClose(); }}>
            <strong>PDF (Trang hiện tại)</strong> — Giữ nguyên PDF gốc + nét ghi chú
          </button>
          <button className={btnCls} onClick={() => { onExportPdf("all"); onClose(); }}>
            <strong>PDF (Tất cả trang)</strong> — Xuất toàn bộ phiên học
          </button>
          <button className={btnCls} onClick={() => { onExportPdf("teacher_only"); onClose(); }}>
            <strong>PDF (Chỉ lời giải AI)</strong> — Xuất bản sạch lời giải giáo viên
          </button>
          <button className={btnCls} onClick={() => { onExportJson(); onClose(); }}>
            <strong>JSON</strong> — Sao lưu dữ liệu cấu trúc đầy đủ
          </button>
        </div>
      </div>
    </div>
  );
};

interface SessionManagerModalProps {
  open: boolean;
  dark: boolean;
  sessions: SessionInfo[];
  activeSessionId: string;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onClearChat: (id: string) => void;
  onClose: () => void;
}

export const SessionManagerModal: React.FC<SessionManagerModalProps> = ({
  open,
  dark,
  sessions,
  activeSessionId,
  onSelect,
  onNew,
  onDelete,
  onClearChat,
  onClose,
}) => {
  const [query, setQuery] = useState("");
  if (!open) return null;

  const filtered = sessions.filter((s) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return s.title.toLowerCase().includes(q) || s.subject.toLowerCase().includes(q);
  });

  return (
    <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div
        className={`w-full max-w-xl max-h-[82vh] flex flex-col rounded-xl border shadow-2xl p-4 ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2 mb-3">
          <div>
            <h3 className="font-semibold text-sm">Quản lý các bài học ({sessions.length})</h3>
            <p className="text-[11px] opacity-65">Mỗi bài mới bắt đầu với bảng, Lecture Script và chat hoàn toàn trắng.</p>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => { onClose(); onNew(); }}
              className="px-2.5 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium inline-flex items-center gap-1 hover:bg-blue-700"
            >
              <Plus size={13} /> Bài mới
            </button>
            <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/10"><X size={16} /></button>
          </div>
        </div>

        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Tìm bài theo tên hoặc môn học..."
          className={`w-full px-3 py-1.5 rounded-lg border text-xs mb-3 outline-none ${
            dark ? "bg-slate-800 border-slate-700" : "bg-slate-50 border-slate-300"
          }`}
        />

        <div className="flex-1 overflow-y-auto space-y-2 pr-1">
          {filtered.length === 0 ? (
            <p className="text-center text-xs opacity-60 py-8">Không tìm thấy bài học nào.</p>
          ) : (
            filtered.map((s) => {
              const active = s.id === activeSessionId;
              return (
                <div
                  key={s.id}
                  onClick={() => { onSelect(s.id); onClose(); }}
                  className={`p-3 rounded-xl border cursor-pointer flex items-center justify-between gap-3 transition ${
                    active
                      ? dark
                        ? "bg-blue-950/40 border-blue-500"
                        : "bg-blue-50 border-blue-500"
                      : dark
                      ? "bg-slate-800/50 border-slate-700 hover:border-slate-500"
                      : "bg-slate-50 border-slate-200 hover:border-slate-300"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-xs truncate">{s.title}</span>
                      {active && (
                        <span className="px-1.5 py-0.5 rounded bg-blue-600 text-white text-[9px] font-bold shrink-0">
                          Đang mở
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] opacity-65 mt-0.5">
                      {s.subject} | Cập nhật: {s.updatedAt.slice(0, 16).replace("T", " ")}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                    <button
                      onClick={() => onClearChat(s.id)}
                      className={`px-2 py-1 rounded-md border text-[10.5px] ${
                        dark ? "border-slate-700 hover:bg-slate-700" : "border-slate-300 hover:bg-slate-200"
                      }`}
                      title="Xóa lịch sử chat của bài này"
                    >
                      Xóa chat
                    </button>
                    <button
                      onClick={() => onDelete(s.id)}
                      className="p-1.5 rounded-md border border-red-500/40 text-red-500 hover:bg-red-500/15"
                      title="Xóa toàn bộ bài học này"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
