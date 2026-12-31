import React, { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import katex from "katex";
import { Printer, X } from "lucide-react";
import { api } from "../api";
import type { BoardElement, ExplanationLevel, LectureInfo, LectureStep, PageInfo } from "../types";
import { RichText } from "./RichText";
import { MermaidWidget } from "./widgets/MermaidWidget";
import { PlotWidget, type PlotSpec } from "./widgets/PlotWidget";
import { hasNativeWidget, NativeWidgetRenderer } from "./widgets/WidgetRegistry";

const LEVEL_LABELS: Record<ExplanationLevel, string> = {
  intuition: "Trực giác",
  basic: "Giải thích cơ bản",
  detailed: "Giải thích chi tiết",
  proof: "Chứng minh toán học",
  application: "Ứng dụng thực tế",
  advanced: "Kiến thức nâng cao",
};

const GRAPHIC_TYPES = new Set(["stroke", "highlight", "arrow", "shape"]);

function renderLatex(src: string, displayMode = true): string {
  try {
    return katex.renderToString(src, { displayMode, strict: false, throwOnError: false });
  } catch {
    return src;
  }
}

export type PrintMode =
  | { kind: "lecture" }
  | { kind: "board"; scope: "current" | "all" | "teacher_only"; activePageId: string };

interface PrintViewProps {
  open: boolean;
  sessionId: string;
  sessionTitle?: string;
  sessionSubject?: string;
  pages: PageInfo[];
  lecture?: LectureInfo | null;
  steps?: LectureStep[];
  mode: PrintMode;
  raw?: boolean;
  onClose: () => void;
}

const BoardGraphicsPreview: React.FC<{ elements: BoardElement[] }> = ({ elements }) => {
  const { vbX, vbY, vbW, vbH } = useMemo(() => {
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const el of elements) {
      if (el.points && el.points.length > 0) {
        for (const [px, py] of el.points) {
          minX = Math.min(minX, px);
          minY = Math.min(minY, py);
          maxX = Math.max(maxX, px);
          maxY = Math.max(maxY, py);
        }
      } else {
        minX = Math.min(minX, el.x);
        minY = Math.min(minY, el.y);
        maxX = Math.max(maxX, el.x + Math.max(el.width, 10));
        maxY = Math.max(maxY, el.y + Math.max(el.height, 10));
      }
    }
    if (!Number.isFinite(minX)) return { vbX: 0, vbY: 0, vbW: 400, vbH: 200 };
    const pad = 20;
    return {
      vbX: minX - pad,
      vbY: minY - pad,
      vbW: Math.max(maxX - minX + pad * 2, 60),
      vbH: Math.max(maxY - minY + pad * 2, 40),
    };
  }, [elements]);

  return (
    <div className="print-card border border-slate-200 rounded-lg bg-white p-2">
      <div className="text-[11px] font-semibold text-slate-600 mb-1.5">Nét vẽ & hình khối trên bảng</div>
      <svg
        viewBox={`${vbX} ${vbY} ${vbW} ${vbH}`}
        className="w-full max-h-[340px] block"
        preserveAspectRatio="xMidYMid meet"
      >
        {elements.map((el) => {
          const stroke = el.style?.strokeColor || "#0f172a";
          const sw = Math.max(1, el.style?.strokeWidth || 2);
          const opacity = el.type === "highlight" ? Math.min(0.45, el.style?.opacity ?? 0.35) : (el.style?.opacity ?? 1);
          if ((el.type === "stroke" || el.type === "highlight" || el.type === "arrow") && el.points && el.points.length >= 2) {
            const d = el.points.map((p, idx) => `${idx === 0 ? "M" : "L"} ${p[0]} ${p[1]}`).join(" ");
            return <path key={el.id} d={d} fill="none" stroke={stroke} strokeWidth={sw} strokeOpacity={opacity} strokeLinecap="round" strokeLinejoin="round" />;
          }
          if (el.type === "shape") {
            const fill = el.style?.fillColor && el.style.fillColor !== "transparent" ? el.style.fillColor : "none";
            if (el.shapeType === "circle" || el.shapeType === "ellipse") {
              return (
                <ellipse
                  key={el.id}
                  cx={el.x + el.width / 2}
                  cy={el.y + el.height / 2}
                  rx={Math.max(el.width / 2, 1)}
                  ry={Math.max(el.height / 2, 1)}
                  fill={fill}
                  stroke={stroke}
                  strokeWidth={sw}
                  opacity={opacity}
                />
              );
            }
            return (
              <rect
                key={el.id}
                x={el.x}
                y={el.y}
                width={Math.max(el.width, 1)}
                height={Math.max(el.height, 1)}
                fill={fill}
                stroke={stroke}
                strokeWidth={sw}
                opacity={opacity}
              />
            );
          }
          return null;
        })}
      </svg>
    </div>
  );
};

