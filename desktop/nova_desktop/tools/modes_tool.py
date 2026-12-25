"""Mode activation engine: switches app theme, Windows theme, Focus Assist, and playlist."""

from __future__ import annotations

import webbrowser
from typing import Any, Callable, Optional

from ..agent.approval import ToolRisk
from ..db.repositories import NovaRepository
from ..system.dnd import set_focus_assist
from ..system.windows_theme import set_windows_theme
from .base import NovaTool


class ModesActivateTool(NovaTool):
    name = "modes_activate"
    description = (
        "Mengaktifkan mode personal (seperti 'Fokus belajar', 'Kerja', 'Santai', 'Tidur') "
        "yang mengubah tema, Jangan Ganggu, dan playlist YouTube Music sekaligus."
    )
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {"mode_name": {"type": "string"}},
        "required": ["mode_name"],
    }

    def __init__(
        self,
        repo: NovaRepository,
        on_mode_activated: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> None:
        self.repo = repo
        self.on_mode_activated = on_mode_activated

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        target = str(arguments["mode_name"]).strip()
        mode = self.repo.activate_mode(target)
        if mode is None:
            available = ", ".join(m["name"] for m in self.repo.list_modes())
            return {"ok": False, "message": f"Mode '{target}' tidak ditemukan. Pilihan: {available}"}

        results: list[dict[str, Any]] = []
        self.repo.local.set_pref("theme", mode["theme"])
        ok_theme, msg_theme = set_windows_theme(mode["theme"])
        results.append({"step": "windows_theme", "ok": ok_theme, "detail": msg_theme})

        ok_dnd, msg_dnd = set_focus_assist(bool(mode.get("dnd")))
        results.append({"step": "focus_assist", "ok": ok_dnd, "detail": msg_dnd})

        playlist = (mode.get("playlist_url") or "").strip()
        if playlist.startswith(("https://", "http://")):
            try:
                webbrowser.open(playlist)
                results.append({"step": "playlist", "ok": True, "detail": playlist})
            except Exception as exc:
                results.append({"step": "playlist", "ok": False, "detail": str(exc)})

        if self.on_mode_activated:
            try:
                self.on_mode_activated(mode)
            except Exception:
                pass

        return {"ok": True, "mode": mode["name"], "actions": results}
