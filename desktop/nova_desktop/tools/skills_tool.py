"""Nova tool wrapper for progressive-disclosure Agent Skills (`SKILL.md`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..agent.approval import ToolRisk
from ..agent.skills_loader import SKILLS_ROOT, load_skill_body
from .base import NovaTool


class SkillLoadTool(NovaTool):
    name = "skill_load"
    description = "Memuat instruksi lengkap dari skill Nova (`nova-skills/*/SKILL.md`) sesuai kebutuhan (hemat token)."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {"name": {"type": "string", "description": "Nama skill (mis. 'cari-dokumen', 'web-browser')"}},
        "required": ["name"],
    }

    def __init__(self, root: Path = SKILLS_ROOT) -> None:
        self.root = root

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        name = str(arguments.get("name") or "").strip()
        body = load_skill_body(name, root=self.root)
        if body is None:
            return {"ok": False, "message": f"Skill '{name}' tidak ditemukan."}
        return {"ok": True, "name": name, "instructions": body[:6000]}
