import React, { useMemo, useState } from "react";
import katex from "katex";
import { X } from "lucide-react";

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

interface NewSessionModalProps {
  open: boolean;
  dark: boolean;
  onCreate: (title: string, subject: string) => void;
  onClose: () => void;
}

export const NewSessionModal: React.FC<NewSessionModalProps> = ({ open, dark, onCreate, onClose }) => {
  const [title, setTitle] = useState("Buổi học mới");
  const [subject, setSubject] = useState("Toán học");
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4" onMouseDown={onClose}>
      <div
        className={`w-full max-w-sm rounded-xl border shadow-2xl p-4 ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-center mb-3">
          <h3 className="font-semibold text-sm">Tạo phiên học mới</h3>
          <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/10"><X size={16} /></button>
        </div>
        <div className="space-y-2.5 text-xs">
          <div>
            <label className="block mb-1 font-medium">Tên phiên</label>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className={`w-full px-2.5 py-1.5 rounded-lg border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`}
            />
          </div>
          <div>
            <label className="block mb-1 font-medium">Môn học</label>
            <select
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              className={`w-full px-2.5 py-1.5 rounded-lg border ${dark ? "bg-slate-800 border-slate-700" : "border-slate-300"}`}
            >
              <option>Toán học</option>
              <option>Vật lý</option>
              <option>Hóa học</option>
              <option>Sinh học</option>
              <option>Khoa học máy tính</option>
              <option>Trí tuệ nhân tạo</option>
              <option>Xác suất thống kê</option>
              <option>Tiếng Anh</option>
            </select>
          </div>
        </div>
        <div className="flex justify-end gap-2 mt-4">
          <button onClick={onClose} className="px-3 py-1.5 text-xs rounded-lg border border-slate-300/60">Hủy</button>
          <button
            onClick={() => { onCreate(title.trim() || "Phiên học mới", subject); onClose(); }}
            className="px-3.5 py-1.5 text-xs rounded-lg bg-blue-600 text-white font-medium hover:bg-blue-700"
          >
            Tạo bảng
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
