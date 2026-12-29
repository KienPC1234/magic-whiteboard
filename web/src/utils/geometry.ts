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

export function boxesIntersect(a: BBox, b: BBox): boolean {
  return !(a.x + a.width < b.x || b.x + b.width < a.x || a.y + a.height < b.y || b.y + b.height < a.y);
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

export function computeFitViewport(elements: BoardElement[], canvasWidth: number, canvasHeight: number): Viewport {
  const visible = elements.filter((e) => !e.hidden);
  if (!visible.length) return { x: 0, y: 0, zoom: 1 };
  const boxes = visible.map(getElementBBox);
  const minX = Math.min(...boxes.map((b) => b.x));
  const minY = Math.min(...boxes.map((b) => b.y));
  const maxX = Math.max(...boxes.map((b) => b.x + b.width));
  const maxY = Math.max(...boxes.map((b) => b.y + b.height));
  return computeFocusViewport(
    {
      x: minX,
      y: minY,
      width: Math.max(maxX - minX, 200),
      height: Math.max(maxY - minY, 150),
    },
    canvasWidth,
    canvasHeight,
    1.8,
    100
  );
}
