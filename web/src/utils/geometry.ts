import type { BBox, BoardElement, Viewport } from "../types";

export function getSvgPathFromStroke(stroke: number[][]): string {
  if (!stroke.length) return "";
  const d = stroke.reduce<Array<string | number>>(
    (acc, [x0, y0], i, arr) => {
      const [x1, y1] = arr[(i + 1) % arr.length];
      acc.push(x0, y0, (x0 + x1) / 2, (y0 + y1) / 2);
      return acc;
    },
    ["M", ...stroke[0], "Q"]
  );
  d.push("Z");
  return d.join(" ");
}

export function getElementBBox(el: BoardElement): BBox {
  if (el.points && el.points.length >= 1 && (el.type === "stroke" || el.type === "highlight" || el.type === "arrow")) {
    const xs = el.points.map((p) => p[0]);
    const ys = el.points.map((p) => p[1]);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    const pad = Math.max(el.style.strokeWidth / 2, 4);
    return {
      x: minX - pad,
      y: minY - pad,
      width: Math.max(maxX - minX + pad * 2, 12),
      height: Math.max(maxY - minY + pad * 2, 12),
    };
  }
  return { x: el.x, y: el.y, width: Math.max(el.width, 20), height: Math.max(el.height, 20) };
}

export function resolveFlowConnections(elements: BoardElement[]): BoardElement[] {
  if (!elements.some((element) => element.type === "arrow" && (element.meta?.flowchart || element.meta?.attachedConnector))) return elements;
  const byId = new Map(elements.map((element) => [element.id, element]));
  const edge = (node: BoardElement, dx: number, dy: number) => {
    const factor = Math.min(node.width / (2 * Math.abs(dx)), node.height / (2 * Math.abs(dy)));
    return [node.x + node.width / 2 + dx * factor, node.y + node.height / 2 + dy * factor];
  };
  return elements.map((element) => {
    if (element.type !== "arrow" || !(element.meta?.flowchart || element.meta?.attachedConnector)) return element;
    const [startId, endId] = element.relatedElementIds || [];
    const start = byId.get(startId);
    const end = byId.get(endId);
    if (!start || !end || start.hidden || end.hidden) return { ...element, hidden: true };
    const dx = end.x + end.width / 2 - start.x - start.width / 2;
    const dy = end.y + end.height / 2 - start.y - start.height / 2;
    if (!dx && !dy) return { ...element, hidden: true };
    const separatedX = Math.abs(dx) > (start.width + end.width) / 2;
    const separatedY = Math.abs(dy) > (start.height + end.height) / 2;
    if (separatedX && (!separatedY || Math.abs(dx) >= Math.abs(dy))) {
      const a = edge(start, dx, 0);
      const b = edge(end, -dx, 0);
      const middle = (a[0] + b[0]) / 2;
      return { ...element, points: a[1] === b[1] ? [a, b] : [a, [middle, a[1]], [middle, b[1]], b] };
    }
    if (separatedY) {
      const a = edge(start, 0, dy);
      const b = edge(end, 0, -dy);
      const middle = (a[1] + b[1]) / 2;
      return { ...element, points: a[0] === b[0] ? [a, b] : [a, [a[0], middle], [b[0], middle], b] };
    }
    return { ...element, points: [edge(start, dx, dy), edge(end, -dx, -dy)] };
  });
}

export function boxesIntersect(a: BBox, b: BBox): boolean {
  return !(a.x + a.width < b.x || b.x + b.width < a.x || a.y + a.height < b.y || b.y + b.height < a.y);
}

export function placeBoardWidget(elements: BoardElement[], preferred: BBox): BBox {
  const boxes = elements.filter((element) => !element.hidden).map(getElementBBox);
  const gap = 28;
  const inset = { x: preferred.x - gap, y: preferred.y - gap, width: preferred.width + gap * 2, height: preferred.height + gap * 2 };
  if (!boxes.some((box) => boxesIntersect(inset, box))) return preferred;
  return {
    ...preferred,
    y: boxes.reduce((bottom, box) => Math.max(bottom, box.y + box.height + gap), preferred.y),
  };
}

export function pointInBBox(px: number, py: number, box: BBox, margin = 8): boolean {
  return (
    px >= box.x - margin &&
    px <= box.x + box.width + margin &&
    py >= box.y - margin &&
    py <= box.y + box.height + margin
  );
}

export function computeFocusViewport(
  bbox: BBox,
  canvasWidth: number,
  canvasHeight: number,
  maxZoom = 1.8,
  padding = 110
): Viewport {
  const bw = Math.max(bbox.width, 100);
  const bh = Math.max(bbox.height, 80);
  const zoom = Math.min(Math.max(Math.min((canvasWidth - padding) / bw, (canvasHeight - padding) / bh), 0.35), maxZoom);
  return {
    zoom,
    x: (canvasWidth - bw * zoom) / 2 - bbox.x * zoom,
    y: (canvasHeight - bh * zoom) / 2 - bbox.y * zoom,
  };
}

export function computeReadingViewport(
  bbox: BBox, canvasWidth: number, canvasHeight: number, maxZoom = 1.15
): Viewport {
  const fitted = computeFocusViewport(bbox, canvasWidth, canvasHeight, maxZoom, 64);
  const readableZoom = Math.min(0.85, maxZoom);
  if (fitted.zoom >= readableZoom) return fitted;
  const widthZoom = (canvasWidth - 48) / Math.max(bbox.width, 100);
  // Keep both columns in view on desktop when the page is tall. On narrow screens, retain readable text.
  const zoom = widthZoom >= 0.72 ? Math.min(widthZoom, readableZoom) : readableZoom;
  return {
    zoom,
    x: Math.max(24, (canvasWidth - bbox.width * zoom) / 2) - bbox.x * zoom,
    y: Math.max(24, (canvasHeight - bbox.height * zoom) / 2) - bbox.y * zoom,
  };
}

export function computeFitViewport(
  elements: BoardElement[], canvasWidth: number, canvasHeight: number, reading = false
): Viewport {
  const visible = elements.filter((e) => !e.hidden);
  if (!visible.length) return { x: 0, y: 0, zoom: 1 };
  const boxes = visible.map(getElementBBox);
  const minX = Math.min(...boxes.map((b) => b.x));
  const minY = Math.min(...boxes.map((b) => b.y));
  const maxX = Math.max(...boxes.map((b) => b.x + b.width));
  const maxY = Math.max(...boxes.map((b) => b.y + b.height));
  const bounds = { x: minX, y: minY, width: Math.max(maxX - minX, 200), height: Math.max(maxY - minY, 150) };
  return reading
    ? computeReadingViewport(bounds, canvasWidth, canvasHeight)
    : computeFocusViewport(bounds, canvasWidth, canvasHeight, 1.8, 100);
}
