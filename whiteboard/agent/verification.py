"""Evidence-based multi-level completion verification for agent turns."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from whiteboard.agent.planning import TaskPlan
from whiteboard.layout import element_bbox
from whiteboard.models import BoardElement


@dataclass(frozen=True)
class SpatialIssue:
    kind: str  # severe_overlap | invalid_dimensions
    element_ids: tuple[str, ...]
    detail: str


_SPATIAL_SKIP_TYPES = frozenset({"pdf_page", "stroke", "highlight", "arrow", "line"})


def check_spatial_health(elements: list[BoardElement], *, overlap_threshold: float = 0.35) -> list[SpatialIssue]:
    """Deterministic geometry self-check detecting invalid sizes and severe block overlaps."""
    visible = [el for el in elements if not el.hidden and el.type not in _SPATIAL_SKIP_TYPES]
    issues: list[SpatialIssue] = []
    boxes = []
    for el in visible:
        box = element_bbox(el)
        if box.width <= 0 or box.height <= 0:
            issues.append(SpatialIssue("invalid_dimensions", (el.id,), f"Invalid dimensions for {el.id}"))
            continue
        boxes.append((el, box))

    for idx, (a, ba) in enumerate(boxes):
        area_a = ba.width * ba.height
        for b, bb in boxes[idx + 1 :]:
            ix = max(0.0, min(ba.x + ba.width, bb.x + bb.width) - max(ba.x, bb.x))
            iy = max(0.0, min(ba.y + ba.height, bb.y + bb.height) - max(ba.y, bb.y))
            inter = ix * iy
            if inter <= 0:
                continue
            min_area = min(area_a, bb.width * bb.height)
            ratio = inter / min_area if min_area > 0 else 0.0
            if ratio >= overlap_threshold:
                issues.append(
                    SpatialIssue(
                        "severe_overlap",
                        (a.id, b.id),
                        f"{a.id} ({a.type}) overlaps {b.id} ({b.type}) by {round(ratio * 100)}%",
                    )
                )
    return issues


@dataclass(frozen=True)
class VerificationCheck:
    level: str  # structural | content | rendering | math
    requirement_id: str
    passed: bool
    detail: str


@dataclass
class VerificationReport:
    status: str  # COMPLETED | PARTIAL | WAITING_FOR_STUDENT | CANCELLED | FAILED | UNVERIFIED
    checks: list[VerificationCheck] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    progress_summary: list[dict[str, Any]] = field(default_factory=list)
    spatial_issues: list[SpatialIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "issues": self.issues,
            "progressSummary": self.progress_summary,
            "spatialIssues": [
                {"kind": s.kind, "elementIds": list(s.element_ids), "detail": s.detail}
                for s in self.spatial_issues
            ],
            "checks": [
                {
                    "level": c.level,
                    "requirementId": c.requirement_id,
                    "passed": c.passed,
                    "detail": c.detail,
                }
                for c in self.checks
            ],
        }


def verify_plan_completion(
    plan: TaskPlan,
    *,
    assistant_text: str = "",
    paused_for_student: bool = False,
    cancelled: bool = False,
    page_elements: list[BoardElement] | None = None,
) -> VerificationReport:
    """Evaluate structural, content, and rendering evidence for a TaskPlan."""
    if assistant_text:
        plan.observe_assistant_text(assistant_text)

    if cancelled:
        return VerificationReport(
            status="CANCELLED",
            progress_summary=plan.progress_summary(),
        )
    if paused_for_student:
        return VerificationReport(
            status="WAITING_FOR_STUDENT",
            progress_summary=plan.progress_summary(),
        )

    checks: list[VerificationCheck] = []
    issues: list[str] = []

    for step in plan.steps:
        if not step.required:
            checks.append(
                VerificationCheck("structural", step.requirement_id, True, f"optional: {step.objective}")
            )
            continue

        if step.kind == "exercise":
            ok = step.completed_count >= step.expected_count
            checks.append(
                VerificationCheck(
                    "structural",
                    step.requirement_id,
                    ok,
                    f"{step.completed_count}/{step.expected_count} exercises created",
                )
            )
            if not ok:
                issues.append(f"Còn thiếu {step.remaining_count} bài tập.")
        elif step.kind in {"graph", "simulation", "edit"}:
            has_failure = step.has_visual_failure
            render_ok = not has_failure and step.completed_count >= step.expected_count
            checks.append(
                VerificationCheck(
                    "rendering",
                    step.requirement_id,
                    render_ok,
                    f"{step.completed_count}/{step.expected_count} rendered; failure={has_failure}",
                )
            )
            if has_failure:
                failed = sorted(
                    eid for eid, obs in step.evidence.items()
                    if obs.persisted and obs.render_status in {"failed", "timeout", "stale_revision"}
                )
                issues.append(f"Phần tử chưa hiển thị: {', '.join(failed)}.")
            elif step.completed_count < step.expected_count:
                issues.append(f"Còn thiếu {step.remaining_count} đồ thị/mô phỏng đã xác nhận hiển thị.")
            if step.missing_expressions:
                checks.append(
                    VerificationCheck(
                        "content",
                        step.requirement_id,
                        False,
                        f"Missing curves: {', '.join(step.missing_expressions)}",
                    )
                )
                issues.append(f"Đồ thị còn thiếu đường cong: {', '.join(step.missing_expressions)}.")
        elif step.kind == "pdf_reading" and step.page_range is not None:
            first, last = step.page_range
            total = last - first + 1
            ok = step.completed_count >= total
            checks.append(
                VerificationCheck(
                    "content",
                    step.requirement_id,
                    ok,
                    f"{step.completed_count}/{total} PDF pages fully covered",
                )
            )
            if not ok:
                issues.append(f"Chưa đọc đủ {total - step.completed_count} trang tài liệu.")
        else:
            ok = step.verified
            checks.append(
                VerificationCheck(
                    "content",
                    step.requirement_id,
                    ok,
                    f"{step.completed_count}/{step.expected_count} completed",
                )
            )
            if not ok:
                issues.append(f"Chưa hoàn thành: {step.objective}.")

    if plan.uncertain_mutation:
        checks.append(VerificationCheck("structural", "uncertain_mutation", False, "Write timed out"))
        issues.append("Một thao tác ghi bị quá thời gian chờ và cần xác nhận lại.")

    tracked_ids = {eid for step in plan.steps for eid in step.evidence}
    untracked_failures = sorted(plan.visual_failures.keys() - tracked_ids)
    if untracked_failures:
        checks.append(
            VerificationCheck("rendering", "visual_failures", False, f"Unverified: {', '.join(untracked_failures)}")
        )
        issues.append(f"Phần tử chưa hiển thị ổn định: {', '.join(untracked_failures)}.")

    spatial_issues = check_spatial_health(page_elements) if page_elements else []
    for sp in spatial_issues:
        checks.append(VerificationCheck("spatial", ",".join(sp.element_ids), False, sp.detail))

    status = plan.overall_status()
    return VerificationReport(
        status=status,
        checks=checks,
        issues=issues,
        progress_summary=plan.progress_summary(),
        spatial_issues=spatial_issues,
    )
