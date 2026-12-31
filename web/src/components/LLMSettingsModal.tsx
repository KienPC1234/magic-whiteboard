import React, { useEffect, useState } from "react";
import { Check, KeyRound } from "lucide-react";
import { Button, Input, Modal, Select } from "./ui";

type ResponseLanguage = "auto" | "vi" | "en";

export interface LLMConfig {
  provider: "agy" | "openai_compat";
  baseUrl: string;
  apiKey: string;
  model: string;
  thinkingEnabled: boolean;
  reasoningEffort: "low" | "medium" | "high";
  supportsVision?: boolean;
  temperature: number;
  maxSteps: number;
  adaptiveTools?: boolean;
  responseLanguage?: ResponseLanguage;
  hasApiKey?: boolean;
  apiKeySource?: "config" | "env" | "none";
}

interface LLMSettingsModalProps {
  open: boolean;

  onClose: () => void;
  onSaved: (cfg: LLMConfig) => void;
}

const PRESETS = [
  {
    label: "DeepSeek Flash",
    baseUrl: "https://api.deepseek.com",
    model: "deepseek-flash",
    thinkingEnabled: true,
    reasoningEffort: "high" as const,
  },
  {
    label: "DeepSeek V4 Pro",
    baseUrl: "https://api.deepseek.com",
    model: "deepseek-v4-pro",
    thinkingEnabled: true,
    reasoningEffort: "high" as const,
  },
  {
    label: "OpenAI GPT-4o",
    baseUrl: "https://api.openai.com/v1",
    model: "gpt-4o",
    thinkingEnabled: false,
    reasoningEffort: "medium" as const,
  },
  {
    label: "Ollama Local",
    baseUrl: "http://127.0.0.1:11434/v1",
    model: "qwen2.5:14b",
    thinkingEnabled: false,
    reasoningEffort: "medium" as const,
  },
];

