import { useEffect, useRef, useState } from "react";
import { Activity, BookOpen, ChartNoAxesCombined, Code2, Layers, Languages, Plus, Search, X } from "lucide-react";
import { api } from "../api";
import { NativeWidgetRenderer, hasNativeWidget } from "./widgets/WidgetRegistry";

type Subject = "Nền tảng" | "Toán học" | "Vật lý" | "Thuật toán" | "Ngoại ngữ" | "Bài đọc";
type Filter = "Tất cả" | "Kho cũ" | Subject;
export type EmbedSimulation = (title: string, url: string, key: string, initialState?: Record<string, unknown>, registryId?: string) => Promise<boolean>;

interface SimulationEntry {
  id: string;
  widgetKey?: string;
  renderer?: "native" | "iframe";
  catalog?: "foundation" | "legacy";
  title: string;
  url: string;
  subject: Subject;
  defaultParams?: Record<string, unknown>;
  goal?: string;
}

const filters: Filter[] = ["Tất cả", "Nền tảng", "Toán học", "Vật lý", "Thuật toán", "Bài đọc", "Kho cũ"];
const subjectIcons = {
  "Nền tảng": Layers,
  "Toán học": ChartNoAxesCombined,
  "Vật lý": Activity,
  "Thuật toán": Code2,
  "Ngoại ngữ": Languages,
  "Bài đọc": BookOpen,
};
const searchable = (value: string) =>
  value.toLocaleLowerCase("vi").normalize("NFD").replace(/\p{Diacritic}/gu, "").replace(/đ/g, "d");

interface SimulationLibraryProps {
  visible: boolean;
  dark: boolean;
  onEmbed: EmbedSimulation;
}

