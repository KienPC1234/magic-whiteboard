import type { ElementEdit } from "../api";
import type { BoardElement } from "../types";

interface DragNode {
  node: HTMLElement | SVGElement;
  transform: string;
  willChange: string;
}

export interface DragItem {
  element: BoardElement;
  nodes: DragNode[];
}

export function collectDragItems(elements: BoardElement[], ids: string[], world: HTMLDivElement | null): DragItem[] {
  const selected = new Set(ids);
  const items = elements.filter((element) => selected.has(element.id) && !element.locked && element.type !== "pdf_page")
    .map((element): DragItem => ({ element, nodes: [] }));
  const indexed = new Map(items.map((item) => [item.element.id, item]));
  world?.querySelectorAll<HTMLElement | SVGElement>("[data-el-id]").forEach((node) => {
    const item = indexed.get(node.dataset.elId ?? "");
    item?.nodes.push({ node, transform: node.style.transform, willChange: node.style.willChange });
  });
  return items;
}

export function previewDrag(items: DragItem[], dx: number, dy: number) {
  for (const item of items) {
    for (const { node, transform } of item.nodes) {
      node.style.transform = `translate3d(${dx}px, ${dy}px, 0) ${transform}`.trim();
      node.style.willChange = "transform";
    }
  }
}

export function clearDragPreview(items: DragItem[]) {
  for (const item of items) {
    for (const { node, transform, willChange } of item.nodes) {
      node.style.transform = transform;
      node.style.willChange = willChange;
    }
  }
}

export function dragEdits(items: DragItem[], dx: number, dy: number): ElementEdit[] {
  return items.map(({ element }) => ({
    id: element.id,
    expectedRevision: element.revision,
    patch: element.points?.length
      ? { points: element.points.map(([x, y, ...rest]) => [x + dx, y + dy, ...rest]) }
      : { x: element.x + dx, y: element.y + dy },
  }));
}
