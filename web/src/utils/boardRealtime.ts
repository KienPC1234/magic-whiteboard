import type { BoardWSMessage } from "../hooks/useBoardSocket";
import type { BoardElement } from "../types";

export type BoardMutation =
  | { kind: "upsert"; pageId: string; sessionId: string; element: BoardElement; eventId?: string }
  | { kind: "delete"; pageId: string; elementId: string }
  | { kind: "replace"; pageId: string; elements: BoardElement[] };

export function boardMutation(message: BoardWSMessage): BoardMutation | undefined {
  if (message.type === "element_added" || message.type === "element_updated") {
    const element = message.element as BoardElement | undefined;
    if (element?.id && element.sessionId && element.pageId) {
      return { kind: "upsert", pageId: element.pageId, sessionId: element.sessionId, element, eventId: message.eventId };
    }
  } else if (message.type === "element_deleted") {
    const id = message.id ?? message.elementId;
    if (typeof id === "string" && typeof message.pageId === "string") {
      return { kind: "delete", pageId: message.pageId, elementId: id };
    }
  } else if (message.type === "page_elements_replaced" && typeof message.pageId === "string" && Array.isArray(message.elements)) {
    return { kind: "replace", pageId: message.pageId, elements: message.elements };
  }
}

export function mergeBoardSnapshot(elements: BoardElement[], events: BoardMutation[], sessionId: string, pageId: string) {
  let board = new Map(elements.map((element) => [element.id, element]));
  const renderEvents = new Map<string, Extract<BoardMutation, { kind: "upsert" }>>();
  for (const event of events) {
    if (event.pageId !== pageId) continue;
    if (event.kind === "replace") {
      board = new Map(event.elements.map((element) => [element.id, element]));
      renderEvents.clear();
    } else if (event.kind === "delete") {
      board.delete(event.elementId);
      renderEvents.delete(event.elementId);
    } else if (event.sessionId === sessionId) {
      const element = event.element;
      if (element.revision < (board.get(element.id)?.revision ?? 0)) continue;
      board.set(element.id, element);
      renderEvents.set(element.id, event);
    }
  }
  return { elements: Array.from(board.values()).sort((a, b) => a.zIndex - b.zIndex), renderEvents };
}