export function SimulationLibrary({ visible, dark, onEmbed }: SimulationLibraryProps) {
  const [entries, setEntries] = useState<SimulationEntry[] | null>(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState<Filter>("Tất cả");
  const [query, setQuery] = useState("");
  const [preview, setPreview] = useState<SimulationEntry | null>(null);
  const [insertingId, setInsertingId] = useState<string | null>(null);
  const [insertError, setInsertError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const previewState = useRef<Record<string, unknown>>();
  const nativePreview = preview?.renderer === "native"
    ? hasNativeWidget(preview.widgetKey || preview.id, preview.url)
    : null;

  const load = async () => {
    setLoading(true);
    setError(false);
    try {
      const registry = await api.getRegistry();
      setEntries([
        ...registry.components.map((entry): SimulationEntry => ({
          ...entry,
          title: entry.title.replace(/ Native\)/, ")"),
          subject: entry.catalog === "foundation" ? "Nền tảng"
            : entry.category.startsWith("cs/")
            ? "Thuật toán"
            : entry.category.startsWith("language/")
            ? "Ngoại ngữ"
            : entry.subject === "Toán học" || entry.category.startsWith("math/")
            ? "Toán học"
            : "Vật lý",
        })),
        ...(registry.lessons || []).map((entry): SimulationEntry => ({
          ...entry,
          renderer: "iframe",
          subject: "Bài đọc",
        })),
      ]);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (visible && entries === null && !loading && !error) void load();
  }, [visible, entries, loading, error]);

  useEffect(() => {
    if (preview && !dialogRef.current?.open) dialogRef.current?.showModal();
  }, [preview]);

  const insert = async (entry: SimulationEntry) => {
    setInsertError(null);
    setInsertingId(entry.id);
    try {
      const embedKey = entry.renderer === "native" ? (entry.widgetKey || entry.id) : entry.id;
      const embedUrl = entry.renderer === "native" ? `native://${embedKey}` : entry.url;
      const initialState = preview?.id === entry.id ? previewState.current || entry.defaultParams : entry.defaultParams;
      if (await onEmbed(entry.title, embedUrl, embedKey, initialState, entry.id)) {
        dialogRef.current?.close();
      } else {
        setInsertError("Chưa chèn được vào bảng. Hãy thử lại.");
      }
    } catch {
      setInsertError("Chưa chèn được vào bảng. Hãy thử lại.");
    } finally {
      setInsertingId(null);
    }
  };

  const needle = searchable(query.trim());
  const results = entries?.filter(
    (entry) =>
      (filter === "Kho cũ" ? entry.catalog === "legacy" : entry.catalog !== "legacy" &&
        (filter === "Tất cả" ? entry.subject !== "Bài đọc" : filter === entry.subject)) &&
      searchable(`${entry.title} ${entry.subject} ${entry.goal || ""}`).includes(needle)
  );

  return (
    <section className={visible ? "studio-library" : "hidden"} aria-label="Thư viện mô phỏng và widget">
      <div className="studio-library-header">
        <h2>Widget và mô phỏng</h2>
        <label className="studio-search">
          <Search size={16} aria-hidden="true" />
          <input
            value={query}
            type="search"
            aria-label="Tìm mô phỏng"
            placeholder="Tìm theo tên hoặc chủ đề"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <div className="studio-filters" aria-label="Lọc theo môn">
          {filters.map((subject) => (
            <button
              className="studio-button"
              type="button"
              key={subject}
              aria-pressed={filter === subject}
              onClick={() => setFilter(subject)}
            >
              {subject}
            </button>
          ))}
        </div>
      </div>
      <div className="studio-library-list" aria-busy={loading}>
        {loading && (
          <p className="studio-library-empty" role="status">
            Đang tải mô phỏng…
          </p>
        )}
        {error && (
          <div className="studio-library-empty space-y-2">
            <p role="alert">Chưa tải được thư viện mô phỏng.</p>
            <button type="button" className="studio-button" onClick={() => void load()}>
              Thử lại
            </button>
          </div>
        )}
        {results?.length === 0 && (
          <div className="studio-library-empty">
            <p>Không có kết quả phù hợp.</p>
            <button
              type="button"
              className="studio-button mt-2"
              onClick={() => {
                setFilter("Tất cả");
                setQuery("");
              }}
            >
              Xóa bộ lọc
            </button>
          </div>
        )}
        {insertError && !preview && (
          <p className="studio-library-empty" role="alert">
            {insertError}
          </p>
        )}
        {results?.map((entry) => {
          const Icon = subjectIcons[entry.subject];
          return (
            <article className="studio-library-result" key={entry.id}>
              <span className="studio-subject-icon">
                <Icon size={18} strokeWidth={1.7} />
              </span>
              <div>
                <button
                  type="button"
                  className="studio-library-name"
                  title="Mở để chạy thử"
                  onClick={() => {
                    setInsertError(null);
                    previewState.current = undefined;
                    setPreview(entry);
                  }}
                >
                  {entry.title}
                </button>
                <p className="studio-library-category">{entry.goal || entry.subject}</p>
              </div>
              <button
                type="button"
                disabled={insertingId !== null}
                className="studio-icon"
                title="Chèn lên bảng"
                aria-label={`Chèn lên bảng: ${entry.title}`}
                onClick={() => void insert(entry)}
              >
                <Plus size={17} />
              </button>
            </article>
          );
        })}
      </div>
      <dialog
        ref={dialogRef}
        className="studio-dialog"
        aria-labelledby="studio-preview-title"
        onClose={() => setPreview(null)}
        onCancel={(event) => {
          if (insertingId) event.preventDefault();
        }}
      >
        {preview && (
          <div className="studio-dialog-frame">
            <header className="studio-preview-bar">
              <h2 id="studio-preview-title">{preview.title}</h2>
              <div className="studio-preview-actions">
                <button
                  type="button"
                  className="studio-button studio-primary"
                  disabled={insertingId !== null}
                  onClick={() => void insert(preview)}
                >
                  <Plus size={16} /> {insertingId ? "Đang chèn…" : "Chèn lên bảng"}
                </button>
                <button
                  type="button"
                  className="studio-icon"
                  aria-label="Đóng bản xem thử"
                  disabled={insertingId !== null}
                  onClick={() => dialogRef.current?.close()}
                >
                  <X size={19} />
                </button>
              </div>
            </header>
            {insertError && (
              <p className="px-3 py-2 text-sm" role="alert">
                {insertError}
              </p>
            )}
            {nativePreview ? (
              <div className="studio-native-host">
                <NativeWidgetRenderer
                  simKey={nativePreview}
                  dark={dark}
                  initialState={preview.defaultParams}
                  onStateChange={(state) => { previewState.current = state; }}
                />
              </div>
            ) : (
              <iframe
                src={preview.url}
                title={`Xem thử ${preview.title}`}
                sandbox="allow-scripts allow-same-origin"
                onLoad={(event) => {
                  event.currentTarget.contentWindow?.postMessage(
                    { type: "wb_sim_theme", theme: dark ? "dark" : "light" },
                    location.origin
                  );
                }}
              />
            )}
          </div>
        )}
      </dialog>
    </section>
  );
}