export const LLMSettingsModal: React.FC<LLMSettingsModalProps> = ({ open, onClose, onSaved }) => {
  const [cfg, setCfg] = useState<LLMConfig>({
    provider: "openai_compat",
    baseUrl: "https://api.deepseek.com",
    apiKey: "",
    model: "deepseek-flash",
    thinkingEnabled: true,
    reasoningEffort: "high",
    supportsVision: false,
    temperature: 0.3,
    maxSteps: 10,
  });
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setError(null);
    fetch("/api/classroom/llm-config")
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (data?.config) setCfg({ ...data.config, apiKey: "" });
      })
      .catch((err) => setError(`Không tải được cấu hình: ${err.message}`))
      .finally(() => setLoading(false));
  }, [open]);

  if (!open) return null;

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const r = await fetch("/api/classroom/llm-config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...cfg, apiKey: cfg.apiKey.trim() || undefined }),
      });
      if (!r.ok) {
        const txt = await r.text();
        throw new Error(txt || `HTTP ${r.status}`);
      }
      const data = await r.json();
      onSaved(data.config);
      onClose();
    } catch (err: any) {
      setError(`Lưu thất bại: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Cài đặt AI"
      maxWidthClass="max-w-xl"
      footer={
        <>
          <Button onClick={onClose}>Hủy</Button>
          <Button variant="primary" disabled={saving || loading} onClick={() => void handleSave()}>
            <Check size={15} /> {saving ? "Đang lưu…" : "Lưu cấu hình"}
          </Button>
        </>
      }
    >
      {loading ? (
        <p role="status">Đang tải cấu hình…</p>
      ) : (
        <div className="studio-settings-form">
          <div>
            <span className="studio-form-label">Kết nối</span>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Kết nối">
              <Button aria-pressed={cfg.provider === "openai_compat"} onClick={() => setCfg((prev) => ({ ...prev, provider: "openai_compat" }))}>
                API tương thích OpenAI
              </Button>
              <Button aria-pressed={cfg.provider === "agy"} onClick={() => setCfg((prev) => ({ ...prev, provider: "agy" }))}>
                Antigravity CLI
              </Button>
            </div>
          </div>

          <div>
            <span className="studio-form-label">Ngôn ngữ trả lời</span>
            <Select<ResponseLanguage>
              label="Ngôn ngữ trả lời"
              value={cfg.responseLanguage ?? "vi"}
              onValueChange={(responseLanguage) => setCfg((previous) => ({ ...previous, responseLanguage }))}
              options={[
                { value: "vi", label: "Tiếng Việt" },
                { value: "en", label: "English" },
                { value: "auto", label: "Theo ngôn ngữ câu hỏi" },
              ]}
            />
          </div>

          {cfg.provider === "openai_compat" && (
            <>
              <div>
                <span className="studio-form-label">Cấu hình mẫu</span>
                <div className="flex flex-wrap gap-2">
                  {PRESETS.map(({ label, ...preset }) => (
                    <Button key={label} size="sm" aria-pressed={cfg.model === preset.model && cfg.baseUrl === preset.baseUrl}
                      onClick={() => setCfg((prev) => ({ ...prev, ...preset }))}>
                      {label}
                    </Button>
                  ))}
                </div>
              </div>

              <div className="studio-form-grid">
                <label>
                  <span className="studio-form-label">Base URL</span>
                  <Input value={cfg.baseUrl} onChange={(e) => setCfg((prev) => ({ ...prev, baseUrl: e.target.value }))} />
                </label>
                <label>
                  <span className="studio-form-label">Model</span>
                  <Input value={cfg.model} onChange={(e) => setCfg((prev) => ({ ...prev, model: e.target.value }))} />
                </label>
              </div>

              <label>
                <span className="studio-form-label"><span className="flex items-center gap-1.5"><KeyRound size={13} /> API key</span></span>
                <Input type="password" autoComplete="new-password" value={cfg.apiKey}
                  onChange={(e) => setCfg((prev) => ({ ...prev, apiKey: e.target.value }))}
                  placeholder={cfg.hasApiKey ? "Để trống để dùng khóa hiện tại" : "Nhập API key"} />
                {cfg.hasApiKey && (
                  <span className="text-xs text-[var(--studio-muted)]">
                    {cfg.apiKeySource === "env" ? "Đang dùng khóa từ biến môi trường." : "Đã lưu API key."}
                  </span>
                )}
              </label>

              <div className="studio-form-grid">
                <div>
                  <span className="studio-form-label">Mức suy luận</span>
                  <Select<LLMConfig["reasoningEffort"]>
                    label="Mức suy luận"
                    value={cfg.reasoningEffort}
                    onValueChange={(reasoningEffort) => setCfg((prev) => ({ ...prev, reasoningEffort }))}
                    options={[
                      { value: "low", label: "Thấp" },
                      { value: "medium", label: "Vừa" },
                      { value: "high", label: "Cao" },
                    ]}
                  />
                </div>
                <label>
                  <span className="studio-form-label">Số vòng công cụ tối đa</span>
                  <Input type="number" min={1} max={20} value={cfg.maxSteps} onChange={(e) =>
                    setCfg((prev) => ({ ...prev, maxSteps: Math.max(1, Math.min(20, Number(e.target.value) || 10)) }))
                  } />
                </label>
              </div>

              <div className="studio-preview-surface px-3 py-1">
                <label className="studio-check">
                  <input type="checkbox" checked={cfg.thinkingEnabled}
                    onChange={(e) => setCfg((prev) => ({ ...prev, thinkingEnabled: e.target.checked }))} />
                  Bật suy luận
                </label>
                <label className="studio-check">
                  <input type="checkbox" checked={Boolean(cfg.supportsVision)}
                    onChange={(e) => setCfg((prev) => ({ ...prev, supportsVision: e.target.checked }))} />
                  Cho phép gửi ảnh bảng
                </label>
                <label className="studio-check">
                  <input type="checkbox" checked={cfg.adaptiveTools !== false}
                    onChange={(e) => setCfg((prev) => ({ ...prev, adaptiveTools: e.target.checked }))} />
                  Chỉ nạp công cụ có liên quan
                </label>
              </div>
            </>
          )}
          {error && <p role="alert" className="studio-error">{error}</p>}
        </div>
      )}
    </Modal>
  );
};
