"""Resolve short Vietnamese follow-up references against live classroom state."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from whiteboard.models import BoardElement
from whiteboard.pedagogy.intent import normalize_vietnamese

_COLOR_ALIASES: dict[str, tuple[str, ...]] = {
    "do": ("#dc2626", "#ef4444", "#b91c1c", "red", "crimson"),
    "xanh": ("#2563eb", "#3b82f6", "#1d4ed8", "blue", "#16a34a", "#22c55e", "green"),
    "cam": ("#ea580c", "#f97316", "orange"),
    "tim": ("#7c3aed", "#8b5cf6", "#9333ea", "purple"),
    "vang": ("#eab308", "#f59e0b", "yellow"),
}

_DEICTIC_RE = re.compile(
    r"\b(?:no|cai nay|cai vua roi|hinh vua roi|khoi nay|khoi do|duong nay|duong vua ve|duong mau (?:do|xanh|cam|tim|vang)|"
    r"hinh ben trai|hinh ben phai|cong thuc o tren|vat thu hai|vat thu nhat|vi du luc nay|buoc truoc)\b"
)


@dataclass
class ReferenceResolution:
    resolved_ids: list[str] = field(default_factory=list)
    ambiguous: bool = False
    reason: str = ""

    def to_context_line(self) -> str | None:
        if self.resolved_ids and not self.ambiguous:
            return f"- Resolved target reference ({self.reason}): {', '.join(self.resolved_ids)}"
        if self.ambiguous and self.resolved_ids:
            return (
                f"- Ambiguous reference ({self.reason}). Plausible targets: {', '.join(self.resolved_ids[:4])}. "
                "Ask briefly before mutating the wrong object."
            )
        return None


def _matches_color(el: BoardElement, color_key: str) -> bool:
    tokens = _COLOR_ALIASES.get(color_key, ())
    stroke = str(el.style.strokeColor or "").lower()
    if any(tok in stroke for tok in tokens):
        return True
    meta_str = str(el.meta.get("plot") or el.meta.get("simParams") or "").lower()
    return any(tok in meta_str for tok in tokens)


def resolve_references(
    prompt: str,
    elements: list[BoardElement],
    *,
    selected_ids: list[str] | None = None,
    active_sim_ids: list[str] | None = None,
) -> ReferenceResolution:
    """Resolve explicit Vietnamese deictic references without pulling the whole board."""
    normalized = normalize_vietnamese(prompt)
    if not _DEICTIC_RE.search(normalized):
        return ReferenceResolution()

    visible = [el for el in elements if not el.hidden and el.type != "pdf_page"]
    if not visible:
        return ReferenceResolution()

    selected = set(selected_ids or ())
    if selected and re.search(r"\b(?:no|cai nay|khoi nay|duong nay)\b", normalized):
        live_selected = [el.id for el in visible if el.id in selected]
        if live_selected:
            return ReferenceResolution(live_selected[:4], ambiguous=False, reason="current selection")

    color_match = re.search(r"\bduong mau (do|xanh|cam|tim|vang)\b", normalized)
    if color_match:
        color_key = color_match.group(1)
        matches = [el.id for el in visible if _matches_color(el, color_key)]
        if len(matches) == 1:
            return ReferenceResolution(matches, ambiguous=False, reason=f"color '{color_key}'")
        if len(matches) > 1:
            return ReferenceResolution(matches[:4], ambiguous=True, reason=f"multiple '{color_key}' elements")

    if re.search(r"\bcong thuc o tren\b", normalized):
        formulas = sorted(
            (el for el in visible if el.type == "formula" or el.mathSource),
            key=lambda el: el.updatedAt,
            reverse=True,
        )
        if formulas:
            return ReferenceResolution([formulas[0].id], ambiguous=False, reason="latest formula")

    if re.search(r"\b(?:hinh ben trai|hinh ben phai)\b", normalized):
        visuals = [el for el in visible if el.type in {"graph", "simulation", "image", "shape"}]
        if visuals:
            ordered = sorted(visuals, key=lambda el: el.x)
            target = ordered[0] if "ben trai" in normalized else ordered[-1]
            return ReferenceResolution([target.id], ambiguous=False, reason="spatial position")

    if re.search(r"\b(?:cai vua roi|hinh vua roi|duong vua ve|no)\b", normalized):
        if active_sim_ids:
            live_sims = [el.id for el in visible if el.id in set(active_sim_ids)]
            if len(live_sims) == 1:
                return ReferenceResolution(live_sims, ambiguous=False, reason="active simulation")
        recent_agent = sorted(
            (el for el in visible if el.author == "agent"),
            key=lambda el: el.updatedAt,
            reverse=True,
        )
        if recent_agent:
            return ReferenceResolution([recent_agent[0].id], ambiguous=False, reason="most recent agent element")

    return ReferenceResolution()
