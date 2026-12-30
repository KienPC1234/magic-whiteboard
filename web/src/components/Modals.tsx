import React, { useMemo, useRef, useState } from "react";
import katex from "katex";
import { Paperclip } from "lucide-react";
import { Button, Input, Modal, Select, Textarea } from "./ui";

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

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={initialValue ? "Sửa công thức" : "Chèn công thức"}
      maxWidthClass="max-w-lg"
      footer={
        <>
          <Button onClick={onClose} size="sm">Hủy</Button>
          <Button variant="primary" size="sm" onClick={() => { onConfirm(latex.trim()); onClose(); }}>
            Chèn lên bảng
          </Button>
        </>
      }
    >
      <Textarea
        aria-label="Công thức LaTeX"
        rows={3}
        value={latex}
        onChange={(e) => setLatex(e.target.value)}
        className="font-mono"
        placeholder="Ví dụ: \int_0^2 x^2 \, dx = \frac{8}{3}"
      />
      <div
        className="studio-preview-surface mt-3 p-4 text-center min-h-[72px] overflow-x-auto"
        dangerouslySetInnerHTML={{ __html: previewHtml }}
      />
    </Modal>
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
  const attachmentInput = useRef<HTMLInputElement>(null);
  const [pageRange, setPageRange] = useState("");
  if (!open) return null;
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
    <Modal
      open={open}
      onClose={onClose}
      title="Tạo bài học mới"
      footer={
        <>
          <Button onClick={onClose} size="sm">Hủy</Button>
          <Button variant="primary" size="sm" onClick={submit}>
            {autoTeach ? "Tạo & Nhờ AI soạn bài" : "Tạo bảng trống"}
          </Button>
        </>
      }
    >
      <div className="space-y-3 text-xs">
        <div>
          <label htmlFor="lesson-title" className="studio-form-label">Chủ đề muốn học</label>
          <Input
            id="lesson-title"
            data-autofocus
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") submit(); }}
            placeholder="Ví dụ: Đạo hàm cơ bản"
          />
        </div>
        <div className="studio-form-grid">
          <div>
            <span className="studio-form-label">Môn học</span>
            <Select label="Môn học" value={subject} onValueChange={setSubject}
              options={[
                "Toán học", "Vật lý", "Xác suất Thống kê", "Thuật toán & CTDL",
                "Lập trình & KHMT", "Trí tuệ nhân tạo", "Tiếng Anh & Ngoại ngữ", "Hóa học", "Sinh học",
              ].map((value) => ({ value, label: value }))}
            />
          </div>
          <div>
            <span className="studio-form-label">Mức độ</span>
            <Select
              label="Mức độ" value={level} onValueChange={setLevel}
              options={[
                { value: "Cơ bản (từ đầu, thật dễ hiểu)", label: "Cơ bản" },
                { value: "Tiêu chuẩn (trực giác + ví dụ + bài tập)", label: "Tiêu chuẩn" },
                { value: "Chuyên sâu (chứng minh chặt chẽ & nâng cao)", label: "Chuyên sâu" },
              ]}
            />
          </div>
        </div>
        <div>
          <label htmlFor="lesson-goal" className="studio-form-label">Yêu cầu thêm (tùy chọn)</label>
          <Input
            id="lesson-goal"
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            placeholder="Ví dụ: Thêm mô phỏng và 2 bài tập"
          />
        </div>
        <div>
          <span className="studio-form-label">Tài liệu đính kèm (tùy chọn)</span>
          <input
            ref={attachmentInput}
            type="file"
            hidden
            accept=".pdf,.png,.jpg,.jpeg,.webp"
            onChange={(e) => setAttachmentFile(e.target.files?.[0] ?? null)}
          />
          <Button size="sm" onClick={() => attachmentInput.current?.click()}>
            <Paperclip size={15} /> {attachmentFile ? "Đổi tệp" : "Chọn ảnh hoặc PDF"}
          </Button>
          {attachmentFile && (
            <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] opacity-85">
              <span className="truncate">{attachmentFile.name}</span>
              <Button
                size="sm" variant="ghost"
                onClick={() => {
                  if (attachmentInput.current) attachmentInput.current.value = "";
                  setAttachmentFile(null);
                  setPageRange("");
                }}
              >
                Bỏ chọn
              </Button>
            </div>
          )}
          {isPdf && (
            <Input
              value={pageRange}
              onChange={(e) => setPageRange(e.target.value)}
              placeholder="Khoảng trang hiển thị trên bảng (vd: 1-5, mặc định tối đa 20 trang)"
              className="mt-1.5"
              size="sm"
            />
          )}
        </div>
        <label className={`flex items-start gap-2 p-2.5 rounded-lg border cursor-pointer ${
          autoTeach
            ? "border-[var(--studio-accent)]/60 bg-[var(--studio-accent-soft)]"
            : "border-[var(--studio-line)]"
        }`}>
          <input
            type="checkbox"
            checked={autoTeach}
            onChange={(e) => setAutoTeach(e.target.checked)}
            className="mt-0.5 accent-[var(--studio-accent)]"
          />
          <div>
            <div className="font-semibold">Tự động nhờ AI soạn bài & vẽ bảng ngay</div>
            <div className="opacity-75 text-[11px]">
              AI sẽ tự tạo Bài giảng theo từng bước, vẽ trực quan lên bảng và đưa sẵn bài tập vào tab Luyện tập.
            </div>
          </div>
        </label>
      </div>
    </Modal>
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
  open, onExportPng, onExportPdf, onExportJson, onClose,
}) => {
  const formats = [
    { label: "PNG · Ảnh bảng hiện tại", run: onExportPng },
    { label: "PDF · Trang hiện tại", run: () => onExportPdf("current") },
    { label: "PDF · Tất cả trang", run: () => onExportPdf("all") },
    { label: "PDF · Chỉ lời giải AI", run: () => onExportPdf("teacher_only") },
    { label: "JSON · Sao lưu dữ liệu bảng", run: onExportJson },
  ];
  return (
    <Modal open={open} onClose={onClose} title="Xuất bảng">
      <div className="grid gap-2">
        {formats.map(({ label, run }) => (
          <Button className="studio-action-row" key={label} onClick={() => { run(); onClose(); }}>
            {label}
          </Button>
        ))}
      </div>
    </Modal>
  );
};
