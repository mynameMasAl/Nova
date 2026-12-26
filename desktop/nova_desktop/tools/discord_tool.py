"""Discord community summary reader using discord.py REST/bot token."""

from __future__ import annotations

import re
from typing import Any, Optional

import httpx

from ..agent.approval import ToolRisk
from ..agent.prompts import wrap_untrusted_data
from ..config import NovaSettings, get_settings
from ..db.repositories import NovaRepository
from .base import NovaTool


class DiscordSummaryTool(NovaTool):
    name = "discord_summary"
    description = "Mengambil pesan terbaru dari channel Discord yang diizinkan untuk dirangkum."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "channel_id": {"type": "string", "description": "ID channel Discord target (opsional jika sudah diatur default)"},
            "limit": {"type": "integer", "default": 20},
        },
        "required": [],
    }

    def __init__(self, repo: NovaRepository, settings: Optional[NovaSettings] = None) -> None:
        self.repo = repo
        self.settings = settings or get_settings()

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        token = self.settings.get_secret("discord_bot_token")
        if not token:
            return {
                "ok": False,
                "message": "Discord Bot Token belum diatur. Buka Pengaturan > Discord untuk mengisinya.",
            }
        raw_ch = str(arguments.get("channel_id") or "").strip()
        if not raw_ch and self.settings.discord_channel_ids.strip():
            raw_ch = self.settings.discord_channel_ids.split(",")[0].strip()
        if not raw_ch:
            return {
                "ok": False,
                "message": "Channel ID Discord belum diisi. Sebutkan channel_id atau atur di Pengaturan > Discord.",
            }
        channel_id = raw_ch
        if not re.fullmatch(r"\d{1,30}", channel_id):
            return {"ok": False, "message": "Channel ID Discord tidak valid (harus berupa angka)."}
        limit = max(1, min(50, int(arguments.get("limit", 20))))
        headers = {"Authorization": f"Bot {token}"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"https://discord.com/api/v10/channels/{channel_id}/messages?limit={limit}",
                headers=headers,
            )
            resp.raise_for_status()
            rows = resp.json()
        lines = [
            f"{(r.get('author') or {}).get('username', 'anon')}: {r.get('content', '')}"
            for r in reversed(rows)
            if r.get("content")
        ]
        joined = "\n".join(lines)[:4000]
        self.repo.add_summary("discord", f"Channel {channel_id}: {len(lines)} pesan terbaru.")
        return {
            "ok": True,
            "message_count": len(lines),
            "content": wrap_untrusted_data("discord", joined),
        }
