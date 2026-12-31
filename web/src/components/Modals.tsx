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
      return katex.renderToString(latex, { displayMode: true, strict: false, throwOnError: false });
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
  prompt: string;
  customTitle: boolean;
  level: string;
  goal: string;
  attachmentFile?: File | null;
  pageRange?: string;
}

interface NewSessionModalProps {
  open: boolean;
  onCreate: (title: string, subject: string, options: NewSessionOptions) => Promise<void>;
  onClose: () => void;
}

export const NewSessionModal: React.FC<NewSessionModalProps> = ({ open, onCreate, onClose }) => {
  const [prompt, setPrompt] = useState("");
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [level, setLevel] = useState("Tự điều chỉnh");
  const [goal, setGoal] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [attachmentFile, setAttachmentFile] = useState<File | null>(null);
  const attachmentInput = useRef<HTMLInputElement>(null);
  const [pageRange, setPageRange] = useState("");
  if (!open) return null;
  const isPdf = Boolean(attachmentFile?.name.toLowerCase().endsWith(".pdf"));
  const submit = async (startLearning: boolean) => {
    if (creating) return;
    const request = prompt.trim();
    const topic = request
      .replace(/^(?:(?:mình|em|tôi)\s+muốn\s+học|(?:hãy\s+)?(?:dạy|giảng|giải thích)(?:\s+(?:cho\s+)?(?:mình|tôi|em))?|cho\s+(?:mình|tôi|em)\s+(?:biết\s+)?về)(?:\s+về)?\s*/iu, "")
      .replace(/\s+từ đầu(?:[\s,.!?].*)?$/iu, "")
      .replace(/\s+(?:tường tận|chi tiết|kỹ|kĩ|đầy đủ)(?:\s+nhất)?[.!?]*$/iu, "")
      .replace(/[.!?]+$/u, "")
      .replace(/\s+/g, " ");
    const shortened = topic.length > 64 ? topic.slice(0, 61).replace(/\s+\S*$/, "") + "…" : topic;
    const suggestedTitle = shortened ? shortened[0].toLocaleUpperCase("vi") + shortened.slice(1) : "";
    setCreating(true);
    setError("");
    try {
      await onCreate(title.trim() || suggestedTitle || attachmentFile?.name.replace(/\.[^.]+$/, "") || "Bảng mới", subject.trim(), {
        prompt: startLearning ? request : "",
        customTitle: Boolean(title.trim()),
        level: level === "Tự điều chỉnh" ? "" : level,
        goal: goal.trim(),
        attachmentFile,
        pageRange: isPdf ? pageRange.trim() : undefined,
      });
      setPrompt("");
      setTitle("");
      setSubject("");
      setGoal("");
      setAttachmentFile(null);
      setPageRange("");
      onClose();
    } catch {
      setError("Chưa mở được bảng. Bạn có thể thử lại.");
    } finally {
      setCreating(false);
    }
  };
  return (
    <Modal
      open={open}
      onClose={() => { if (!creating) onClose(); }}
      title="Tạo bảng mới"
      footer={
        <>
          {prompt.trim() && <Button size="sm" disabled={creating} onClick={() => void submit(false)}>Chỉ tạo bảng</Button>}
          <Button variant="primary" size="sm" disabled={creating} onClick={() => void submit(Boolean(prompt.trim()))}>
            {creating ? "Đang mở bảng…" : prompt.trim() ? "Bắt đầu học" : attachmentFile ? "Mở tài liệu trên bảng" : "Tạo bảng trống"}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <div>
          <label htmlFor="lesson-prompt" className="studio-form-label">Hôm nay bạn muốn tìm hiểu điều gì?</label>
          <Textarea
            id="lesson-prompt"
            data-autofocus
            rows={3}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && prompt.trim()) {
                e.preventDefault();
                void submit(true);
              }
            }}
            placeholder="Ví dụ: Dạy mình về đạo hàm từ đầu."
          />
        </div>
        <div>
          <input ref={attachmentInput} type="file" hidden accept=".pdf,.png,.jpg,.jpeg,.webp"
            onChange={(e) => setAttachmentFile(e.target.files?.[0] ?? null)} />
          <Button size="sm" onClick={() => attachmentInput.current?.click()}>
            <Paperclip size={15} /> {attachmentFile ? "Đổi tệp" : "Chọn ảnh hoặc PDF"}
          </Button>
          {attachmentFile && (
            <div className="mt-1.5 flex items-center justify-between gap-2 text-sm">
              <span className="truncate">{attachmentFile.name}</span>
              <Button size="sm" variant="ghost" onClick={() => {
                if (attachmentInput.current) attachmentInput.current.value = "";
                setAttachmentFile(null);
                setPageRange("");
              }}>Bỏ chọn</Button>
            </div>
          )}
        </div>
        <details className="space-y-3">
          <summary className="cursor-pointer py-1 text-sm">Tùy chọn bảng</summary>
          <div>
            <label htmlFor="lesson-title" className="studio-form-label">Tên bảng</label>
            <Input id="lesson-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Tự đặt theo câu hỏi" />
          </div>
          <div className="studio-form-grid">
            <div>
              <label htmlFor="lesson-subject" className="studio-form-label">Môn học</label>
              <Input id="lesson-subject" value={subject} onChange={(event) => setSubject(event.target.value)}
                placeholder="Để AI xác định theo nội dung" />
            </div>
            <div>
              <span className="studio-form-label">Mức độ</span>
              <Select label="Mức độ" value={level} onValueChange={setLevel}
                options={["Tự điều chỉnh", "Cơ bản", "Chuyên sâu"].map((value) => ({ value, label: value }))} />
            </div>
          </div>
          <div>
            <label htmlFor="lesson-goal" className="studio-form-label">Yêu cầu thêm</label>
            <Input id="lesson-goal" value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="Ví dụ: Mình đang học lớp 9" />
          </div>
          {isPdf && (
            <Input value={pageRange} onChange={(e) => setPageRange(e.target.value)}
              aria-label="Khoảng trang PDF" placeholder="Khoảng trang PDF, ví dụ 1-5" />
          )}
        </details>
        {error && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{error}</p>}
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
