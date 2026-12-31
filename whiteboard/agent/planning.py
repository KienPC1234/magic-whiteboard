"""Track verifiable deliverables and bounded recovery for one classroom turn."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from whiteboard.pedagogy.intent import (
    TeachingIntent,
    is_simulation_edit,
    normalize_vietnamese,
)

GRAPH_TOOLS = frozenset({"add_simulation", "add_plot", "add_python_figure", "add_mermaid_diagram"})
EDIT_TOOLS = frozenset({"set_simulation_params", "update_element"})


@dataclass(frozen=True)
class ToolObservation:
    executed: bool
    persisted: bool | None
    rendered: bool | None
    render_status: str | None
    element_ids: tuple[str, ...]

    @classmethod
    def from_result(cls, result: dict[str, Any]) -> ToolObservation:
        ids = result.get("elementIds") or ([result["elementId"]] if result.get("elementId") else [])
        return cls(
            bool(result.get("ok", "error" not in result)),
            result.get("persisted"), result.get("rendered"), result.get("renderStatus"), tuple(ids),
        )


@dataclass
class TaskStep:
    objective: str
    tools: frozenset[str]
    evidence: dict[str, ToolObservation] = field(default_factory=dict)
    completed: bool = False
    pages: set[int] = field(default_factory=set)
    page_range: tuple[int, int] | None = None
    targets: frozenset[str] = frozenset()

    def observe(self, tool: str, outcome: ToolObservation) -> None:
        if tool not in self.tools and tool not in EDIT_TOOLS:
            return
        for element_id in outcome.element_ids:
            if self.targets and element_id not in self.targets:
                continue
            if tool in self.tools or element_id in self.evidence:
                self.evidence[element_id] = outcome
        if (tool in self.tools and outcome.executed and outcome.rendered is None
                and (not self.targets or self.targets.intersection(outcome.element_ids))):
            self.completed = True

    @property
    def verified(self) -> bool:
        if self.page_range is not None:
            first, last = self.page_range
            return all(page in self.pages for page in range(first, last + 1))
        return self.completed or any(item.rendered is True for item in self.evidence.values())


@dataclass
class TaskPlan:
    steps: list[TaskStep]
    recovery_rounds: int = 0
    failures: dict[tuple[str, str], int] = field(default_factory=dict)
    visual_failures: dict[str, ToolObservation] = field(default_factory=dict)

    @classmethod
    def for_turn(cls, prompt: str, context: dict[str, Any], intent: TeachingIntent) -> TaskPlan:
        normalized = normalize_vietnamese(str(context.get("originalGoal") or prompt))
        if context.get("originalGoal"):
            from whiteboard.pedagogy.intent import infer_teaching_intent

            intent = infer_teaching_intent(normalized, {})
        steps: list[TaskStep] = []
        if is_simulation_edit(normalized, context):
            steps.append(TaskStep("cập nhật đồ thị hoặc mô phỏng đang có", EDIT_TOOLS,
                                  targets=frozenset(context.get("selectedIds") or ())))
        elif intent in {TeachingIntent.NEW_TOPIC, TeachingIntent.FULL_LESSON, TeachingIntent.VISUALIZE} and not re.match(
            r"^(?:luyen|tap|minh muon tu)\b", normalized
        ) and re.search(
            r"\b(?:tao|ve|co|kem|bang)\b.{0,20}\b(?:do thi|mo phong|bieu do)\b|^ve\s+(?:[yx]\s*=|f\s*\()",
            normalized,
        ):
            steps.append(TaskStep("hiển thị đồ thị hoặc mô phỏng", GRAPH_TOOLS))
        if intent in {TeachingIntent.NEW_TOPIC, TeachingIntent.FULL_LESSON} and re.search(
            r"\b(?:va|cho|kem|co)\s+(?:mot |vai )?bai tap\b", normalized
        ):
            steps.append(TaskStep("tạo bài tập", frozenset({"create_exercise"})))
        if scope := context.get("documentScope"):
            first, last = scope.get("pageStart"), scope.get("pageEnd")
            if type(first) is int and type(last) is int and 1 <= first <= last <= 99_999:
                steps.append(TaskStep("đọc đủ các trang PDF được yêu cầu", frozenset({"search_documents"}), page_range=(first, last)))
        saved = context.get("taskEvidence") or {}
        for step in steps:
            previous = saved.get(step.objective, {})
            step.completed = previous.get("completed") is True
            step.pages.update(previous.get("pages") or ())
            for identifier in previous.get("persistedElements") or ():
                step.evidence[identifier] = ToolObservation(True, True, False, "unverified", (identifier,))
        return cls(steps)

    def checkpoint_evidence(self) -> dict[str, Any]:
        return {
            step.objective: {
                "completed": step.verified,
                "pages": sorted(step.pages)[:120],
                "persistedElements": [element for element, item in step.evidence.items() if item.persisted][:24],
            }
            for step in self.steps
        }

    @property
    def remaining(self) -> list[str]:
        remaining = [step.objective for step in self.steps if not step.verified]
        tracked = {element_id for step in self.steps for element_id in step.evidence}
        if self.visual_failures.keys() - tracked:
            remaining.append("kiểm tra hiển thị các phần tử đã lưu")
        return remaining

    def observe(self, tool: str, arguments: str, result: dict[str, Any]) -> None:
        outcome = ToolObservation.from_result(result)
        for element_id in outcome.element_ids:
            if outcome.rendered:
                self.visual_failures.pop(element_id, None)
            elif outcome.persisted and outcome.render_status in {"failed", "timeout"}:
                self.visual_failures[element_id] = outcome
        for step in self.steps:
            step.observe(tool, outcome)
            if step.page_range and tool == "search_documents" and outcome.executed:
                step.pages.update(
                    page["pageNumber"] for page in result.get("pages", [])
                    if type(page.get("pageNumber")) is int and page.get("textAvailable")
                )
        if not outcome.persisted and (not outcome.executed or outcome.render_status in {"failed", "timeout"}):
            key = (tool, arguments)
            self.failures[key] = self.failures.get(key, 0) + 1

    def recovery_instruction(self) -> str | None:
        unresolved = [step for step in self.steps if not step.verified]
        if not self.remaining or self.recovery_rounds >= 1:
            return None
        if not self.visual_failures and all(
            step.evidence and all(item.render_status == "skipped" for item in step.evidence.values()) for step in unresolved
        ):
            return None
        self.recovery_rounds += 1
        existing = sorted(self.visual_failures.keys() | {
            element for step in unresolved for element, item in step.evidence.items() if item.persisted
        })
        return (
            "Remaining requested deliverables: " + "; ".join(self.remaining)
            + ". Use a targeted tool. Repair existing elements without recreating them."
            + (f" Persisted element IDs: {', '.join(existing)}." if existing else "")
        )
