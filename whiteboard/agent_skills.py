"""Skill catalog loader for `.agents/skills/*/SKILL.md`."""

from __future__ import annotations

from pathlib import Path

from .db import WORKSPACE_ROOT

SKILLS_DIR: Path = WORKSPACE_ROOT / ".agents" / "skills"

_SKILL_CATALOG_CACHE: dict[str, dict[str, str]] | None = None


def load_skill_catalog() -> dict[str, dict[str, str]]:
    """Scan `.agents/skills/*/SKILL.md` once and cache metadata and body safely."""
    global _SKILL_CATALOG_CACHE
    if _SKILL_CATALOG_CACHE is not None:
        return _SKILL_CATALOG_CACHE
    catalog: dict[str, dict[str, str]] = {}
    if not SKILLS_DIR.exists():
        _SKILL_CATALOG_CACHE = catalog
        return catalog
    for skill_file in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        raw = skill_file.read_text(encoding="utf-8", errors="replace")
        name = skill_file.parent.name
        desc = ""
        body = raw
        if raw.startswith("---"):
            parts = raw.split("---", 2)
            if len(parts) == 3:
                frontmatter, body = parts[1], parts[2].strip()
                for line in frontmatter.splitlines():
                    low = line.strip().lower()
                    if low.startswith("name:"):
                        val = line.split(":", 1)[1].strip().strip('"').strip("'")
                        if val:
                            name = val
                    elif low.startswith("description:"):
                        desc = line.split(":", 1)[1].strip().strip('"').strip("'").lstrip(">-").strip()
                if not desc:
                    desc_lines: list[str] = []
                    in_desc = False
                    for line in frontmatter.splitlines():
                        if line.strip().lower().startswith("description:"):
                            in_desc = True
                            continue
                        if in_desc:
                            if line.startswith((" ", "\t")):
                                desc_lines.append(line.strip())
                            else:
                                break
                    desc = " ".join(desc_lines)
        catalog[name] = {
            "name": name,
            "description": desc[:260],
            "body": body,
        }
    _SKILL_CATALOG_CACHE = catalog
    return catalog
