import React, { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import katex from "katex";
import { getStroke } from "perfect-freehand";
import { Maximize2, MessageSquare, Minimize2, Minus, Plus, X } from "lucide-react";
import { hasNativeWidget, NativeWidgetRenderer } from "./widgets/WidgetRegistry";
import { BoardSimulationFrame } from "./widgets/BoardSimulationFrame";
import type { PlotSpec } from "./widgets/PlotWidget";
import { RichText } from "./RichText";
import type {
  BBox,
  BackgroundType,
  BoardElement,
  TeacherPointer,
  ToolType,
  Viewport,
} from "../types";
import {
  boxesIntersect,
  computeFitViewport,
  getElementBBox,
  getSvgPathFromStroke,
  pointInBBox,
  resolveFlowConnections,
} from "../utils/geometry";

const PlotWidget = lazy(() => import("./widgets/PlotWidget").then((module) => ({ default: module.PlotWidget })));
const MermaidWidget = lazy(() => import("./widgets/MermaidWidget").then((module) => ({ default: module.MermaidWidget })));

export interface ElementRenderStatusInfo {
  elementId: string;
  revision?: number;
  sessionId?: string;
  pageId?: string;
  status: "rendering" | "rendered" | "visible" | "failed";
  error?: string | null;
}

interface WhiteboardCanvasProps {
  elements: BoardElement[];
  viewport: Viewport;
  background: BackgroundType;
  dark: boolean;
  tool: ToolType;
  color: string;
  strokeWidth: number;
  dashed?: boolean;
  fillEnabled?: boolean;
  selectedIds: string[];
  selectionBox: BBox | null;
  teacherPointer: TeacherPointer | null;
  recentAgentIds?: string[];
  laserPoint: { x: number; y: number } | null;
  canvasRef: React.RefObject<HTMLDivElement>;
  onChangeViewport: (vp: Viewport) => void;
  onAddElement: (el: Partial<BoardElement>) => Promise<BoardElement | void> | void;
  onUpdateElement: (id: string, patch: Partial<BoardElement>) => void;
  onMoveElementPreview: (id: string, x: number, y: number) => void;
  onMoveElementCommit: (id: string, x: number, y: number) => void;
  onMovePointsPreview?: (id: string, points: number[][]) => void;
  onMovePointsCommit?: (id: string, points: number[][]) => void;
  onResizeElementPreview?: (id: string, width: number, height: number) => void;
  onResizeElementCommit?: (id: string, width: number, height: number) => void;
  onDeleteElement: (id: string) => void;
  onSelect: (ids: string[], box: BBox | null, openContextMenu: boolean, objectClick?: boolean) => void;
  onEditFormula: (el: BoardElement) => void;
  onLaserMove: (wx: number, wy: number) => void;
  onOpenFormulaAt: (wx: number, wy: number) => void;
  onDropFiles: (files: FileList) => void;
  simCommands?: Record<string, Record<string, any>>;
  simStates?: Record<string, Record<string, any>>;
  onSimStateChange?: (simId: string, state: Record<string, any>) => void;
  onElementRenderStatus?: (info: ElementRenderStatusInfo) => void;
}

interface DragItem {
  id: string;
  origX: number;
  origY: number;
  origPoints?: number[][];
}

interface DragState {
  startWX: number;
  startWY: number;
  items: DragItem[];
  selectedIds: string[];
  selectionBox: BBox | null;
}

interface ResizeState {
  id: string;
  startWX: number;
  startWY: number;
  origW: number;
  origH: number;
  lastW: number;
  lastH: number;
  minW: number;
  minH: number;
}

const MAX_EMITTED_ACK_KEYS = 1024;

const KatexBlock = React.memo<{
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

interface InlineDraft {
  type: "text" | "sticky";
  x: number;
  y: number;
  value: string;
}

export const WhiteboardCanvas: React.FC<WhiteboardCanvasProps> = ({
  elements: sourceElements,
  viewport,
  background,
  dark,
  tool,
  color,
  strokeWidth,
  dashed = false,
  fillEnabled = false,
  selectedIds,
  selectionBox,
  teacherPointer,
  recentAgentIds = [],
  laserPoint,
  canvasRef,
  onChangeViewport,
  onAddElement,
  onUpdateElement,
  onMoveElementPreview,
  onMoveElementCommit,
  onMovePointsPreview,
  onMovePointsCommit,
  onResizeElementPreview,
  onResizeElementCommit,
  onDeleteElement,
  onSelect,
  onEditFormula,
  onLaserMove,
  onOpenFormulaAt,
  onDropFiles,
  simCommands,
  simStates,
  onSimStateChange,
  onElementRenderStatus,
}) => {
  const [draftPoints, setDraftPoints] = useState<number[][] | null>(null);
  const [draftShape, setDraftShape] = useState<{ x1: number; y1: number; x2: number; y2: number } | null>(null);
  const [marquee, setMarquee] = useState<BBox | null>(null);
  const elements = useMemo(() => resolveFlowConnections(sourceElements), [sourceElements]);
  const [draggingEl, setDraggingEl] = useState<DragState | null>(null);
  const [resizingEl, setResizingEl] = useState<ResizeState | null>(null);
  const [expandedSimId, setExpandedSimId] = useState<string | null>(null);
  const [panning, setPanning] = useState<{ startX: number; startY: number; origX: number; origY: number } | null>(null);
  const rightPanActiveRef = useRef(false);
  const suppressContextMenuUntilRef = useRef(0);
  const [editingElId, setEditingElId] = useState<string | null>(null);
  const [editingValue, setEditingValue] = useState<string>("");
  const [inlineDraft, setInlineDraft] = useState<InlineDraft | null>(null);
  const savingDraft = useRef(false);
  const [draftSaving, setDraftSaving] = useState(false);
  const [spaceDown, setSpaceDown] = useState(false);

  const viewportRef = useRef(viewport);
  viewportRef.current = viewport;

  useEffect(() => {
    const onGlobalContextMenu = (event: MouseEvent) => {
      if (rightPanActiveRef.current || performance.now() < suppressContextMenuUntilRef.current) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    window.addEventListener("contextmenu", onGlobalContextMenu, true);
    return () => window.removeEventListener("contextmenu", onGlobalContextMenu, true);
  }, []);
  const worldRef = useRef<HTMLDivElement>(null);
  const dragRafRef = useRef<number | null>(null);
  const panRafRef = useRef<number | null>(null);
  const zoomRafRef = useRef<number | null>(null);
  const zoomCommitTimerRef = useRef<number | null>(null);
  const zoomTargetRef = useRef<Viewport | null>(null);
  const resizeRafRef = useRef<number | null>(null);
  const resizeTargetRef = useRef<{ id: string; w: number; h: number } | null>(null);
  const panTargetRef = useRef<{ x: number; y: number } | null>(null);
  const dragDeltaRef = useRef<{ dx: number; dy: number }>({ dx: 0, dy: 0 });
  const dragActiveRef = useRef(false);
  const dragItemsRef = useRef<DragState["items"]>([]);
  const onChangeViewportRef = useRef(onChangeViewport);
  onChangeViewportRef.current = onChangeViewport;
  const onElementRenderStatusRef = useRef(onElementRenderStatus);
  onElementRenderStatusRef.current = onElementRenderStatus;
  const emittedRenderStatusRef = useRef<Set<string>>(new Set());

  const reportRenderStatus = (
    el: BoardElement,
    status: "rendering" | "rendered" | "visible" | "failed",
    error?: string | null
  ) => {
    const cb = onElementRenderStatusRef.current;
    if (!cb || !el.id) return;
    const rev = el.revision ?? 0;
    const dedupKey = `${el.id}:${rev}:${status}`;
    const seen = emittedRenderStatusRef.current;
    if (seen.has(dedupKey)) return;
    if (seen.size >= MAX_EMITTED_ACK_KEYS) {
      const oldest = seen.values().next().value;
      if (oldest !== undefined) seen.delete(oldest);
    }
    seen.add(dedupKey);
    cb({
      elementId: el.id,
      revision: rev,
      sessionId: el.sessionId,
      pageId: el.pageId,
      status,
      error: error ?? null,
    });
  };

  useEffect(() => {
    const seen = emittedRenderStatusRef.current;
    return () => {
      seen.clear();
    };
  }, []);

  useEffect(() => {
    if (!onElementRenderStatusRef.current || elements.length === 0) return;
    const raf = window.requestAnimationFrame(() => {
      for (const el of elements) {
        if (el.hidden || !el.id) continue;
        if (
          el.type === "stroke" ||
          el.type === "highlight" ||
          el.type === "arrow" ||
          el.type === "shape" ||
          el.type === "question_marker" ||
          el.type === "step_group"
        ) {
          reportRenderStatus(el, "rendered");
        } else if (el.type === "graph" || el.type === "simulation") {
          reportRenderStatus(el, "rendering");
        }
      }
    });
    return () => window.cancelAnimationFrame(raf);
  }, [elements]);

  // Native non-passive wheel listener with GPU-direct rAF zoom (zero React re-renders during scroll)
  useEffect(() => {
    const node = canvasRef.current;
    if (!node) return;
    const handleWheel = (e: WheelEvent) => {
      e.preventDefault();
      const vp = zoomTargetRef.current || viewportRef.current;
      const rect = node.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      const newZoom = Math.min(Math.max(vp.zoom * factor, 0.2), 5.0);
      const ratio = newZoom / vp.zoom;
      const next: Viewport = {
        zoom: newZoom,
        x: mx - (mx - vp.x) * ratio,
        y: my - (my - vp.y) * ratio,
      };
      zoomTargetRef.current = next;
      viewportRef.current = next;
      if (!zoomRafRef.current) {
        zoomRafRef.current = window.requestAnimationFrame(() => {
          zoomRafRef.current = null;
          const t = zoomTargetRef.current;
          if (!t) return;
          if (worldRef.current) {
            worldRef.current.style.transform = `translate3d(${t.x}px, ${t.y}px, 0) scale(${t.zoom})`;
            worldRef.current.style.willChange = "transform";
          }
          const step = 28 * t.zoom;
          node.style.backgroundSize = `${step}px ${step}px`;
          node.style.backgroundPosition = `${t.x % step}px ${t.y % step}px`;
        });
      }
      if (zoomCommitTimerRef.current) window.clearTimeout(zoomCommitTimerRef.current);
      zoomCommitTimerRef.current = window.setTimeout(() => {
        zoomCommitTimerRef.current = null;
        if (worldRef.current) worldRef.current.style.willChange = "";
        const finalVp = zoomTargetRef.current;
        zoomTargetRef.current = null;
        if (finalVp) onChangeViewportRef.current(finalVp);
      }, 110);
    };
    node.addEventListener("wheel", handleWheel, { passive: false });
    return () => {
      node.removeEventListener("wheel", handleWheel);
      if (zoomRafRef.current) window.cancelAnimationFrame(zoomRafRef.current);
      if (zoomCommitTimerRef.current) window.clearTimeout(zoomCommitTimerRef.current);
    };
  }, [canvasRef]);

  // Temporary Spacebar pan
  useEffect(() => {
    const isEditable = (target: EventTarget | null) =>
      target instanceof HTMLInputElement ||
      target instanceof HTMLTextAreaElement ||
      target instanceof HTMLSelectElement ||
      (target instanceof HTMLElement && (target.isContentEditable || Boolean(target.closest("button, a"))));

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.code === "Space" && !isEditable(e.target)) {
        e.preventDefault();
        setSpaceDown(true);
      }
      if (e.key === "Escape" && !e.isComposing && !savingDraft.current) {
        setEditingElId(null);
        setInlineDraft(null);
        setDraftPoints(null);
        setDraftShape(null);
        setMarquee(null);
        setExpandedSimId(null);
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.code === "Space") setSpaceDown(false);
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, []);

  const screenToWorld = (sx: number, sy: number) => {
    const rect = canvasRef.current?.getBoundingClientRect();
    const ox = rect ? rect.left : 0;
    const oy = rect ? rect.top : 0;
    return {
      x: (sx - ox - viewport.x) / viewport.zoom,
      y: (sy - oy - viewport.y) / viewport.zoom,
    };
  };

  const capturePointer = (pointerId: number) => {
    try {
      canvasRef.current?.setPointerCapture(pointerId);
    } catch {
      // ignore if browser rejects capture
    }
  };

  const bgStyle = useMemo<React.CSSProperties>(() => {
    const step = 28 * viewport.zoom;
    const ox = viewport.x % step;
    const oy = viewport.y % step;
    const lineColor = "var(--studio-grid)";
    const baseBg = "var(--studio-paper)";

    if (background === "grid") {
      return {
        backgroundColor: baseBg,
        backgroundImage: `linear-gradient(to right, ${lineColor} 1px, transparent 1px), linear-gradient(to bottom, ${lineColor} 1px, transparent 1px)`,
        backgroundSize: `${step}px ${step}px`,
        backgroundPosition: `${ox}px ${oy}px`,
      };
    }
    if (background === "dotted") {
      return {
        backgroundColor: baseBg,
        backgroundImage: "radial-gradient(var(--studio-grid-major) 1.2px, transparent 1.2px)",
        backgroundSize: `${step}px ${step}px`,
        backgroundPosition: `${ox}px ${oy}px`,
      };
    }
    if (background === "ruled") {
      return {
        backgroundColor: baseBg,
        backgroundImage: `linear-gradient(to bottom, ${lineColor} 1px, transparent 1px)`,
        backgroundSize: `${step}px ${step}px`,
        backgroundPosition: `${ox}px ${oy}px`,
      };
    }
    return { backgroundColor: baseBg };
  }, [background, viewport]);

  const commitInlineDraft = async () => {
    if (!inlineDraft || savingDraft.current) return;
    const trimmed = inlineDraft.value.trim();
    if (!trimmed) {
      setInlineDraft(null);
      return;
    }
    const isText = inlineDraft.type === "text";
    const lines = trimmed.split("\n");
    const longestLine = lines.reduce((length, line) => Math.max(length, line.length), 0);
    savingDraft.current = true;
    setDraftSaving(true);
    try {
      const created = await onAddElement({
        type: inlineDraft.type,
        author: "student",
        x: inlineDraft.x,
        y: inlineDraft.y,
        width: isText ? Math.max(140, Math.min(560, longestLine * 10 + 28)) : 220,
        height: isText ? Math.max(44, lines.length * 24 + 12) : 120,
        content: trimmed,
        style: isText
          ? { strokeColor: color, fillColor: "transparent", strokeWidth: 1.5, opacity: 1, fontSize: 18 }
          : { strokeColor: "#b45309", fillColor: "#fef3c7", strokeWidth: 1.5, opacity: 1, fontSize: 15, rounded: true },
      });
      if (created) setInlineDraft(null);
    } finally {
      savingDraft.current = false;
      setDraftSaving(false);
    }
  };

  const commitInlineEdit = (el: BoardElement) => {
    const trimmed = editingValue.trim();
    if (trimmed && trimmed !== el.content) {
      onUpdateElement(el.id, { content: trimmed });
    }
    setEditingElId(null);
  };

  const findTopElementAt = (wx: number, wy: number): BoardElement | undefined =>
    [...elements].reverse().find((el) => {
      if (el.locked || el.hidden || el.type === "pdf_page") return false;
      return pointInBBox(wx, wy, getElementBBox(el), 10);
    });

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (inlineDraft) return;
      if (e.button === 1 || e.button === 2 || tool === "pan" || e.altKey || spaceDown) {
        if (e.button === 2) rightPanActiveRef.current = true;
        capturePointer(e.pointerId);
        setPanning({ startX: e.clientX, startY: e.clientY, origX: viewport.x, origY: viewport.y });
        return;
      }
    if (e.button !== 0) return;

    const wp = screenToWorld(e.clientX, e.clientY);

    if (tool === "formula") {
      onOpenFormulaAt(wp.x, wp.y);
      return;
    }

    if (tool === "text" || tool === "sticky") {
      e.preventDefault();
      setInlineDraft({ type: tool, x: wp.x, y: wp.y, value: "" });
      return;
    }

    if (tool === "eraser") {
      const hit = findTopElementAt(wp.x, wp.y);
      if (hit) onDeleteElement(hit.id);
      return;
    }

    if (tool === "pen" || tool === "marker" || tool === "highlighter" || tool === "question_pen") {
      capturePointer(e.pointerId);
      setDraftPoints([[wp.x, wp.y, e.pressure || 0.5]]);
      return;
    }

    if (tool === "rect" || tool === "circle" || tool === "line" || tool === "arrow") {
      capturePointer(e.pointerId);
      setDraftShape({ x1: wp.x, y1: wp.y, x2: wp.x, y2: wp.y });
      return;
    }

    if (tool === "lasso") {
      capturePointer(e.pointerId);
      setDraftPoints([[wp.x, wp.y, 0.5]]);
      return;
    }

    const buildDragItems = (primary: BoardElement): DragItem[] => {
      const targetIds = selectedIds.includes(primary.id) && selectedIds.length > 1 ? selectedIds : [primary.id];
      return elements
        .filter((e) => targetIds.includes(e.id) && !e.locked && e.type !== "pdf_page")
        .map((e) => ({
          id: e.id,
          origX: e.x,
          origY: e.y,
          origPoints: e.points ? e.points.map((pt) => [...pt]) : undefined,
        }));
    };

    if (tool === "select") {
      // Allow clicking directly on SVG shapes/arrows/strokes/highlights to select and drag them
      const hitSvg = [...elements].reverse().find((el) => {
        if (el.hidden || el.type === "pdf_page") return false;
        if (el.type !== "shape" && el.type !== "arrow" && el.type !== "stroke" && el.type !== "highlight") return false;
        return pointInBBox(wp.x, wp.y, getElementBBox(el), 8);
      });
      if (hitSvg) {
        const alreadyGroupSelected = selectedIds.includes(hitSvg.id) && selectedIds.length > 1;
        const nextIds = alreadyGroupSelected ? selectedIds : [hitSvg.id];
        const b = alreadyGroupSelected ? selectionBox : getElementBBox(hitSvg);
        capturePointer(e.pointerId);
        const svgItems = hitSvg.locked ? [] : buildDragItems(hitSvg);
        dragItemsRef.current = svgItems;
        dragDeltaRef.current = { dx: 0, dy: 0 };
        dragActiveRef.current = false;
        setDraggingEl({
          startWX: wp.x,
          startWY: wp.y,
          items: svgItems,
          selectedIds: nextIds,
          selectionBox: b,
        });
        return;
      }
      capturePointer(e.pointerId);
      setMarquee({ x: wp.x, y: wp.y, width: 0, height: 0 });
    }
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const wp = screenToWorld(e.clientX, e.clientY);

    if (tool === "laser") {
      onLaserMove(wp.x, wp.y);
      return;
    }

    if (panning) {
      const nx = panning.origX + (e.clientX - panning.startX);
      const ny = panning.origY + (e.clientY - panning.startY);
      panTargetRef.current = { x: nx, y: ny };
      if (!panRafRef.current) {
        panRafRef.current = window.requestAnimationFrame(() => {
          panRafRef.current = null;
          const t = panTargetRef.current;
          if (!t) return;
          const z = viewportRef.current.zoom;
          if (worldRef.current) {
            worldRef.current.style.transform = `translate3d(${t.x}px, ${t.y}px, 0) scale(${z})`;
            worldRef.current.style.willChange = "transform";
          }
          if (canvasRef.current) {
            const step = 28 * z;
            canvasRef.current.style.backgroundPosition = `${t.x % step}px ${t.y % step}px`;
          }
        });
      }
      return;
    }

    if (resizingEl) {
      const nw = Math.max(resizingEl.minW, Math.round(resizingEl.origW + (wp.x - resizingEl.startWX)));
      const nh = Math.max(resizingEl.minH, Math.round(resizingEl.origH + (wp.y - resizingEl.startWY)));
      resizeTargetRef.current = { id: resizingEl.id, w: nw, h: nh };
      if (!resizeRafRef.current) {
        resizeRafRef.current = window.requestAnimationFrame(() => {
          resizeRafRef.current = null;
          const t = resizeTargetRef.current;
          const root = worldRef.current;
          if (!t || !root) return;
          const node = root.querySelector<HTMLElement>(`[data-el-id="${t.id}"]`);
          if (node) {
            node.style.width = `${t.w}px`;
            if (node.dataset.elType === "sticky" || node.dataset.elType === "formula") {
              node.style.minHeight = `${t.h}px`;
            } else if (node.dataset.elType !== "text") {
              node.style.height = `${t.h}px`;
            }
          }
        });
      }
      return;
    }

    if (draggingEl) {
      const dx = wp.x - draggingEl.startWX;
      const dy = wp.y - draggingEl.startWY;
      if (!dragActiveRef.current) {
        if (Math.hypot(dx, dy) * viewportRef.current.zoom < 4) return;
        dragActiveRef.current = true;
        onSelect(draggingEl.selectedIds, draggingEl.selectionBox, false);
      }
      dragDeltaRef.current = { dx, dy };
      if (!dragRafRef.current) {
        dragRafRef.current = window.requestAnimationFrame(() => {
          dragRafRef.current = null;
          const { dx: rdx, dy: rdy } = dragDeltaRef.current;
          const root = worldRef.current;
          if (!root) return;
          for (const item of dragItemsRef.current) {
            const nodes = root.querySelectorAll<HTMLElement | SVGElement>(`[data-el-id="${item.id}"]`);
            nodes.forEach((node) => {
              node.style.transform = `translate3d(${rdx}px, ${rdy}px, 0)`;
              node.style.willChange = "transform";
            });
          }
        });
      }
      return;
    }

    if (draftPoints) {
      setDraftPoints((prev) => (prev ? [...prev, [wp.x, wp.y, e.pressure || 0.5]] : null));
      return;
    }

    if (draftShape) {
      setDraftShape((prev) => (prev ? { ...prev, x2: wp.x, y2: wp.y } : null));
      return;
    }

    if (marquee) {
      setMarquee({
        x: marquee.x,
        y: marquee.y,
        width: wp.x - marquee.x,
        height: wp.y - marquee.y,
      });
    }
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (panning) {
      if (rightPanActiveRef.current) {
        rightPanActiveRef.current = false;
        suppressContextMenuUntilRef.current = performance.now() + 250;
      }
      if (panRafRef.current) {
        window.cancelAnimationFrame(panRafRef.current);
        panRafRef.current = null;
      }
      if (worldRef.current) {
        worldRef.current.style.willChange = "";
      }
      const t = panTargetRef.current;
      panTargetRef.current = null;
      if (t) {
        onChangeViewport({ ...viewportRef.current, x: t.x, y: t.y });
      }
      setPanning(null);
      return;
    }
    if (resizingEl) {
      if (resizeRafRef.current) {
        window.cancelAnimationFrame(resizeRafRef.current);
        resizeRafRef.current = null;
      }
      const t = resizeTargetRef.current;
      resizeTargetRef.current = null;
      const finalW = t ? t.w : resizingEl.lastW;
      const finalH = t ? t.h : resizingEl.lastH;
      if (onResizeElementCommit) {
        onResizeElementCommit(resizingEl.id, finalW, finalH);
      } else {
        onUpdateElement(resizingEl.id, { width: finalW, height: finalH });
      }
      setResizingEl(null);
      return;
    }
    if (draggingEl) {
      if (dragRafRef.current) {
        window.cancelAnimationFrame(dragRafRef.current);
        dragRafRef.current = null;
      }
      const { dx, dy } = dragDeltaRef.current;
      const moved = Math.abs(dx) > 1 || Math.abs(dy) > 1;
      const root = worldRef.current;
      if (root) {
        for (const item of draggingEl.items) {
          const nodes = root.querySelectorAll<HTMLElement | SVGElement>(`[data-el-id="${item.id}"]`);
          nodes.forEach((node) => {
            node.style.transform = "";
            node.style.willChange = "";
          });
        }
      }
      if (moved && e.type !== "pointercancel") {
        for (const item of draggingEl.items) {
          if (item.origPoints && onMovePointsCommit) {
            onMovePointsCommit(
              item.id,
              item.origPoints.map((pt) => [pt[0] + dx, pt[1] + dy, ...pt.slice(2)])
            );
          } else {
            onMoveElementCommit(item.id, item.origX + dx, item.origY + dy);
          }
        }
      } else if (!dragActiveRef.current && e.type !== "pointercancel") {
        onSelect(draggingEl.selectedIds, draggingEl.selectionBox, false, true);
      }
      dragItemsRef.current = [];
      dragDeltaRef.current = { dx: 0, dy: 0 };
      dragActiveRef.current = false;
      setDraggingEl(null);
      return;
    }

    if (draftPoints && draftPoints.length >= 2) {
      if (tool === "lasso" || tool === "question_pen") {
        const xs = draftPoints.map((p) => p[0]);
        const ys = draftPoints.map((p) => p[1]);
        const box: BBox = {
          x: Math.min(...xs),
          y: Math.min(...ys),
          width: Math.max(Math.max(...xs) - Math.min(...xs), 16),
          height: Math.max(Math.max(...ys) - Math.min(...ys), 16),
        };
        const hits = elements
          .filter((el) => !el.hidden && el.type !== "pdf_page" && el.style.tool !== "question_pen" && boxesIntersect(getElementBBox(el), box))
          .map((el) => el.id);
        onSelect(hits, box, true);
      } else {
        const isHi = tool === "highlighter";
        const isMarker = tool === "marker";
        onAddElement({
          type: isHi ? "highlight" : "stroke",
          author: "student",
          points: draftPoints,
          style: {
            strokeColor: color,
            fillColor: "transparent",
            strokeWidth: isHi ? Math.max(16, strokeWidth * 4) : isMarker ? strokeWidth * 2 : strokeWidth,
            opacity: isHi ? 0.34 : 1.0,
            fontSize: 16,
            tool,
            dashed,
          },
        });
      }
      setDraftPoints(null);
      return;
    }
    setDraftPoints(null);

    if (draftShape) {
      const x = Math.min(draftShape.x1, draftShape.x2);
      const y = Math.min(draftShape.y1, draftShape.y2);
      const w = Math.abs(draftShape.x2 - draftShape.x1);
      const h = Math.abs(draftShape.y2 - draftShape.y1);
      if (w > 6 || h > 6) {
        if (tool === "arrow" || tool === "line") {
          onAddElement({
            type: tool === "arrow" ? "arrow" : "stroke",
            author: "student",
            x,
            y,
            width: Math.max(w, 8),
            height: Math.max(h, 8),
            points: [
              [draftShape.x1, draftShape.y1],
              [draftShape.x2, draftShape.y2],
            ],
            style: { strokeColor: color, fillColor: "transparent", strokeWidth, opacity: 1, fontSize: 16, dashed },
          });
        } else {
          onAddElement({
            type: "shape",
            shapeType: tool,
            author: "student",
            x,
            y,
            width: Math.max(w, 16),
            height: Math.max(h, 16),
            style: {
              strokeColor: color,
              fillColor: fillEnabled ? `${color}24` : "transparent",
              strokeWidth,
              opacity: 1,
              fontSize: 16,
              rounded: tool === "rect",
              dashed,
            },
          });
        }
      }
      setDraftShape(null);
      return;
    }

    if (marquee) {
      const box: BBox = {
        x: marquee.width >= 0 ? marquee.x : marquee.x + marquee.width,
        y: marquee.height >= 0 ? marquee.y : marquee.y + marquee.height,
        width: Math.abs(marquee.width),
        height: Math.abs(marquee.height),
      };
      setMarquee(null);
      if (box.width > 8 || box.height > 8) {
        const hits = elements
          .filter((el) => !el.hidden && el.type !== "pdf_page" && boxesIntersect(getElementBBox(el), box))
          .map((el) => el.id);
        onSelect(hits, box, hits.length > 0 || Math.max(box.width, box.height) > 24);
      } else {
        onSelect([], null, false);
      }
    }
  };

  const fitContent = () => {
    if (!canvasRef.current) {
      onChangeViewport({ x: 0, y: 0, zoom: 1 });
      return;
    }
    onChangeViewport(computeFitViewport(elements, canvasRef.current.clientWidth, canvasRef.current.clientHeight));
  };

  const startElementDrag = (e: React.PointerEvent, el: BoardElement) => {
    if ((tool === "text" || tool === "sticky") && e.button === 0 && !spaceDown && !e.altKey) return;
    if (e.button === 1 || e.button === 2 || spaceDown || tool === "pan" || e.altKey) {
      e.stopPropagation();
      if (e.button === 2) rightPanActiveRef.current = true;
      capturePointer(e.pointerId);
      setPanning({ startX: e.clientX, startY: e.clientY, origX: viewport.x, origY: viewport.y });
      return;
    }
    e.stopPropagation();
    if (e.button !== 0) return;
    if (tool === "eraser" && !el.locked) {
      onDeleteElement(el.id);
      return;
    }
    const alreadyGroupSelected = selectedIds.includes(el.id) && selectedIds.length > 1;
    const nextIds = alreadyGroupSelected ? selectedIds : [el.id];
    const box = alreadyGroupSelected ? selectionBox : getElementBBox(el);
    if (tool === "select" && editingElId !== el.id) {
      capturePointer(e.pointerId);
      const wp = screenToWorld(e.clientX, e.clientY);
      const items = el.locked ? [] : elements
        .filter((item) => nextIds.includes(item.id) && !item.locked && item.type !== "pdf_page")
        .map((item) => ({
          id: item.id,
          origX: item.x,
          origY: item.y,
          origPoints: item.points ? item.points.map((pt) => [...pt]) : undefined,
        }));
      dragItemsRef.current = items;
      dragDeltaRef.current = { dx: 0, dy: 0 };
      dragActiveRef.current = false;
      setDraggingEl({
        startWX: wp.x,
        startWY: wp.y,
        items,
        selectedIds: nextIds,
        selectionBox: box,
      });
    }
  };

  const startElementResize = (e: React.PointerEvent, el: BoardElement, minW = 80, minH = 50) => {
    e.stopPropagation();
    if (e.button !== 0) return;
    onSelect(selectedIds, selectionBox, false);
    capturePointer(e.pointerId);
    const wp = screenToWorld(e.clientX, e.clientY);
    setResizingEl({
      id: el.id,
      startWX: wp.x,
      startWY: wp.y,
      origW: el.width,
      origH: el.height,
      lastW: el.width,
      lastH: el.height,
      minW,
      minH,
    });
  };

  const renderSvgElement = (el: BoardElement) => {
    if (el.hidden) return null;
    const isSelected = selectedIds.includes(el.id);

    if ((el.type === "stroke" || el.type === "highlight") && el.points && el.points.length >= 2) {
      const outline = getStroke(el.points, {
        size: el.style.strokeWidth,
        thinning: el.type === "highlight" ? 0 : 0.45,
        smoothing: 0.55,
        streamline: 0.5,
      });
      const d = getSvgPathFromStroke(outline);
      return (
        <g key={el.id} data-el-id={el.id} opacity={el.style.opacity}>
          {el.style.dashed ? (
            <polyline
              points={el.points.map((p) => `${p[0]},${p[1]}`).join(" ")}
              fill="none"
              stroke={el.style.strokeColor}
              strokeWidth={el.style.strokeWidth}
              strokeDasharray="8 6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          ) : (
            <path d={d} fill={el.style.strokeColor} />
          )}
          {isSelected && (() => {
            const b = getElementBBox(el);
            return <rect x={b.x} y={b.y} width={b.width} height={b.height} fill="none" stroke="#2563eb" strokeDasharray="5 4" strokeWidth={1.5} />;
          })()}
        </g>
      );
    }

    if (el.type === "arrow" && el.points && el.points.length >= 2) {
      const markerId = `arrow-${el.id}`;
      const isRecentAi = recentAgentIds.includes(el.id);
      const color = isSelected ? "#2563eb" : el.meta?.flowchart ? "var(--studio-muted)" : el.style.strokeColor;
      const end = el.points[el.points.length - 1];
      const before = el.points[el.points.length - 2];
      return (
        <g key={el.id} data-el-id={el.id} data-el-type="arrow" className={isRecentAi ? "ai-svg-draw" : undefined}>
          <defs>
            <marker id={markerId} markerWidth="11" markerHeight="9" viewBox="0 0 11 9"
              markerUnits="userSpaceOnUse" refX="10.5" refY="4.5" orient="auto">
              <path d="M1 1 L10 4.5 L1 8 Z" fill={color} />
            </marker>
          </defs>
          <polyline
            points={el.points.map((p) => `${p[0]},${p[1]}`).join(" ")}
            fill="none"
            stroke={color}
            strokeWidth={isSelected ? el.style.strokeWidth + 1 : el.style.strokeWidth}
            strokeDasharray={el.style.dashed ? "6 4" : undefined}
            strokeLinecap="round"
            strokeLinejoin="round"
            markerEnd={`url(#${markerId})`}
          />
          {el.meta?.flowchart && el.content && (
            <text x={(before[0] + end[0]) / 2} y={(before[1] + end[1]) / 2 - 7}
              textAnchor="middle" fontSize={12} fontWeight={600} fill="var(--studio-ink)"
              stroke="var(--studio-paper)" strokeWidth={5} paintOrder="stroke" pointerEvents="none">
              {el.content}
            </text>
          )}
        </g>
      );
    }

    if (el.type === "shape") {
      const stroke = {
        fill: el.meta?.decision ? "var(--studio-surface)" : el.meta?.flowchart ? "var(--studio-accent-soft)" : el.style.fillColor || "transparent",
        stroke: isSelected ? "#2563eb" : el.style.strokeColor,
        strokeWidth: el.style.strokeWidth + Number(isSelected),
        strokeDasharray: el.style.dashed ? "6 4" : undefined,
      };
      return (
        <g key={el.id} data-el-id={el.id} opacity={el.style.opacity}>
          {el.shapeType === "circle" || el.shapeType === "ellipse" ? <ellipse
            cx={el.x + el.width / 2}
            cy={el.y + el.height / 2}
            rx={el.width / 2}
            ry={el.height / 2}
            {...stroke}
          /> : <rect x={el.x} y={el.y} width={el.width} height={el.height}
            rx={el.style.rounded ? 8 : 0} {...stroke} />}
          {el.content.trim() && (
            <foreignObject x={el.x} y={el.y} width={el.width} height={el.height}>
              <div className="studio-diagram-label" style={{
                fontSize: Math.min(18, Math.max(11, el.style.fontSize)),
                color: el.meta?.flowchart ? "var(--studio-ink)" : undefined,
              }}>
                {el.content}
              </div>
            </foreignObject>
          )}
        </g>
      );
    }

    return null;
  };

  const renderHtmlElement = (el: BoardElement) => {
    if (el.hidden) return null;
    if (el.type === "stroke" || el.type === "highlight" || el.type === "arrow" || el.type === "shape") return null;

    const isSelected = selectedIds.includes(el.id);
    const isEditing = editingElId === el.id;

    const baseStyle: React.CSSProperties = {
      position: "absolute",
      left: el.x,
      top: el.y,
      width: el.type === "formula" || el.type === "text" ? undefined : el.width,
      minWidth: el.type === "formula" || el.type === "text" ? 60 : undefined,
      height: el.type === "formula" || el.type === "text" || el.type === "sticky" ? undefined : el.height,
      minHeight: el.type === "sticky" ? el.height : undefined,
      display: el.type === "formula" ? "inline-block" : undefined,
      transform: el.rotation ? `rotate(${el.rotation}deg)` : undefined,
      zIndex: el.zIndex,
      outline: isSelected ? "2px dashed #2563eb" : undefined,
      outlineOffset: isSelected ? "4px" : undefined,
      pointerEvents: el.type === "pdf_page" || !["select", "pan", "eraser"].includes(tool) ? "none" : "auto",
    };

    if (el.type === "pdf_page" || el.type === "image") {
      return (
        <div
          key={el.id}
          data-el-id={el.id}
          data-el-type={el.type}
          style={baseStyle}
          onPointerDown={el.type === "image" ? (e) => startElementDrag(e, el) : undefined}
        >
          <img
            src={el.content}
            alt={el.meta?.description || el.meta?.title || el.meta?.filename || "Tài liệu"}
            className="w-full h-full object-contain rounded shadow-sm bg-white pointer-events-none select-none"
            draggable={false}
            onLoad={() => reportRenderStatus(el, "rendered")}
            onError={() =>
              reportRenderStatus(el, "failed", `Failed to load ${el.type}: ${el.meta?.filename || el.id}`)
            }
          />
          {el.type === "image" && !el.locked && isSelected && (
            <div
              onPointerDown={(e) => startElementResize(e, el, 60, 60)}
              title="Kéo để đổi kích thước ảnh"
              className="absolute right-0 bottom-0 w-3.5 h-3.5 bg-blue-600 rounded-sm cursor-nwse-resize z-20"
            />
          )}
        </div>
      );
    }

    if (el.type === "formula") {
      const src = el.mathSource || el.content;
      const isRecentAi = recentAgentIds.includes(el.id);
      return (
        <div
          key={el.id}
          data-el-id={el.id}
          data-el-type="formula"
          style={{
            ...baseStyle,
            width: Math.max(el.width, 120),
            minHeight: el.height,
            color: el.style.strokeColor,
            backgroundColor: el.style.fillColor === "transparent" ? undefined : el.style.fillColor,
            fontSize: el.style.fontSize,
            contain: "layout style",
          }}
          className={`katex-formula px-3 py-1.5 rounded-lg cursor-move hover:bg-blue-500/5 transition-colors select-none ${isRecentAi ? "ai-materialize" : ""}`}
          onPointerDown={(e) => startElementDrag(e, el)}
          onDoubleClick={(e) => { e.stopPropagation(); if (tool === "select" && !el.locked) onEditFormula(el); }}
          title={el.author === "agent" ? "Công thức của AI (nhấp đúp để sửa)" : "Nhấp đúp để sửa công thức"}
        >
          <KatexBlock
            source={src}
            onRenderStatus={(status, error) => reportRenderStatus(el, status, error)}
          />
          {!el.locked && isSelected && (
            <div title="Kéo để đổi kích thước công thức" className="studio-block-resize"
              onPointerDown={(event) => startElementResize(event, el, 120, 35)} />
          )}
        </div>
      );
    }

    if (el.type === "text") {
      return (
        <div
          key={el.id}
          data-el-id={el.id}
          data-el-type="text"
          style={{
            ...baseStyle,
            width: Math.max(el.width || 240, 120),
            minHeight: el.meta?.explicitTextHeight ? el.height : undefined,
            color: el.style.strokeColor,
            backgroundColor: el.style.fillColor === "transparent" ? undefined : el.style.fillColor,
            fontSize: el.style.fontSize,
            contain: "layout style",
          }}
          className={`px-2 py-1 leading-snug cursor-move rounded hover:bg-blue-500/5 transition-colors relative ${recentAgentIds.includes(el.id) ? "ai-materialize" : ""}`}
          onPointerDown={(e) => startElementDrag(e, el)}
          onDoubleClick={(e) => {
            e.stopPropagation();
            if (tool === "select" && !el.locked) {
              setEditingElId(el.id);
              setEditingValue(el.content);
            }
          }}
        >
          {isEditing ? (
            <textarea
              autoFocus
              rows={Math.max(2, editingValue.split("\n").length)}
              value={editingValue}
              onChange={(e) => setEditingValue(e.target.value)}
              onPointerDown={(e) => e.stopPropagation()}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing) return;
                if (e.key === "Escape") {
                  setEditingElId(null);
                } else if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  commitInlineEdit(el);
                }
              }}
              onBlur={() => commitInlineEdit(el)}
              className="w-full min-w-[200px] p-1.5 rounded border border-blue-500 bg-white text-slate-900 text-sm outline-none shadow"
            />
          ) : (
            <RichText
              text={el.content}
              compact
              onRenderStatus={(status, error) => reportRenderStatus(el, status, error)}
            />
          )}
          {!el.locked && isSelected && !isEditing && (
            <div
              onPointerDown={(e) => startElementResize(e, el, 120, 36)}
              title="Kéo để đổi độ rộng khung chữ"
              className="absolute right-0 bottom-0 w-3.5 h-3.5 cursor-ew-resize text-blue-600/80 hover:text-blue-700"
            >
              <svg width="10" height="10" viewBox="0 0 10 10">
                <path d="M9 1L1 9M9 5L5 9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
            </div>
          )}
        </div>
      );
    }

    if (el.type === "sticky") {
      return (
        <div
          key={el.id}
          data-el-id={el.id}
          data-el-type="sticky"
          style={{
            ...baseStyle,
            backgroundColor: el.style.fillColor || "#fef3c7",
            borderColor: el.style.strokeColor || "#d97706",
            color: "#0f172a",
            fontSize: el.style.fontSize,
          }}
          className={`p-3 rounded-md border overflow-auto cursor-move relative ${recentAgentIds.includes(el.id) ? "ai-materialize" : ""}`}
          onPointerDown={(e) => startElementDrag(e, el)}
          onDoubleClick={(e) => {
            e.stopPropagation();
            if (tool === "select" && !el.locked) {
              setEditingElId(el.id);
              setEditingValue(el.content);
            }
          }}
        >
          {isEditing ? (
            <textarea
              autoFocus
              value={editingValue}
              onChange={(e) => setEditingValue(e.target.value)}
              onPointerDown={(e) => e.stopPropagation()}
              onKeyDown={(e) => {
                if (e.key === "Escape") setEditingElId(null);
                if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                  e.preventDefault();
                  commitInlineEdit(el);
                }
              }}
              onBlur={() => commitInlineEdit(el)}
              className="w-full h-20 bg-transparent outline-none resize-none text-slate-900"
            />
          ) : (
            <RichText
              text={el.content}
              compact
              onRenderStatus={(status, error) => reportRenderStatus(el, status, error)}
            />
          )}
          {!el.locked && isSelected && (
            <div
              onPointerDown={(e) => startElementResize(e, el, 120, 72)}
              title="Kéo để đổi kích thước ghi chú"
              className="studio-block-resize"
            />
          )}
        </div>
      );
    }

    if (el.type === "simulation" || el.type === "graph") {
      const isExpanded = expandedSimId === el.id;
      const mermaidSource = typeof el.meta?.mermaid === "string" ? el.meta.mermaid : null;
      const plotSpec = el.type === "graph" ? (el.meta?.plot as PlotSpec | undefined) : undefined;
      const nativeKey = plotSpec || mermaidSource ? null : hasNativeWidget(el.meta?.simKey, el.content);
      const savedParams = el.meta?.simParams ?? el.meta?.state;
      const shieldActive = !nativeKey && !plotSpec && Boolean(draggingEl || resizingEl || panning || spaceDown);
      const containerStyle: React.CSSProperties = isExpanded
        ? { width: "min(96vw, 1180px)", height: "min(92dvh, 820px)" }
        : baseStyle;
      const card = (
        <div
          key={el.id}
          data-el-id={el.id}
          style={containerStyle}
          onClick={isExpanded ? (e) => e.stopPropagation() : undefined}
          className={`studio-node rounded-lg overflow-hidden flex flex-col relative ${dark ? "dark" : ""} ${recentAgentIds.includes(el.id) ? "ai-materialize" : ""}`}
        >
          <div
            className={`studio-node-header px-3 py-2 text-sm font-semibold flex items-center justify-between select-none ${
              isExpanded ? "cursor-default" : "cursor-move"
            }`}
            onPointerDown={isExpanded ? undefined : (e) => startElementDrag(e, el)}
          >
            <div className="flex items-center gap-2 min-w-0">
              <span className="truncate">{el.meta?.title || plotSpec?.title || "Mô phỏng tương tác"}</span>
            </div>
            <div className="flex items-center gap-1 shrink-0 ml-2" onPointerDown={(e) => e.stopPropagation()}>
              <button type="button" className={isExpanded ? "studio-button text-xs" : "studio-icon size-7"}
                aria-label="Hỏi về hình này" title="Hỏi về hình này"
                onClick={() => {
                  setExpandedSimId(null);
                  onSelect([el.id], getElementBBox(el), true);
                }}>
                <MessageSquare size={14} />
                {isExpanded && "Hỏi về hình này"}
              </button>
              <button
                onClick={() => setExpandedSimId(isExpanded ? null : el.id)}
                className="p-1 rounded hover:bg-slate-500/20"
                title={isExpanded ? "Thu nhỏ về bảng (Esc)" : "Phóng to toàn màn hình"}
              >
                {isExpanded ? <Minimize2 size={13} /> : <Maximize2 size={12} />}
              </button>
              {isExpanded ? (
                <button
                  onClick={() => setExpandedSimId(null)}
                  className="p-1 rounded hover:bg-slate-500/20"
                  title="Đóng chế độ phóng to (Esc)"
                >
                  <X size={13} />
                </button>
              ) : (
                isSelected && !el.locked && (
                  <button
                    type="button"
                    onClick={() => onDeleteElement(el.id)}
                    className="p-1 rounded hover:bg-red-500/20 text-red-500"
                    aria-label="Xóa khối này" title="Xóa khối này"
                  >
                    <X size={14} />
                  </button>
                )
              )}
            </div>
          </div>
          <div
            className="relative flex-1 w-full min-h-0"
            onPointerDown={(e) => {
              if (tool === "text" || tool === "sticky") return;
              if (e.button === 1 || e.button === 2 || e.altKey || spaceDown || tool === "pan") return;
              if (!isExpanded && tool === "select" && !selectedIds.includes(el.id)) {
                onSelect([el.id], getElementBBox(el), false);
              }
              e.stopPropagation();
            }}
          >
            {mermaidSource ? (
              <Suspense fallback={<p className="p-3 text-sm" role="status">Đang tải Mermaid…</p>}>
                <MermaidWidget source={mermaidSource} dark={dark} expanded={isExpanded} revision={el.revision}
                  onRendered={() => reportRenderStatus(el, "rendered")}
                  onFailed={(error) => reportRenderStatus(el, "failed", error)} />
              </Suspense>
            ) : plotSpec ? (
              <Suspense fallback={<p className="p-3 text-sm" role="status">Đang tải đồ thị…</p>}>
                <PlotWidget
                  spec={plotSpec}
                  dark={dark}
                  revision={el.revision}
                  onRendered={() => reportRenderStatus(el, "rendered")}
                />
              </Suspense>
            ) : nativeKey ? (
              <div className="studio-native-host h-full">
                <NativeWidgetRenderer
                  key={JSON.stringify(savedParams || {})}
                  simKey={nativeKey}
                  dark={dark}
                  initialState={simStates?.[el.id] || savedParams}
                  externalState={simCommands?.[el.id]}
                  revision={el.revision}
                  onRendered={() => reportRenderStatus(el, "rendered")}
                  onStateChange={(state) => onSimStateChange?.(el.id, { ...state, simKey: nativeKey })}
                />
              </div>
            ) : (
              <BoardSimulationFrame
                key={JSON.stringify([el.content, savedParams])}
                src={el.content}
                title={el.meta?.title || "Mô phỏng"}
                elementId={el.id}
                simKey={el.meta?.simKey}
                dark={dark}
                revision={el.revision ?? 0}
                params={savedParams}
                resumeState={simStates?.[el.id]}
                command={simCommands?.[el.id]}
                onRendered={() => reportRenderStatus(el, "rendered")}
                onFailed={(error) => reportRenderStatus(el, "failed", error)}
              />
            )}
            {shieldActive && <div className="absolute inset-0 z-10 bg-transparent" />}
          </div>
          {!isExpanded && !el.locked && (
            <div
              onPointerDown={(e) => startElementResize(e, el, 320, 220)}
              title="Kéo để đổi kích thước mô phỏng"
              className="absolute right-0 bottom-0 w-4 h-4 cursor-nwse-resize z-20 flex items-end justify-end p-0.5 text-slate-400 hover:text-blue-500"
            >
              <svg width="10" height="10" viewBox="0 0 10 10">
                <path d="M9 1L1 9M9 5L5 9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
            </div>
          )}
        </div>
      );
      if (isExpanded) {
        return createPortal(
          <div
            className={`studio-widget-overlay fixed inset-0 z-[100] bg-black/45 flex items-center justify-center p-3 ${dark ? "dark" : ""}`}
            onClick={() => setExpandedSimId(null)}
          >
            {card}
          </div>,
          document.body
        );
      }
      return card;
    }

    return null;
  };

  const cursor =
    panning || spaceDown
      ? "grabbing"
      : tool === "pan"
      ? "grab"
      : tool === "select"
      ? "default"
      : "crosshair";

  return (
    <div
      ref={canvasRef}
      data-board-canvas
      className="relative flex-1 overflow-hidden touch-none"
      style={{ ...bgStyle, cursor }}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      onContextMenu={(e) => e.preventDefault()}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (e.dataTransfer.files?.length) onDropFiles(e.dataTransfer.files);
      }}
    >
      {/* World transform layer */}
      <div
        ref={worldRef}
        className={`absolute inset-0 origin-top-left pointer-events-none ${panning ? "[&_*]:!pointer-events-none [&_*]:!cursor-grabbing" : ""}`}
        style={{ transform: `translate(${viewport.x}px, ${viewport.y}px) scale(${viewport.zoom})` }}
      >
        {elements.filter((e) => e.type === "pdf_page").map(renderHtmlElement)}

        <svg className="overflow-visible absolute top-0 left-0 pointer-events-none" width="1" height="1">
          {elements.map(renderSvgElement)}

          {draftPoints && draftPoints.length >= 2 && (
            tool === "lasso" || tool === "question_pen" ? (
              <polyline
                points={draftPoints.map((p) => `${p[0]},${p[1]}`).join(" ")}
                fill={tool === "question_pen" ? "rgba(234,88,12,0.08)" : "rgba(37,99,235,0.08)"}
                stroke={tool === "question_pen" ? "#ea580c" : "#2563eb"}
                strokeWidth={2}
                strokeDasharray="6 4"
              />
            ) : (
              <path
                d={getSvgPathFromStroke(
                  getStroke(draftPoints, {
                    size: tool === "highlighter" ? Math.max(16, strokeWidth * 4) : strokeWidth,
                    thinning: tool === "highlighter" ? 0 : 0.45,
                  })
                )}
                fill={color}
                opacity={tool === "highlighter" ? 0.34 : 1}
              />
            )
          )}

          {draftShape && (
            tool === "rect" ? (
              <rect
                x={Math.min(draftShape.x1, draftShape.x2)}
                y={Math.min(draftShape.y1, draftShape.y2)}
                width={Math.abs(draftShape.x2 - draftShape.x1)}
                height={Math.abs(draftShape.y2 - draftShape.y1)}
                fill="none"
                stroke={color}
                strokeWidth={strokeWidth}
                strokeDasharray="5 4"
              />
            ) : tool === "circle" ? (
              <ellipse
                cx={(draftShape.x1 + draftShape.x2) / 2}
                cy={(draftShape.y1 + draftShape.y2) / 2}
                rx={Math.abs(draftShape.x2 - draftShape.x1) / 2}
                ry={Math.abs(draftShape.y2 - draftShape.y1) / 2}
                fill="none"
                stroke={color}
                strokeWidth={strokeWidth}
                strokeDasharray="5 4"
              />
            ) : (
              <line
                x1={draftShape.x1}
                y1={draftShape.y1}
                x2={draftShape.x2}
                y2={draftShape.y2}
                stroke={color}
                strokeWidth={strokeWidth}
                strokeDasharray="5 4"
              />
            )
          )}

          {marquee && (
            <rect
              x={marquee.width >= 0 ? marquee.x : marquee.x + marquee.width}
              y={marquee.height >= 0 ? marquee.y : marquee.y + marquee.height}
              width={Math.abs(marquee.width)}
              height={Math.abs(marquee.height)}
              fill="rgba(37,99,235,0.08)"
              stroke="#2563eb"
              strokeWidth={1.5}
              strokeDasharray="5 4"
            />
          )}

          {selectionBox && (selectedIds.length !== 1 || tool === "question_pen" || tool === "lasso") && (
            <rect
              x={selectionBox.x}
              y={selectionBox.y}
              width={selectionBox.width}
              height={selectionBox.height}
              fill="rgba(37,99,235,0.04)"
              stroke="#2563eb"
              strokeWidth={1.8}
              strokeDasharray="6 4"
              rx={6}
            />
          )}

          {laserPoint && <circle cx={laserPoint.x} cy={laserPoint.y} r={8} fill="#ef4444" opacity={0.85} />}
        </svg>

        {elements.filter((e) => e.type !== "pdf_page").map(renderHtmlElement)}

        {teacherPointer && teacherPointer.visible && (
          <div
            className="absolute pointer-events-none flex items-start gap-1 ai-cursor-glide"
            style={{ left: teacherPointer.x, top: teacherPointer.y, zIndex: 9999 }}
          >
            <div className="relative flex items-center justify-center">
              <span
                className="absolute -inset-1.5 rounded-full ai-cursor-pulse"
                style={{ backgroundColor: teacherPointer.color || "#2563eb" }}
              />
              <svg width="20" height="20" viewBox="0 0 24 24" className="relative drop-shadow-md">
                <path
                  d="M4 3L20 10.5L13 13L10.5 20L4 3Z"
                  fill={teacherPointer.color || "#2563eb"}
                  stroke="#ffffff"
                  strokeWidth="1.8"
                  strokeLinejoin="round"
                />
              </svg>
            </div>
            <span
              className="mt-2 px-2 py-0.5 rounded-full text-[11px] font-semibold text-white shadow-md whitespace-nowrap"
              style={{ backgroundColor: teacherPointer.color || "#2563eb" }}
            >
              {teacherPointer.label || "AI"}
            </span>
          </div>
        )}
      </div>

      {inlineDraft && (
        <form className="studio-inline-draft" aria-label={inlineDraft.type === "sticky" ? "Thêm ghi chú" : "Thêm văn bản"}
          style={{
            left: `clamp(8px, ${viewport.x + inlineDraft.x * viewport.zoom}px, max(8px, calc(100% - 272px)))`,
            top: `clamp(8px, ${viewport.y + inlineDraft.y * viewport.zoom}px, max(8px, calc(100% - ${inlineDraft.type === "sticky" ? 176 : 134}px)))`,
          }}
          onPointerDown={(event) => event.stopPropagation()}
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) void commitInlineDraft();
          }}
          onSubmit={(event) => { event.preventDefault(); void commitInlineDraft(); }}>
          <textarea
            autoFocus
            aria-label="Nội dung trên bảng"
            rows={inlineDraft.type === "sticky" ? 4 : 2}
            value={inlineDraft.value}
            readOnly={draftSaving}
            placeholder={inlineDraft.type === "sticky" ? "Nhập ghi chú…" : "Nhập văn bản…"}
            className="studio-field"
            onChange={(event) => setInlineDraft({ ...inlineDraft, value: event.target.value })}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing) {
                event.stopPropagation();
                return;
              }
              if (event.key === "Escape" && !draftSaving) {
                event.stopPropagation();
                setInlineDraft(null);
              } else if (event.key === "Enter" && (inlineDraft.type === "text" ? !event.shiftKey : event.ctrlKey || event.metaKey)) {
                event.preventDefault();
                void commitInlineDraft();
              }
            }}
          />
          <div className="flex justify-end gap-2">
            <button type="button" className="studio-button studio-button-sm" disabled={draftSaving} onClick={() => setInlineDraft(null)}>Hủy</button>
            <button type="submit" className="studio-button studio-button-sm studio-primary" disabled={draftSaving || !inlineDraft.value.trim()}>Thêm</button>
          </div>
        </form>
      )}

      {/* Bottom-left Zoom & Fit controls */}
      <div
        data-board-controls
        className="studio-zoom absolute bottom-3 left-3 flex items-center gap-1 rounded-lg px-1.5 py-1 z-20"
        onPointerDown={(e) => e.stopPropagation()}
      >
        <button
          onClick={() => onChangeViewport({ ...viewport, zoom: Math.max(0.2, viewport.zoom / 1.15) })}
          className="p-1 rounded hover:bg-slate-500/15"
          title="Thu nhỏ"
        >
          <Minus size={13} />
        </button>
        <span className="text-[11px] font-mono w-11 text-center">{Math.round(viewport.zoom * 100)}%</span>
        <button
          onClick={() => onChangeViewport({ ...viewport, zoom: Math.min(5, viewport.zoom * 1.15) })}
          className="p-1 rounded hover:bg-slate-500/15"
          title="Phóng to"
        >
          <Plus size={13} />
        </button>
        <button
          onClick={fitContent}
          className="p-1 rounded hover:bg-slate-500/15"
          title="Vừa nội dung"
        >
          <Maximize2 size={13} />
        </button>
      </div>
    </div>
  );
};
