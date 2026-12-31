import type { BoardElement, LectureStep } from "../types";

function normalizeFormula(source: string) {
  return source.trim()
    .replace(/^\$\$?([\s\S]+?)\$\$?$/, "$1")
    .replace(/^\\\(([\s\S]+)\\\)$/, "$1")
    .replace(/\\(?:left|right)\b|\\[,;!]|\s+/g, "");
}

export function findLectureLinks(
  steps: LectureStep[],
  selection: BoardElement[],
  activeStepId: string | null,
): LectureStep[] {
  if (!selection.length) return [];
  const ids = new Set(selection.map((element) => element.id));
  const score = (step: LectureStep) => new Set([...step.elementIds, ...step.highlightIds].filter((id) => ids.has(id))).size;
  const linked = steps.filter((step) => score(step) > 0);
  if (linked.length > 0) {
    const bestScore = Math.max(...linked.map(score));
    const best = linked.filter((step) => score(step) === bestScore);
    const focus = (step: LectureStep) => step.highlightIds.filter((id) => ids.has(id)).length;
    return best.sort((a, b) => focus(b) - focus(a) || Number(b.stepId === activeStepId) - Number(a.stepId === activeStepId));
  }
  if (selection.length !== 1 || selection[0].type !== "formula") return [];
  const formula = normalizeFormula(selection[0].mathSource || selection[0].content);
  return formula ? steps.filter((step) => step.formulas.some((value) => normalizeFormula(value) === formula)) : [];
}