const BoardElementPreview: React.FC<{ el: BoardElement; pageTitle?: string; compact?: boolean }> = ({
  el,
  pageTitle,
  compact = false,
}) => {
  const mermaidSource = typeof el.meta?.mermaid === "string" ? el.meta.mermaid : null;
  const plotSpec = el.type === "graph" ? (el.meta?.plot as PlotSpec | undefined) : undefined;
  const nativeKey = el.type === "simulation" && !mermaidSource && !plotSpec
    ? hasNativeWidget(el.meta?.simKey, el.content)
    : null;
  const savedParams = el.meta?.simParams ?? el.meta?.state;
  const isPlainContent = el.type === "text" || el.type === "sticky" || el.type === "question_marker";
  const defaultTitle =
    el.meta?.title ||
    plotSpec?.title ||
    (el.type === "formula" ? "Công thức" : el.type === "sticky" ? "Ghi chú" : el.type === "image" ? "Hình ảnh" : el.type);

  if (compact && isPlainContent && !el.meta?.title) {
    return (
      <div
        className={`print-card rounded-lg px-3 py-2 text-sm text-slate-900 leading-relaxed ${
          el.type === "sticky"
            ? "bg-amber-50 border border-amber-300"
            : el.type === "question_marker"
              ? "bg-rose-50 border border-rose-300"
              : "bg-white border border-transparent"
        }`}
      >
        <RichText text={el.content || el.mathSource || ""} />
      </div>
    );
  }

  if (compact && el.type === "formula") {
    return (
      <div
        className="print-card px-3 py-2 rounded-lg bg-slate-50 border border-slate-200 text-center overflow-x-auto"
        dangerouslySetInnerHTML={{ __html: renderLatex(el.mathSource || el.content, true) }}
      />
    );
  }

  return (
    <div className="print-card border border-slate-300 rounded-lg bg-white overflow-hidden">
      <div className="px-2.5 py-1.5 bg-slate-100 border-b border-slate-200 flex items-center justify-between gap-2 text-[11px] font-semibold text-slate-700">
        <span className="truncate">{defaultTitle}</span>
        {pageTitle && <span className="px-1.5 py-0.5 rounded bg-blue-100 text-blue-800 text-[10px] shrink-0">{pageTitle}</span>}
      </div>
      <div className="p-2.5 text-sm text-slate-900">
        {(el.type === "image" || el.type === "pdf_page") && el.content ? (
          <img src={el.content} alt={defaultTitle} className="max-w-full max-h-[420px] mx-auto block object-contain" />
        ) : mermaidSource ? (
          <div className="w-full h-[320px] flex flex-col">
            <MermaidWidget source={mermaidSource} dark={false} expanded={false} />
          </div>
        ) : plotSpec ? (
          <div className="w-full h-[260px]">
            <PlotWidget spec={plotSpec} dark={false} />
          </div>
        ) : nativeKey ? (
          <div className="w-full overflow-visible">
            <NativeWidgetRenderer simKey={nativeKey} dark={false} initialState={savedParams} />
          </div>
        ) : el.type === "formula" ? (
          <div
            className="text-center overflow-x-auto py-1"
            dangerouslySetInnerHTML={{ __html: renderLatex(el.mathSource || el.content, true) }}
          />
        ) : el.type === "simulation" ? (
          <div className="text-xs text-slate-600 py-2">
            Mô phỏng tương tác HTML5: <span className="font-medium text-slate-800">{defaultTitle}</span>
          </div>
        ) : (
          <RichText text={el.content || el.mathSource || ""} />
        )}
      </div>
    </div>
  );
};

