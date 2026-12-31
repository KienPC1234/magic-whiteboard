import { useEffect } from "react";
import type { AuthorType, BBox, ToolType } from "../types";

interface BoardShortcuts {
  sessionId: string | undefined;
  activePageId: string;
  selectedIds: string[];
  handleDeleteElement: (id: string) => Promise<void>;
  handleSelect: (ids: string[], box: BBox | null, open: boolean) => void;
  runRedo: (author: AuthorType) => Promise<unknown>;
  runUndo: (author: AuthorType) => Promise<unknown>;
  setTool: (tool: ToolType) => void;
}

export function useBoardShortcuts({
  sessionId, activePageId, selectedIds, handleDeleteElement, handleSelect, runRedo, runUndo, setTool,
}: BoardShortcuts) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing) return;
      const target = e.target;
      if (
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target instanceof HTMLSelectElement ||
        (target instanceof HTMLElement && (target.isContentEditable || target.closest("aside, dialog, [role=dialog], [role=combobox], .studio-select-menu, .studio-context-card")))
      ) {
        return;
      }
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === "z" && sessionId) {
        e.preventDefault();
        void (e.shiftKey ? runRedo("student") : runUndo("student"));
        return;
      }
      if ((e.ctrlKey || e.metaKey) && k === "y" && sessionId) {
        e.preventDefault();
        void runRedo("student");
        return;
      }
      if (e.key === "Escape") {
        handleSelect([], null, false);
        return;
      }
      if ((e.key === "Delete" || e.key === "Backspace") && selectedIds.length > 0) {
        e.preventDefault();
        const toDelete = [...selectedIds];
        Promise.all(toDelete.map((id) => handleDeleteElement(id))).then(() => handleSelect([], null, false));
        return;
      }
      const map: Record<string, ToolType> = {
        v: "select",
        l: "lasso",
        h: "pan",
        p: "pen",
        m: "marker",
        g: "highlighter",
        q: "question_pen",
        e: "eraser",
        k: "laser",
        r: "rect",
        o: "circle",
        n: "line",
        a: "arrow",
        t: "text",
        f: "formula",
        s: "sticky",
      };
      if (map[k] && !e.ctrlKey && !e.metaKey && !e.altKey) setTool(map[k]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sessionId, activePageId, selectedIds, handleDeleteElement, handleSelect, runRedo, runUndo, setTool]);
}
