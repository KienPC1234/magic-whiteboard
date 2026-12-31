import { memo, useEffect, useLayoutEffect, useMemo, useRef } from "react";
import katex from "katex";

export const KatexBlock = memo<{
  source: string;
  onRenderStatus?: (status: "rendered" | "failed", error?: string) => void;
}>(({ source, onRenderStatus }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const formulaRef = useRef<HTMLDivElement>(null);
  const rendered = useMemo(() => {
    try {
      return {
        html: katex.renderToString(source, { displayMode: true, strict: false, throwOnError: false }),
        error: null as string | null,
      };
    } catch (err) {
      return {
        html: "",
        error: err instanceof Error ? err.message : String(err),
      };
    }
  }, [source]);

  useLayoutEffect(() => {
    const box = containerRef.current;
    const formula = formulaRef.current;
    if (!box || !formula) return;
    const fit = () => {
      const scale = Math.min(1, (box.clientWidth - 1) / Math.max(formula.offsetWidth, 1));
      formula.style.transform = `scale(${scale})`;
      box.style.height = `${Math.ceil(formula.offsetHeight * scale)}px`;
    };
    const resize = new ResizeObserver(fit);
    resize.observe(box);
    resize.observe(formula);
    fit();
    return () => resize.disconnect();
  }, [rendered]);

  useEffect(() => {
    if (!onRenderStatus) return;
    if (rendered.error) {
      onRenderStatus("failed", rendered.error);
      return;
    }
    const errNode = containerRef.current?.querySelector(".katex-error");
    if (errNode) {
      const msg =
        errNode.getAttribute("title")?.trim() ||
        errNode.textContent?.trim() ||
        "KaTeX render error";
      onRenderStatus("failed", msg);
      return;
    }
    onRenderStatus("rendered");
  }, [rendered, onRenderStatus]);

  return (
    <div
      ref={containerRef}
      className="studio-formula-fit"
    >
      <div ref={formulaRef} className="studio-formula-math" dangerouslySetInnerHTML={{ __html: rendered.html }} />
    </div>
  );
});