export const PrintView: React.FC<PrintViewProps> = ({
  open,
  sessionId,
  sessionTitle,
  sessionSubject,
  pages,
  lecture,
  steps = [],
  mode,
  raw = false,
  onClose,
}) => {
  const [elementsByPage, setElementsByPage] = useState<Record<string, BoardElement[]>>({});
  const [loading, setLoading] = useState(false);
  const [includeBoardAppendix, setIncludeBoardAppendix] = useState(false);

  const orderedPages = useMemo(() => {
    const sorted = [...pages].sort((a, b) => a.indexOrder - b.indexOrder);
    if (mode.kind === "board" && mode.scope === "current") {
      return sorted.filter((p) => p.id === mode.activePageId);
    }
    return sorted;
  }, [pages, mode]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    Promise.all(
      orderedPages.map((p) =>
        api
          .getState(sessionId, p.id)
          .then((res) => [p.id, res.elements || []] as const)
          .catch(() => [p.id, [] as BoardElement[]] as const)
      )
    )
      .then((entries) => {
        if (cancelled) return;
        const next: Record<string, BoardElement[]> = {};
        for (const [pid, els] of entries) next[pid] = els;
        setElementsByPage(next);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, orderedPages, sessionId]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const { allElementsMap, pageTitleMap, appendixByPage } = useMemo(() => {
    const map = new Map<string, BoardElement>();
    const titles: Record<string, string> = {};
    const linkedIds = new Set<string>();
    for (const s of steps) {
      for (const id of s.elementIds) linkedIds.add(id);
    }
    const appendix: Array<{ page: PageInfo; items: BoardElement[] }> = [];
    for (const p of orderedPages) {
      titles[p.id] = p.title || `Trang ${p.indexOrder + 1}`;
      const els = (elementsByPage[p.id] || []).filter((e) => !e.hidden);
      for (const el of els) map.set(el.id, el);
      const richUnlinked = els.filter(
        (el) =>
          !linkedIds.has(el.id) &&
          (el.type === "image" || el.type === "graph" || el.type === "simulation" || el.type === "formula" || typeof el.meta?.mermaid === "string")
      );
      if (richUnlinked.length > 0) appendix.push({ page: p, items: richUnlinked });
    }
    return { allElementsMap: map, pageTitleMap: titles, appendixByPage: appendix };
  }, [elementsByPage, orderedPages, steps]);

  if (!open) return null;

  const isBoard = mode.kind === "board";
  const multiPage = orderedPages.length > 1;
  const docTitle = isBoard
    ? (sessionTitle || "Bảng trắng MagicBoard")
    : (lecture?.title || sessionTitle || "Bài giảng MagicBoard");
  const docSubject = isBoard ? (sessionSubject || "Tổng hợp") : (lecture?.subject || sessionSubject || "Tổng hợp");
  const scopeLabel =
    isBoard && mode.scope === "teacher_only"
      ? "Chỉ lời giải AI"
      : isBoard && mode.scope === "current"
        ? "Trang hiện tại"
        : isBoard
          ? "Tất cả trang"
          : `${steps.length} bước giảng`;

  return createPortal(
    <div
      data-print-ready={loading ? undefined : "true"}
      className={
        raw
          ? "studio-print-root bg-white text-slate-900 min-h-screen w-full"
          : "studio-print-root fixed inset-0 z-[200] bg-slate-100 text-slate-900 overflow-auto"
      }
    >
      {!raw && (
        <div className="no-print sticky top-0 z-10 bg-white border-b border-slate-200 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 shadow-sm">
          <div className="text-sm font-semibold truncate">
            Xem trước in / Xuất PDF: {docTitle}
            {loading && <span className="ml-2 text-xs font-normal text-slate-500">Đang tải nội dung bảng…</span>}
          </div>
          <div className="flex items-center gap-2">
            {!isBoard && (
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={includeBoardAppendix}
                  onChange={(e) => setIncludeBoardAppendix(e.target.checked)}
                />
                Kèm ảnh/sơ đồ chưa gắn bước
              </label>
            )}
            <button
              type="button"
              disabled={loading}
              onClick={() => window.print()}
              className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold inline-flex items-center gap-1.5 hover:bg-blue-700 disabled:opacity-50"
            >
              <Printer size={14} /> In / Lưu PDF
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg border border-slate-300 hover:bg-slate-100"
              aria-label="Đóng xem trước in"
            >
              <X size={16} />
            </button>
          </div>
        </div>
      )}

      <article className={raw ? "w-full px-6 py-4 bg-white print-article" : "max-w-[900px] mx-auto my-6 px-6 py-8 bg-white shadow-sm rounded-xl print-article"}>
        <header className="border-b-2 border-slate-200 pb-4 mb-6">
          <h1 className="text-2xl font-bold text-slate-900 m-0">{docTitle}</h1>
          <p className="text-xs text-slate-500 mt-1 mb-0">
            Môn học: {docSubject} · {scopeLabel}
            {multiPage ? ` · ${orderedPages.length} trang bảng` : ""}
          </p>
          {!isBoard && lecture?.summary && (
            <p className="text-sm text-slate-700 mt-3 mb-0 leading-relaxed">{lecture.summary}</p>
          )}
        </header>

        {isBoard ? (
          <div className="space-y-8">
            {orderedPages.map((page, pageIdx) => {
              const rawEls = (elementsByPage[page.id] || []).filter((e) => !e.hidden);
              const filtered = mode.scope === "teacher_only"
                ? rawEls.filter((e) => e.author === "agent" || e.author === "system")
                : rawEls;
              const pdfBgs = filtered.filter((e) => e.type === "pdf_page");
              const graphicEls = filtered.filter((e) => GRAPHIC_TYPES.has(e.type));
              const contentEls = filtered
                .filter((e) => e.type !== "pdf_page" && !GRAPHIC_TYPES.has(e.type))
                .sort((a, b) => (Math.abs(a.y - b.y) > 16 ? a.y - b.y : a.x - b.x));

              return (
                <section
                  key={page.id}
                  className={pageIdx > 0 ? "pt-6 border-t-2 border-slate-200 space-y-3" : "space-y-3"}
                >
                  {multiPage && (
                    <h2 className="print-heading text-lg font-bold text-blue-700 mt-0 mb-2">
                      {page.title || `Trang ${page.indexOrder + 1}`}
                    </h2>
                  )}
                  {pdfBgs.map((bg) => (
                    <BoardElementPreview key={bg.id} el={bg} compact />
                  ))}
                  {contentEls.length === 0 && graphicEls.length === 0 && pdfBgs.length === 0 ? (
                    <p className="text-xs text-slate-500 italic">Trang này không có nội dung phù hợp để xuất.</p>
                  ) : (
                    contentEls.map((el) => <BoardElementPreview key={el.id} el={el} compact />)
                  )}
                  {graphicEls.length > 0 && <BoardGraphicsPreview elements={graphicEls} />}
                </section>
              );
            })}
          </div>
        ) : (
          <>
            <div className="space-y-6">
              {steps.map((s, idx) => {
                const linked = s.elementIds
                  .map((id) => allElementsMap.get(id))
                  .filter((e): e is BoardElement => Boolean(e) && !e!.hidden);
                return (
                  <section key={s.id} className="border border-slate-200 rounded-xl p-5 bg-white">
                    <h2 className="print-heading text-lg font-bold text-blue-700 mt-0 mb-3">
                      {idx + 1}. {s.title}
                    </h2>
                    {s.narration && (
                      <div className="text-sm leading-relaxed text-slate-800 mb-3">
                        <RichText text={s.narration} />
                      </div>
                    )}
                    {s.formulas.length > 0 && (
                      <div className="space-y-2 mb-3">
                        {s.formulas.map((f, fIdx) => (
                          <div
                            key={fIdx}
                            className="print-card px-3 py-2 rounded-lg bg-slate-50 border border-slate-200 text-center overflow-x-auto"
                            dangerouslySetInnerHTML={{ __html: renderLatex(f, true) }}
                          />
                        ))}
                      </div>
                    )}
                    {linked.length > 0 && (
                      <div className="grid grid-cols-1 gap-3 mb-3">
                        {linked.map((el) => (
                          <BoardElementPreview
                            key={el.id}
                            el={el}
                            pageTitle={multiPage ? pageTitleMap[el.pageId] : undefined}
                          />
                        ))}
                      </div>
                    )}
                    {s.explanations.map((exp) => (
                      <div
                        key={exp.id}
                        className="print-card mt-2.5 p-3 rounded-lg bg-blue-50 border-l-4 border-blue-500 text-xs text-slate-800"
                      >
                        <div className="font-semibold text-blue-900 mb-1">
                          {LEVEL_LABELS[exp.level]}
                          {exp.title ? `: ${exp.title}` : ""}
                        </div>
                        <RichText text={exp.content} />
                      </div>
                    ))}
                    {s.thinkingQuestion && (
                      <div className="print-card mt-2.5 p-3 rounded-lg bg-emerald-50 border-l-4 border-emerald-500 text-xs text-emerald-950">
                        <strong>Câu hỏi suy nghĩ:</strong> {s.thinkingQuestion}
                      </div>
                    )}
                    {s.personalNotes && (
                      <div className="print-card mt-2.5 p-3 rounded-lg bg-amber-50 border-l-4 border-amber-500 text-xs text-amber-950">
                        <strong>Ghi chú cá nhân:</strong> {s.personalNotes}
                      </div>
                    )}
                  </section>
                );
              })}
            </div>

            {includeBoardAppendix && appendixByPage.length > 0 && (
              <section className="mt-8 pt-6 border-t-2 border-slate-200">
                <h2 className="print-heading text-lg font-bold text-slate-900 mt-0 mb-4">
                  Phụ lục: Hình ảnh, sơ đồ và mô phỏng trên bảng
                </h2>
                <div className="space-y-5">
                  {appendixByPage.map(({ page, items }) => (
                    <div key={page.id} className="space-y-3">
                      <h3 className="print-heading text-sm font-semibold text-slate-700 m-0">
                        {page.title || `Trang ${page.indexOrder + 1}`}
                      </h3>
                      <div className="grid grid-cols-1 gap-3">
                        {items.map((el) => (
                          <BoardElementPreview key={el.id} el={el} />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            )}
          </>
        )}
      </article>
    </div>,
    document.body
  );
};
