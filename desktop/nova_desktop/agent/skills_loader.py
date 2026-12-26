"""Progressive-disclosure Agent Skills (`SKILL.md`) catalog and loader for Nova."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

_HERE = Path(__file__).resolve()
SKILLS_ROOT = (
    _HERE.parents[3] / "nova-skills"
    if (_HERE.parents[3] / "nova-skills").exists()
    else _HERE.parents[2] / "nova-skills"
)


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse minimal YAML frontmatter (name, description) without extra dependencies."""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        meta[k.strip().lower()] = v.strip().strip('"\'')
    return meta, parts[2].strip()


def list_skills(root: Path = SKILLS_ROOT) -> list[dict[str, str]]:
    """Return compact skill metadata (name + description only) for progressive disclosure."""
    if not root.exists() or not root.is_dir():
        return []
    items: list[dict[str, str]] = []
    for skill_md in sorted(root.glob("*/SKILL.md")):
        try:
            meta, _body = _parse_frontmatter(skill_md.read_text(encoding="utf-8"))
        except OSError:
            continue
        name = meta.get("name") or skill_md.parent.name
        desc = meta.get("description") or ""
        if name and desc:
            items.append({"name": name, "description": desc, "path": str(skill_md)})
    return items


def load_skill_body(name: str, root: Path = SKILLS_ROOT) -> Optional[str]:
    """Load the full SKILL.md body strictly by matching skill name inside SKILLS_ROOT."""
    target = name.strip().lower()
    if not target:
        return None
    for item in list_skills(root):
        if item["name"].lower() == target:
            md_path = Path(item["path"]).resolve()
            if not md_path.is_relative_to(root.resolve()):
                return None
            _meta, body = _parse_frontmatter(md_path.read_text(encoding="utf-8"))
            return body
    return None


def format_skills_catalog(root: Path = SKILLS_ROOT) -> str:
    """Format compact skill directory appended to the system prompt."""
    skills = list_skills(root)
    if not skills:
        return ""
    lines = ["\nSkill Nova tersedia (panggil skill_load jika butuh panduan detail):"]
    for s in skills:
        lines.append(f"- {s['name']}: {s['description']}")
    return "\n".join(lines)
