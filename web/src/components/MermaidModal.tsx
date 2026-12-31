import { useState } from "react";
import { Button, Input, Modal, Textarea } from "./ui";
import { MermaidWidget } from "./widgets/MermaidWidget";

interface MermaidModalProps {
  onAdd: (title: string, source: string) => Promise<boolean>;
  onClose: () => void;
}

const EXAMPLE = "flowchart LR\n  A[Đọc đề] --> B{Đủ dữ kiện?}\n  B -->|Có| C[Giải]\n  B -->|Chưa| D[Kiểm tra lại]";

export function MermaidModal({ onAdd, onClose }: MermaidModalProps) {
  const [draft, setDraft] = useState("");
  const [title, setTitle] = useState("");
  const [preview, setPreview] = useState("");
  const [validated, setValidated] = useState("");
  const [saving, setSaving] = useState(false);
  const source = draft.trim();

  return (
    <Modal open title="Sơ đồ Mermaid" onClose={onClose} maxWidthClass="max-w-2xl" footer={
      <>
        <Button disabled={!source} onClick={() => setPreview(source)}>Xem trước</Button>
        <Button variant="primary" disabled={!source || validated !== source || saving} onClick={async () => {
          setSaving(true);
          try {
            if (await onAdd(title.trim() || "Sơ đồ Mermaid", source)) onClose();
          } finally {
            setSaving(false);
          }
        }}>Chèn lên bảng</Button>
      </>
    }>
      <div className="space-y-3">
        <Input aria-label="Tên sơ đồ" placeholder="Tên sơ đồ (tùy chọn)" value={title} onChange={(e) => setTitle(e.target.value)} />
        <Textarea data-autofocus aria-label="Mã Mermaid" placeholder={EXAMPLE} rows={6}
          className="font-mono" value={draft} onChange={(e) => setDraft(e.target.value)} />
        {preview && (
          <div className="studio-mermaid-preview" aria-label="Xem trước sơ đồ">
            <MermaidWidget source={preview} onRendered={() => setValidated(preview)} onFailed={() => setValidated("")} />
          </div>
        )}
      </div>
    </Modal>
  );
}
