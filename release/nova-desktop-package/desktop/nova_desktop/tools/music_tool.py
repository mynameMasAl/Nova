"""YouTube Music playlist launch and Windows media key control."""

from __future__ import annotations

import ctypes
import sys
import webbrowser
from typing import Any

from ..agent.approval import ToolRisk
from .base import NovaTool

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002


def send_media_key(vk_code: int) -> bool:
    """Press and release a Windows virtual media key."""
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    user32.keybd_event(vk_code, 0, 0, 0)
    user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
    return True


class MusicControlTool(NovaTool):
    name = "music_control"
    description = "Memutar playlist YouTube Music atau mengontrol playback (play_pause, next, prev)."
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["play_pause", "next", "prev", "open_playlist"]},
            "playlist_url": {"type": "string"},
        },
        "required": ["action"],
    }

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        action = str(arguments.get("action", "play_pause"))
        if action == "open_playlist":
            url = str(arguments.get("playlist_url") or "https://music.youtube.com")
            if not url.startswith(("https://", "http://")):
                return {"ok": False, "message": "URL playlist tidak valid."}
            webbrowser.open(url)
            return {"ok": True, "action": "open_playlist", "url": url}
        mapping = {
            "play_pause": VK_MEDIA_PLAY_PAUSE,
            "next": VK_MEDIA_NEXT_TRACK,
            "prev": VK_MEDIA_PREV_TRACK,
        }
        vk = mapping.get(action, VK_MEDIA_PLAY_PAUSE)
        ok = send_media_key(vk)
        return {"ok": ok, "action": action}
