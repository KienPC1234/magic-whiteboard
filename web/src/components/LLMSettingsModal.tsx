import React, { useEffect, useState } from "react";
import { Bot, Check, KeyRound, Settings2, X } from "lucide-react";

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
  hasApiKey?: boolean;
  apiKeySource?: "config" | "env" | "none";
}

interface LLMSettingsModalProps {
  open: boolean;
  dark: boolean;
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

export const LLMSettingsModal: React.FC<LLMSettingsModalProps> = ({ open, dark, onClose, onSaved }) => {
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
      .then((r) => r.json())
      .then((data) => {
        if (data?.config) setCfg(data.config);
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
        body: JSON.stringify(cfg),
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

  const inputCls = `w-full px-2.5 py-1.5 rounded-md border text-xs outline-none ${
    dark
      ? "bg-slate-950 border-slate-700 text-slate-100 focus:border-blue-500"
      : "bg-white border-slate-300 text-slate-900 focus:border-blue-500"
  }`;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 backdrop-blur-[1px] p-4"
      onClick={onClose}
    >
      <div
        className={`w-full max-w-lg rounded-xl border shadow-2xl overflow-hidden ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className={`px-4 py-3 border-b flex items-center justify-between ${
            dark ? "border-slate-700" : "border-slate-200"
          }`}
        >
          <div className="flex items-center gap-2 font-semibold text-sm">
            <Settings2 size={16} className="text-blue-600" />
            <span>Cấu hình AI Agent</span>
          </div>
          <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/15">
            <X size={15} />
          </button>
        </div>

        <div className="p-4 space-y-3.5 text-xs">
          {loading ? (
            <div className="py-6 text-center opacity-70">Đang tải cấu hình...</div>
          ) : (
            <>
              <div>
                <label className="block font-medium mb-1.5">Chế độ Agent</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    onClick={() => setCfg((prev) => ({ ...prev, provider: "openai_compat" }))}
                    className={`p-2.5 rounded-lg border text-left transition ${
                      cfg.provider === "openai_compat"
                        ? "border-blue-600 bg-blue-600/10 text-blue-600 dark:text-blue-400"
                        : dark
                        ? "border-slate-700 hover:bg-slate-800"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <div className="font-semibold flex items-center gap-1.5">
                      <Bot size={14} /> OpenAI-compatible API
                    </div>
                    <div className="text-[11px] opacity-75 mt-0.5">Nhanh, streaming trực tiếp (DeepSeek, OpenAI...)</div>
                  </button>
                  <button
                    onClick={() => setCfg((prev) => ({ ...prev, provider: "agy" }))}
                    className={`p-2.5 rounded-lg border text-left transition ${
                      cfg.provider === "agy"
                        ? "border-blue-600 bg-blue-600/10 text-blue-600 dark:text-blue-400"
                        : dark
                        ? "border-slate-700 hover:bg-slate-800"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <div className="font-semibold">Antigravity CLI (agy)</div>
                    <div className="text-[11px] opacity-75 mt-0.5">Dùng phiên agy có sẵn trên máy</div>
                  </button>
                </div>
              </div>

              {cfg.provider === "openai_compat" && (
                <>
                  <div className="flex flex-wrap gap-1.5">
                    {PRESETS.map((p) => (
                      <button
                        key={p.label}
                        onClick={() =>
                          setCfg((prev) => ({
                            ...prev,
                            baseUrl: p.baseUrl,
                            model: p.model,
                            thinkingEnabled: p.thinkingEnabled,
                            reasoningEffort: p.reasoningEffort,
                          }))
                        }
                        className={`px-2 py-1 rounded border text-[11px] transition ${
                          cfg.model === p.model && cfg.baseUrl === p.baseUrl
                            ? "border-blue-500 bg-blue-500/10 text-blue-600 dark:text-blue-400"
                            : dark
                            ? "border-slate-700 hover:bg-slate-800"
                            : "border-slate-200 hover:bg-slate-100"
                        }`}
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block font-medium mb-1">Base URL</label>
                      <input
                        className={inputCls}
                        value={cfg.baseUrl}
                        onChange={(e) => setCfg((prev) => ({ ...prev, baseUrl: e.target.value }))}
                        placeholder="https://api.deepseek.com"
                      />
                    </div>
                    <div>
                      <label className="block font-medium mb-1">Model</label>
                      <input
                        className={inputCls}
                        value={cfg.model}
                        onChange={(e) => setCfg((prev) => ({ ...prev, model: e.target.value }))}
                        placeholder="deepseek-flash"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="flex items-center justify-between font-medium mb-1">
                      <span className="inline-flex items-center gap-1">
                        <KeyRound size={12} /> API Key
                      </span>
                      {cfg.hasApiKey && (
                        <span className="text-[10px] text-emerald-600 dark:text-emerald-400">
                          Đã có ({cfg.apiKeySource === "env" ? "từ biến môi trường" : "đã lưu"})
                        </span>
                      )}
                    </label>
                    <input
                      type="password"
                      className={inputCls}
                      value={cfg.apiKey}
                      onChange={(e) => setCfg((prev) => ({ ...prev, apiKey: e.target.value }))}
                      placeholder="sk-... (để trống nếu đã đặt DEEPSEEK_API_KEY)"
                    />
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 items-end">
                    <label className="flex items-center gap-2 pb-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={cfg.thinkingEnabled}
                        onChange={(e) => setCfg((prev) => ({ ...prev, thinkingEnabled: e.target.checked }))}
                        className="accent-blue-600"
                      />
                      <span>Thinking</span>
                    </label>
                    <label className="flex items-center gap-2 pb-1.5 cursor-pointer" title="Gửi ảnh chụp bảng cho model hỗ trợ đa phương thức">
                      <input
                        type="checkbox"
                        checked={Boolean(cfg.supportsVision)}
                        onChange={(e) => setCfg((prev) => ({ ...prev, supportsVision: e.target.checked }))}
                        className="accent-blue-600"
                      />
                      <span>Vision (Ảnh)</span>
                    </label>
                    <div>
                      <label className="block font-medium mb-1">Reasoning Effort</label>
                      <select
                        className={inputCls}
                        value={cfg.reasoningEffort}
                        onChange={(e) =>
                          setCfg((prev) => ({
                            ...prev,
                            reasoningEffort: e.target.value as "low" | "medium" | "high",
                          }))
                        }
                      >
                        <option value="low">low</option>
                        <option value="medium">medium</option>
                        <option value="high">high</option>
                      </select>
                    </div>
                    <label className="flex items-center gap-2 py-2 text-xs">
                      <input type="checkbox" checked={cfg.adaptiveTools !== false}
                        onChange={(event) => setCfg((prev) => ({ ...prev, adaptiveTools: event.target.checked }))} />
                      Chỉ nạp công cụ có liên quan
                    </label>
                    <div>
                      <label className="block font-medium mb-1">Số vòng công cụ tối đa</label>
                      <input
                        type="number"
                        min={1}
                        max={20}
                        className={inputCls}
                        value={cfg.maxSteps}
                        onChange={(e) =>
                          setCfg((prev) => ({ ...prev, maxSteps: Math.max(1, Math.min(20, Number(e.target.value) || 10)) }))
                        }
                      />
                    </div>
                  </div>
                </>
              )}

              {error && (
                <div className="p-2 rounded border border-red-400/50 bg-red-500/10 text-red-600 dark:text-red-400">
                  {error}
                </div>
              )}
            </>
          )}
        </div>

        <div
          className={`px-4 py-2.5 border-t flex items-center justify-end gap-2 ${
            dark ? "border-slate-700 bg-slate-900/60" : "border-slate-200 bg-slate-50"
          }`}
        >
          <button
            onClick={onClose}
            className={`px-3 py-1.5 rounded-md border text-xs ${
              dark ? "border-slate-700 hover:bg-slate-800" : "border-slate-300 hover:bg-slate-100"
            }`}
          >
            Hủy
          </button>
          <button
            disabled={saving || loading}
            onClick={handleSave}
            className="px-3.5 py-1.5 rounded-md bg-blue-600 text-white text-xs font-medium hover:bg-blue-700 disabled:opacity-50 inline-flex items-center gap-1.5"
          >
            <Check size={13} />
            {saving ? "Đang lưu..." : "Lưu cấu hình"}
          </button>
        </div>
      </div>
    </div>
  );
};
