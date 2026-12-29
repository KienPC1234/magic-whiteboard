import React, { useEffect, useMemo, useRef, useState } from "react";
import katex from "katex";
import { getStroke } from "perfect-freehand";
import { Maximize2, Minus, Plus } from "lucide-react";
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
} from "../utils/geometry";

interface WhiteboardCanvasProps {
  elements: BoardElement[];
  viewport: Viewport;
  background: BackgroundType;
  dark: boolean;
  tool: ToolType;
  color: string;
  strokeWidth: number;
  selectedIds: string[];
  selectionBox: BBox | null;
  teacherPointer: TeacherPointer | null;
  laserPoint: { x: number; y: number } | null;
  canvasRef: React.RefObject<HTMLDivElement>;
  onChangeViewport: (vp: Viewport) => void;
  onAddElement: (el: Partial<BoardElement>) => Promise<BoardElement | void> | void;
  onUpdateElement: (id: string, patch: Partial<BoardElement>) => void;
  onMoveElementPreview: (id: string, x: number, y: number) => void;
  onMoveElementCommit: (id: string, x: number, y: number) => void;
  onDeleteElement: (id: string) => void;
  onSelect: (ids: string[], box: BBox | null, openContextMenu: boolean, screenAnchor?: { x: number; y: number }) => void;
  onEditFormula: (el: BoardElement) => void;
  onLaserMove: (wx: number, wy: number) => void;
  onOpenFormulaAt: (wx: number, wy: number) => void;
  onDropFiles: (files: FileList) => void;
}

interface DragState {
  id: string;
  startWX: number;
  startWY: number;
  origX: number;
  origY: number;
  lastX: number;
  lastY: number;
  moved: boolean;
}

interface InlineDraft {
  type: "text" | "sticky";
  x: number;
  y: number;
  value: string;
}

