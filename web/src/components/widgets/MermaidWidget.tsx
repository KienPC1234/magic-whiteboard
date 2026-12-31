import { useEffect, useId, useRef, useState } from "react";
import mermaid from "mermaid";
import { Maximize, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";

const ALLOWED_HEADER = /^\s*(flowchart|graph|sequenceDiagram|stateDiagram(?:-v2)?|classDiagram|erDiagram|mindmap)\b/i;
const MIN_ZOOM = 0.5;
const MAX_ZOOM = 3;
const ZOOM_STEP = 0.25;

interface MermaidWidgetProps {
  source: string;
  dark?: boolean;
  expanded?: boolean;
  revision?: number;
  onRendered?: () => void;
  onFailed?: (message: string) => void;
}

export function MermaidWidget({ source, dark = false, expanded = false, revision, onRendered, onFailed }: MermaidWidgetProps) {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const callbacks = useRef({ onRendered, onFailed });
  const surfaceRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<{ x: number; y: number; sl: number; st: number } | null>(null);
  const renderKey = `${dark ? "dark" : "light"}:${source}`;
  const [result, setResult] = useState<{ key: string; svg?: string; error?: string }>();
  const [zoom, setZoom] = useState(1);
  const [fitMode, setFitMode] = useState(true);
  const [panning, setPanning] = useState(false);
  callbacks.current = { onRendered, onFailed };

  useEffect(() => {
    setFitMode(true);
    setZoom(1);
  }, [source]);

  useEffect(() => {
    let disposed = false;
    const render = async () => {
      try {
        if (source.length > 8000 || !ALLOWED_HEADER.test(source) || source.includes("%%{")) {
          throw new Error(
            "Hỗ trợ flowchart, graph, sequenceDiagram, stateDiagram-v2, classDiagram, erDiagram hoặc mindmap (tối đa 8.000 ký tự, không dùng directive %%{)."
          );
        }
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "stricter",
          theme: dark ? "dark" : "default",
          maxTextSize: 8000,
          maxEdges: 80,
          suppressErrorRendering: true,
        });
        const { svg } = await mermaid.render(`studio-mermaid-${id}-${dark ? "d" : "l"}`, source);
        if (!disposed) setResult({ key: renderKey, svg });
      } catch (error) {
        const message = error instanceof Error ? error.message.split("\n")[0] : "Không dựng được sơ đồ.";
        if (!disposed) setResult({ key: renderKey, error: message });
      }
    };
    void render();
    return () => { disposed = true; };
  }, [dark, id, renderKey, source]);

  useEffect(() => {
    if (result?.key !== renderKey) return;
    if (result.error) callbacks.current.onFailed?.(result.error);
    if (result.svg) callbacks.current.onRendered?.();
  }, [renderKey, result, revision]);

  const changeZoom = (delta: number) => {
    setFitMode(false);
    setZoom((prev) => {
      const base = fitMode ? 1 : prev;
      return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Number((base + delta).toFixed(2))));
    });
  };

  if (result?.key !== renderKey) return <p role="status" className="p-3 text-sm">Đang dựng sơ đồ…</p>;
  if (result.error) return <p role="alert" className="p-3 text-sm">{result.error}</p>;

  return (
    <div
      className="relative w-full h-full flex flex-col min-h-0"
      onWheel={(event) => {
        if (!event.ctrlKey && !event.metaKey) return;
        event.preventDefault();
        event.stopPropagation();
        changeZoom(event.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP);
      }}
    >
      <style>{`
        .studio-mermaid-fit { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; }
        .studio-mermaid-fit svg { width: 100% !important; height: 100% !important; max-width: 100% !important; max-height: 100% !important; display: block; }
        .studio-mermaid-zoom-inner svg { width: 100% !important; max-width: none !important; height: auto !important; display: block; }
      `}</style>
      {(expanded || !fitMode) && (
        <div
          className={`flex items-center justify-end gap-1 px-2 py-1 border-b shrink-0 text-[11px] ${
            dark ? "bg-slate-900/80 border-slate-800 text-slate-200" : "bg-slate-50 border-slate-200 text-slate-700"
          }`}
        >
          <button
            type="button"
            className="studio-icon size-6"
            disabled={!fitMode && zoom <= MIN_ZOOM}
            onClick={() => changeZoom(-ZOOM_STEP)}
            aria-label="Thu nhỏ sơ đồ"
            title="Thu nhỏ (Ctrl + cuộn xuống)"
          >
            <ZoomOut size={13} />
          </button>
          <button
            type="button"
            onClick={() => { setFitMode(true); setZoom(1); }}
            className="font-mono min-w-[3.4rem] px-1 text-center select-none rounded hover:bg-slate-500/15"
            title="Đưa về chế độ vừa khung (hiện toàn bộ sơ đồ)"
          >
            {fitMode ? "Vừa" : `${Math.round(zoom * 100)}%`}
          </button>
          <button
            type="button"
            className="studio-icon size-6"
            disabled={!fitMode && zoom >= MAX_ZOOM}
            onClick={() => changeZoom(ZOOM_STEP)}
            aria-label="Phóng to sơ đồ"
            title="Phóng to (Ctrl + cuộn lên)"
          >
            <ZoomIn size={13} />
          </button>
          <button
            type="button"
            className="studio-icon size-6"
            disabled={fitMode}
            onClick={() => { setFitMode(true); setZoom(1); }}
            aria-label="Đặt lại tỉ lệ vừa khung"
            title="Hiện toàn bộ sơ đồ (Vừa khung)"
          >
            {fitMode ? <Maximize size={12} /> : <RotateCcw size={12} />}
          </button>
        </div>
      )}
      <div className="relative flex-1 min-h-0 w-full">
        <div
          ref={surfaceRef}
          onPointerDown={(event) => {
            if (fitMode || event.button !== 0 || !surfaceRef.current) return;
            dragRef.current = {
              x: event.clientX,
              y: event.clientY,
              sl: surfaceRef.current.scrollLeft,
              st: surfaceRef.current.scrollTop,
            };
            setPanning(true);
            event.currentTarget.setPointerCapture(event.pointerId);
          }}
          onPointerMove={(event) => {
            if (!dragRef.current || !surfaceRef.current) return;
            surfaceRef.current.scrollLeft = dragRef.current.sl - (event.clientX - dragRef.current.x);
            surfaceRef.current.scrollTop = dragRef.current.st - (event.clientY - dragRef.current.y);
          }}
          onPointerUp={() => {
            dragRef.current = null;
            setPanning(false);
          }}
          onPointerCancel={() => {
            dragRef.current = null;
            setPanning(false);
          }}
          className={`studio-mermaid-surface absolute inset-0 ${
            fitMode ? "overflow-hidden" : panning ? "overflow-auto cursor-grabbing select-none" : "overflow-auto cursor-grab"
          }`}
        >
          {fitMode ? (
            <div
              className="studio-mermaid-fit"
              dangerouslySetInnerHTML={{ __html: result.svg || "" }}
            />
          ) : (
            <div
              className="studio-mermaid-zoom-inner mx-auto"
              style={{ width: `${Math.round(zoom * 100)}%` }}
              dangerouslySetInnerHTML={{ __html: result.svg || "" }}
            />
          )}
        </div>
      </div>
    </div>
  );
}
