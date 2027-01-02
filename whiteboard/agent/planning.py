"""Track verifiable deliverables and bounded recovery for one classroom turn."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from whiteboard.pedagogy.intent import (
    TeachingIntent,
    infer_teaching_intent,
    is_simulation_edit,
    normalize_vietnamese,
)

GRAPH_TOOLS = frozenset({"add_simulation", "add_plot", "add_python_figure"})
EDIT_TOOLS = frozenset({"set_simulation_params", "update_element"})
RENDER_CHECK = "kiểm tra hiển thị các phần tử đã lưu"
PDF_READING = "đọc đủ các trang PDF được yêu cầu"


@dataclass(frozen=True)
class ToolObservation:
    executed: bool
    persisted: bool | None
    rendered: bool | None
    render_status: str | None
    element_ids: tuple[str, ...]
    revision: int | None = None

    @classmethod
    def from_result(cls, result: dict[str, Any]) -> ToolObservation:
        ids = result.get("elementIds") or ([result["elementId"]] if result.get("elementId") else [])
        return cls(
            bool(result.get("ok", "error" not in result)),
            result.get("persisted"), result.get("rendered"), result.get("renderStatus"), tuple(ids),
            result.get("revision"),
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
        for element_id in outcome.element_ids if outcome.persisted and outcome.rendered is not None else ():
            if self.targets and element_id not in self.targets:
                continue
            if tool in self.tools or element_id in self.evidence:
                self.evidence[element_id] = outcome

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
    uncertain_mutation: bool = False

    @classmethod
    def for_turn(cls, prompt: str, context: dict[str, Any], intent: TeachingIntent) -> TaskPlan:
        normalized = normalize_vietnamese(str(context.get("originalGoal") or prompt))
        if context.get("originalGoal"):
            intent = infer_teaching_intent(normalized, {"lessonWorkspace": context.get("lessonWorkspace")})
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
        if intent == TeachingIntent.PRACTICE or (
            intent in {TeachingIntent.NEW_TOPIC, TeachingIntent.FULL_LESSON}
            and re.search(r"\b(?:va|cho|kem|co)\s+(?:mot |vai )?bai tap\b", normalized)
        ):
            steps.append(TaskStep("tạo bài tập", frozenset({"create_exercise"})))
        if scope := context.get("documentScope"):
            first, last = scope.get("pageStart"), scope.get("pageEnd")
            if type(first) is int and type(last) is int and 1 <= first <= last <= 99_999:
                steps.append(TaskStep(PDF_READING, frozenset({"search_documents"}), page_range=(first, last)))
        saved = context.get("taskEvidence") or {}
        for step in steps:
            previous = saved.get(step.objective, {})
            step.completed = previous.get("completed") is True and step.tools == {"create_exercise"}
            step.pages.update(previous.get("pages") or ())
            rendered = set(previous.get("renderedElements") or ())
            revisions = previous.get("revisions") or {}
            for identifier in previous.get("persistedElements") or ():
                revision = revisions.get(identifier)
                step.evidence[identifier] = ToolObservation(
                    True, True, revision is not None and identifier in rendered, "restored", (identifier,), revision,
                )
        plan = cls(steps)
        for identifier in saved.get(RENDER_CHECK, {}).get("persistedElements") or ():
            plan.visual_failures[identifier] = ToolObservation(True, True, False, "unverified", (identifier,))
        return plan

    def checkpoint_evidence(self) -> dict[str, Any]:
        evidence = {
            step.objective: {
                "completed": step.verified,
                "pages": sorted(step.pages),
                "persistedElements": [element for element, item in step.evidence.items() if item.persisted][:24],
                "renderedElements": [element for element, item in step.evidence.items() if item.rendered][:24],
                "revisions": {element: step.evidence[element].revision for element in list(step.evidence)[:24]},
            }
            for step in self.steps
        }
        if self.visual_failures:
            evidence[RENDER_CHECK] = {"persistedElements": list(self.visual_failures)[:24]}
        return evidence

    def forget_element(self, element_id: str) -> None:
        self.visual_failures.pop(element_id, None)
        for step in self.steps:
            step.evidence.pop(element_id, None)

    @property
    def visual_element_ids(self) -> set[str]:
        return self.visual_failures.keys() | {element_id for step in self.steps for element_id in step.evidence}

    def check_visual_revisions(self, live: dict[str, int]) -> None:
        for element_id in self.visual_element_ids - live.keys():
            self.forget_element(element_id)
        for step in self.steps:
            for element_id, observation in step.evidence.items():
                if observation.revision is not None and live[element_id] != observation.revision:
                    step.evidence[element_id] = ToolObservation(
                        True, True, False, "stale_revision", (element_id,), live[element_id],
                    )

    @property
    def remaining(self) -> list[str]:
        remaining = [step.objective for step in self.steps if not step.verified]
        tracked = {element_id for step in self.steps for element_id in step.evidence}
        if self.visual_failures.keys() - tracked:
            remaining.append(RENDER_CHECK)
        if self.uncertain_mutation:
            remaining.append("kiểm tra thay đổi có thể đã được lưu")
        return remaining

    def observe(self, tool: str, arguments: str, result: dict[str, Any]) -> None:
        if result.get("replayed"):
            return
        outcome = ToolObservation.from_result(result)
        if tool == "delete_element" and outcome.executed and outcome.persisted:
            for element_id in outcome.element_ids:
                self.forget_element(element_id)
        observations = [
            ToolObservation.from_result({**item, "persisted": outcome.persisted, "ok": outcome.executed})
            for item in result.get("renderResults") or ()
        ] or [outcome]
        for observation in observations:
            for element_id in observation.element_ids:
                if observation.rendered:
                    self.visual_failures.pop(element_id, None)
                elif observation.persisted and observation.render_status in {"failed", "timeout"}:
                    self.visual_failures[element_id] = observation
        for step in self.steps:
            for observation in observations:
                step.observe(tool, observation)
            if tool == "create_exercise" and tool in step.tools and outcome.executed and result.get("exerciseId"):
                step.completed = True
            if step.page_range and tool == "search_documents" and outcome.executed:
                step.pages.update(
                    page["pageNumber"] for page in result.get("pages", [])
                    if type(page.get("pageNumber")) is int and page.get("textAvailable")
                    and page.get("queryFound") is None and step.page_range[0] <= page["pageNumber"] <= step.page_range[1]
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
