"""Skill catalog loader for `.agents/skills/*/SKILL.md`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path, PurePosixPath
from time import monotonic
from typing import Any

from .db import WORKSPACE_ROOT

SKILLS_DIR: Path = WORKSPACE_ROOT / ".agents" / "skills"

_READ_LIMIT = 6000
_MAX_MARKDOWN_BYTES = 512_000


@lru_cache(maxsize=32)
def _read_markdown(path: Path, *, mtime_ns: int, size: int) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def load_skill_catalog() -> dict[str, dict[str, str]]:
    """Reuse the catalog across requests and discover updates within five seconds."""
    return _load_skill_catalog(SKILLS_DIR, int(monotonic() // 5))


@lru_cache(maxsize=2)
def _load_skill_catalog(directory: Path, refresh_window: int) -> dict[str, dict[str, str]]:
    catalog: dict[str, dict[str, str]] = {}
    if not directory.exists():
        return catalog
    for skill_file in sorted(directory.glob("*/SKILL.md")):
        try:
            if not skill_file.resolve().is_relative_to(directory.resolve()):
                continue
            stat = skill_file.stat()
            if stat.st_size > _MAX_MARKDOWN_BYTES:
                continue
            raw = _read_markdown(skill_file, mtime_ns=stat.st_mtime_ns, size=stat.st_size)
        except OSError:
            continue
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
            "directory": skill_file.parent.name,
        }
    return catalog


def read_skill_document(name: str, path: str = "SKILL.md", offset: int = 0) -> dict[str, Any]:
    skill = load_skill_catalog().get(name)
    if skill is None:
        return {"ok": False, "error": f"Skill not found: {name}"}
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts or "\\" in path or ":" in path or relative.suffix.lower() != ".md":
        return {"ok": False, "error": "Choose a relative Markdown file listed by this skill."}
    skills_dir = SKILLS_DIR.resolve()
    root = (skills_dir / skill["directory"]).resolve()
    file = (root / relative).resolve()
    if not root.is_relative_to(skills_dir) or not file.is_relative_to(root):
        return {"ok": False, "error": "The Markdown file must be inside this skill."}
    try:
        stat = file.stat()
        if not file.is_file() or stat.st_size > _MAX_MARKDOWN_BYTES:
            return {"ok": False, "error": "The skill Markdown file is unavailable or too large."}
        content = skill["body"] if relative.as_posix() == "SKILL.md" else _read_markdown(
            file, mtime_ns=stat.st_mtime_ns, size=stat.st_size,
        )
    except OSError:
        return {"ok": False, "error": "The skill Markdown file could not be read."}
    end = offset + _READ_LIMIT
    result: dict[str, Any] = {
        "ok": True, "name": name, "path": relative.as_posix(), "content": content[offset:end],
    }
    if end < len(content):
        result["nextOffset"] = end
    if relative.as_posix() == "SKILL.md" and offset == 0:
        result["resources"] = [
            resource.relative_to(root).as_posix()
            for resource in sorted(root.rglob("*.md"))
            if resource != file and resource.is_file() and resource.resolve().is_relative_to(root)
        ][:32]
    return result