export const WhiteboardCanvas: React.FC<WhiteboardCanvasProps> = ({
  elements,
  viewport,
  background,
  dark,
  tool,
  color,
  strokeWidth,
  selectedIds,
  selectionBox,
  teacherPointer,
  laserPoint,
  canvasRef,
  onChangeViewport,
  onAddElement,
  onUpdateElement,
  onMoveElementPreview,
  onMoveElementCommit,
  onDeleteElement,
  onSelect,
  onEditFormula,
  onLaserMove,
  onOpenFormulaAt,
  onDropFiles,
}) => {
  const [draftPoints, setDraftPoints] = useState<number[][] | null>(null);
  const [draftShape, setDraftShape] = useState<{ x1: number; y1: number; x2: number; y2: number } | null>(null);
  const [marquee, setMarquee] = useState<BBox | null>(null);
  const [draggingEl, setDraggingEl] = useState<DragState | null>(null);
  const [panning, setPanning] = useState<{ startX: number; startY: number; origX: number; origY: number } | null>(null);
  const [editingElId, setEditingElId] = useState<string | null>(null);
  const [editingValue, setEditingValue] = useState<string>("");
  const [inlineDraft, setInlineDraft] = useState<InlineDraft | null>(null);
  const [spaceDown, setSpaceDown] = useState(false);

  const viewportRef = useRef(viewport);
  viewportRef.current = viewport;
  const onChangeViewportRef = useRef(onChangeViewport);
  onChangeViewportRef.current = onChangeViewport;

  // Native non-passive wheel listener to prevent browser scroll/zoom reliably
  useEffect(() => {
    const node = canvasRef.current;
    if (!node) return;
    const handleWheel = (e: WheelEvent) => {
      e.preventDefault();
      const vp = viewportRef.current;
      const rect = node.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const factor = e.deltaY < 0 ? 1.1 : 1 / 1.1;
      const newZoom = Math.min(Math.max(vp.zoom * factor, 0.2), 5.0);
      const ratio = newZoom / vp.zoom;
      onChangeViewportRef.current({
        zoom: newZoom,
        x: mx - (mx - vp.x) * ratio,
        y: my - (my - vp.y) * ratio,
      });
    };
    node.addEventListener("wheel", handleWheel, { passive: false });
    return () => node.removeEventListener("wheel", handleWheel);
  }, [canvasRef]);

  // Temporary Spacebar pan
  useEffect(() => {
    const isEditable = (target: EventTarget | null) =>
      target instanceof HTMLInputElement ||
      target instanceof HTMLTextAreaElement ||
      target instanceof HTMLSelectElement ||
      (target instanceof HTMLElement && target.isContentEditable);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.code === "Space" && !isEditable(e.target)) {
        e.preventDefault();
        setSpaceDown(true);
      }
      if (e.key === "Escape") {
        setEditingElId(null);
        setInlineDraft(null);
        setDraftPoints(null);
        setDraftShape(null);
        setMarquee(null);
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

  const worldToScreen = (wx: number, wy: number) => {
    const rect = canvasRef.current?.getBoundingClientRect();
    const ox = rect ? rect.left : 0;
    const oy = rect ? rect.top : 0;
    return {
      x: ox + viewport.x + wx * viewport.zoom,
      y: oy + viewport.y + wy * viewport.zoom,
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
    const lineColor = dark ? "rgba(148,163,184,0.12)" : "rgba(100,116,139,0.16)";
    const baseBg = dark ? "#0f172a" : "#f8fafc";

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
        backgroundImage: `radial-gradient(${dark ? "rgba(148,163,184,0.28)" : "rgba(100,116,139,0.3)"} 1.2px, transparent 1.2px)`,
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
  }, [background, dark, viewport]);

  const commitInlineDraft = () => {
    if (!inlineDraft) return;
    const trimmed = inlineDraft.value.trim();
    if (trimmed) {
      if (inlineDraft.type === "text") {
        onAddElement({
          type: "text",
          author: "student",
          x: inlineDraft.x,
          y: inlineDraft.y,
          width: Math.max(140, Math.min(560, trimmed.length * 10 + 28)),
          height: 44,
          content: trimmed,
          style: { strokeColor: color, fillColor: "transparent", strokeWidth: 1.5, opacity: 1, fontSize: 18 },
        });
      } else {
        onAddElement({
          type: "sticky",
          author: "student",
          x: inlineDraft.x,
          y: inlineDraft.y,
          width: 220,
          height: 120,
          content: trimmed,
          style: { strokeColor: "#b45309", fillColor: "#fef3c7", strokeWidth: 1.5, opacity: 1, fontSize: 15, rounded: true },
        });
      }
    }
    setInlineDraft(null);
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
    if (e.button === 1 || tool === "pan" || e.altKey || spaceDown) {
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

    if (tool === "select") {
      // Allow clicking directly on SVG shapes/arrows to select them
      const hitSvg = [...elements].reverse().find((el) => {
        if (el.hidden || el.type === "pdf_page") return false;
        if (el.type !== "shape" && el.type !== "arrow" && el.type !== "stroke" && el.type !== "highlight") return false;
        return pointInBBox(wp.x, wp.y, getElementBBox(el), 8);
      });
      if (hitSvg) {
        const b = getElementBBox(hitSvg);
        const anchor = worldToScreen(b.x, b.y + b.height + 10);
        onSelect([hitSvg.id], b, true, anchor);
        if (!hitSvg.locked && hitSvg.type === "shape") {
          capturePointer(e.pointerId);
          setDraggingEl({
            id: hitSvg.id,
            startWX: wp.x,
            startWY: wp.y,
            origX: hitSvg.x,
            origY: hitSvg.y,
            lastX: hitSvg.x,
            lastY: hitSvg.y,
            moved: false,
          });
        }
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
      onChangeViewport({
        ...viewport,
        x: panning.origX + (e.clientX - panning.startX),
        y: panning.origY + (e.clientY - panning.startY),
      });
      return;
    }

    if (draggingEl) {
      const nx = draggingEl.origX + (wp.x - draggingEl.startWX);
      const ny = draggingEl.origY + (wp.y - draggingEl.startWY);
      const moved = Math.abs(nx - draggingEl.origX) > 1 || Math.abs(ny - draggingEl.origY) > 1;
      setDraggingEl((prev) => (prev ? { ...prev, lastX: nx, lastY: ny, moved } : null));
      onMoveElementPreview(draggingEl.id, nx, ny);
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

  const handlePointerUp = () => {
    if (panning) {
      setPanning(null);
      return;
    }
    if (draggingEl) {
      if (draggingEl.moved) {
        onMoveElementCommit(draggingEl.id, draggingEl.lastX, draggingEl.lastY);
      }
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
        if (tool === "question_pen") {
          onAddElement({
            type: "stroke",
            author: "student",
            x: box.x,
            y: box.y,
            width: box.width,
            height: box.height,
            points: draftPoints,
            style: { strokeColor: "#ea580c", fillColor: "transparent", strokeWidth: 3, opacity: 0.9, fontSize: 16, tool: "question_pen", dashed: true },
          });
        }
        const hits = elements
          .filter((el) => !el.hidden && el.type !== "pdf_page" && boxesIntersect(getElementBBox(el), box))
          .map((el) => el.id);
        const anchor = worldToScreen(box.x, box.y + box.height + 12);
        onSelect(hits, box, true, anchor);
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
            style: { strokeColor: color, fillColor: "transparent", strokeWidth, opacity: 1, fontSize: 16 },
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
            style: { strokeColor: color, fillColor: "transparent", strokeWidth, opacity: 1, fontSize: 16, rounded: tool === "rect" },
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
        const anchor = worldToScreen(box.x, box.y + box.height + 12);
        onSelect(hits, box, hits.length > 0 || box.width > 24, anchor);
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
    e.stopPropagation();
    if (spaceDown || tool === "pan") {
      capturePointer(e.pointerId);
      setPanning({ startX: e.clientX, startY: e.clientY, origX: viewport.x, origY: viewport.y });
      return;
    }
    if (tool === "eraser" && !el.locked) {
      onDeleteElement(el.id);
      return;
    }
    const b = getElementBBox(el);
    const anchor = worldToScreen(b.x, b.y + b.height + 10);
    onSelect([el.id], b, true, anchor);
    if (tool === "select" && !el.locked && editingElId !== el.id) {
      capturePointer(e.pointerId);
      const wp = screenToWorld(e.clientX, e.clientY);
      setDraggingEl({
        id: el.id,
        startWX: wp.x,
        startWY: wp.y,
        origX: el.x,
        origY: el.y,
        lastX: el.x,
        lastY: el.y,
        moved: false,
      });
    }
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
        <g key={el.id} opacity={el.style.opacity}>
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
      return (
        <g key={el.id}>
          <defs>
            <marker id={markerId} markerWidth="10" markerHeight="10" refX="8" refY="3.5" orient="auto">
              <polygon points="0 0, 10 3.5, 0 7" fill={el.style.strokeColor} />
            </marker>
          </defs>
          <polyline
            points={el.points.map((p) => `${p[0]},${p[1]}`).join(" ")}
            fill="none"
            stroke={isSelected ? "#2563eb" : el.style.strokeColor}
            strokeWidth={isSelected ? el.style.strokeWidth + 1 : el.style.strokeWidth}
            strokeDasharray={el.style.dashed ? "6 4" : undefined}
            markerEnd={`url(#${markerId})`}
          />
        </g>
      );
    }

    if (el.type === "shape") {
      if (el.shapeType === "circle" || el.shapeType === "ellipse") {
        return (
          <ellipse
            key={el.id}
            cx={el.x + el.width / 2}
            cy={el.y + el.height / 2}
            rx={el.width / 2}
            ry={el.height / 2}
            fill={el.style.fillColor || "transparent"}
            stroke={isSelected ? "#2563eb" : el.style.strokeColor}
            strokeWidth={isSelected ? el.style.strokeWidth + 1 : el.style.strokeWidth}
            opacity={el.style.opacity}
          />
        );
      }
      return (
        <rect
          key={el.id}
          x={el.x}
          y={el.y}
          width={el.width}
          height={el.height}
          rx={el.style.rounded ? 8 : 0}
          fill={el.style.fillColor || "transparent"}
          stroke={isSelected ? "#2563eb" : el.style.strokeColor}
          strokeWidth={isSelected ? el.style.strokeWidth + 1 : el.style.strokeWidth}
          strokeDasharray={el.style.dashed ? "6 4" : undefined}
          opacity={el.style.opacity}
        />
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
      height: el.type === "formula" || el.type === "text" ? undefined : el.height,
      transform: el.rotation ? `rotate(${el.rotation}deg)` : undefined,
      zIndex: el.zIndex,
      outline: isSelected ? "2px dashed #2563eb" : undefined,
      outlineOffset: isSelected ? "4px" : undefined,
      pointerEvents: el.type === "pdf_page" ? "none" : "auto",
    };

    if (el.type === "pdf_page" || el.type === "image") {
      return (
        <div
          key={el.id}
          style={baseStyle}
          onPointerDown={el.type === "image" ? (e) => startElementDrag(e, el) : undefined}
        >
          <img
            src={el.content}
            alt={el.meta?.filename || "Tài liệu"}
            className="w-full h-full object-contain rounded shadow-sm bg-white pointer-events-none select-none"
            draggable={false}
          />
        </div>
      );
    }

    if (el.type === "formula") {
      const src = el.mathSource || el.content;
      const html = katex.renderToString(src, { displayMode: true, throwOnError: false });
      return (
        <div
          key={el.id}
          style={{ ...baseStyle, color: el.style.strokeColor, fontSize: el.style.fontSize }}
          className="katex-formula px-3 py-1.5 rounded-lg cursor-pointer hover:bg-blue-500/5 transition select-none"
          onPointerDown={(e) => startElementDrag(e, el)}
          onDoubleClick={(e) => { e.stopPropagation(); onEditFormula(el); }}
          title={el.author === "agent" ? "Công thức của AI (nhấp đúp để sửa)" : "Nhấp đúp để sửa công thức"}
        >
          <div dangerouslySetInnerHTML={{ __html: html }} />
        </div>
      );
    }

    if (el.type === "text") {
      return (
        <div
          key={el.id}
          style={{ ...baseStyle, color: el.style.strokeColor, fontSize: el.style.fontSize, maxWidth: 560 }}
          className="px-2 py-1 whitespace-pre-wrap leading-snug cursor-pointer rounded hover:bg-blue-500/5"
          onPointerDown={(e) => startElementDrag(e, el)}
          onDoubleClick={(e) => {
            e.stopPropagation();
            if (!el.locked) {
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
                if (e.key === "Escape") {
                  setEditingElId(null);
                } else if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  commitInlineEdit(el);
                }
              }}
              onBlur={() => commitInlineEdit(el)}
              className="w-72 p-1.5 rounded border border-blue-500 bg-white text-slate-900 text-sm outline-none shadow"
            />
          ) : (
            el.content
          )}
        </div>
      );
    }

    if (el.type === "sticky") {
      return (
        <div
          key={el.id}
          style={{
            ...baseStyle,
            backgroundColor: el.style.fillColor || "#fef3c7",
            borderColor: el.style.strokeColor || "#d97706",
            color: "#0f172a",
            fontSize: el.style.fontSize,
          }}
          className="p-3 rounded-lg border shadow-md whitespace-pre-wrap overflow-auto cursor-move"
          onPointerDown={(e) => startElementDrag(e, el)}
          onDoubleClick={(e) => {
            e.stopPropagation();
            if (!el.locked) {
              setEditingElId(el.id);
              setEditingValue(el.content);
            }
          }}
        >
          {el.author === "agent" && (
            <div className="text-[10px] font-bold uppercase tracking-wide text-blue-700 mb-1">Ghi chú AI</div>
          )}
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
            el.content
          )}
        </div>
      );
    }

    if (el.type === "simulation" || el.type === "graph") {
      const shieldActive = Boolean(draggingEl || panning || spaceDown);
      return (
        <div
          key={el.id}
          style={baseStyle}
          className={`rounded-xl border shadow-lg overflow-hidden flex flex-col relative ${
            dark ? "bg-slate-900 border-slate-700" : "bg-white border-slate-300"
          }`}
        >
          <div
            className={`px-3 py-1.5 text-xs font-semibold flex items-center justify-between border-b cursor-move select-none ${
              dark ? "bg-slate-800 border-slate-700 text-slate-100" : "bg-slate-100 border-slate-200 text-slate-800"
            }`}
            onPointerDown={(e) => startElementDrag(e, el)}
          >
            <span className="truncate">{el.meta?.title || "Mô phỏng tương tác"}</span>
            <span className="text-[10px] opacity-60 shrink-0 ml-2">Kéo thanh này để di chuyển</span>
          </div>
          <div className="relative flex-1 w-full">
            <iframe
              src={el.content}
              title={el.meta?.title || "simulation"}
              className="w-full h-full border-0 bg-white"
              sandbox="allow-scripts allow-same-origin"
            />
            {shieldActive && <div className="absolute inset-0 z-10 bg-transparent" />}
          </div>
        </div>
      );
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
      className="relative flex-1 overflow-hidden touch-none"
      style={{ ...bgStyle, cursor }}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (e.dataTransfer.files?.length) onDropFiles(e.dataTransfer.files);
      }}
    >
      {/* World transform layer */}
      <div
        className="absolute inset-0 origin-top-left pointer-events-none"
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

          {selectionBox && (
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

        {/* Inline text / sticky creator (replaces window.prompt) */}
        {inlineDraft && (
          <div
            className="absolute pointer-events-auto z-50"
            style={{ left: inlineDraft.x, top: inlineDraft.y }}
            onPointerDown={(e) => e.stopPropagation()}
          >
            <textarea
              autoFocus
              rows={inlineDraft.type === "sticky" ? 4 : 2}
              value={inlineDraft.value}
              onChange={(e) => setInlineDraft((prev) => (prev ? { ...prev, value: e.target.value } : null))}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  setInlineDraft(null);
                } else if (e.key === "Enter" && (inlineDraft.type === "text" ? !e.shiftKey : e.ctrlKey || e.metaKey)) {
                  e.preventDefault();
                  commitInlineDraft();
                }
              }}
              onBlur={commitInlineDraft}
              placeholder={
                inlineDraft.type === "sticky"
                  ? "Ghi chú (Ctrl+Enter lưu, Esc hủy)..."
                  : "Nhập nội dung (Enter lưu, Esc hủy)..."
              }
              className={`rounded-lg border px-2.5 py-2 text-sm shadow-lg outline-none ${
                inlineDraft.type === "sticky"
                  ? "w-56 bg-amber-100 border-amber-500 text-slate-900"
                  : "w-64 bg-white border-blue-500 text-slate-900"
              }`}
            />
          </div>
        )}

        {teacherPointer && teacherPointer.visible && (
          <div
            className="absolute pointer-events-none flex items-center gap-1 transition-all duration-300"
            style={{ left: teacherPointer.x, top: teacherPointer.y, zIndex: 9999 }}
          >
            <div
              className="w-3.5 h-3.5 rounded-full border-2 border-white shadow"
              style={{ backgroundColor: teacherPointer.color || "#2563eb" }}
            />
            <span
              className="px-1.5 py-0.5 rounded text-[10px] font-bold text-white shadow"
              style={{ backgroundColor: teacherPointer.color || "#2563eb" }}
            >
              {teacherPointer.label || "AI"}
            </span>
          </div>
        )}
      </div>

      {/* Bottom-left Zoom & Fit controls */}
      <div
        className={`absolute bottom-3 left-3 flex items-center gap-1 rounded-lg border px-1.5 py-1 shadow-sm z-20 ${
          dark ? "bg-slate-900/90 border-slate-700 text-slate-200" : "bg-white/95 border-slate-200 text-slate-700"
        }`}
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
