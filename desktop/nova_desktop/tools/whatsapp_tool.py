"""WhatsApp notification ingestion and task extraction."""

from __future__ import annotations

import re
from typing import Any, Optional

import httpx

from ..agent.approval import ToolRisk
from ..agent.prompts import wrap_untrusted_data
from ..config import NovaSettings, get_settings
from ..db.repositories import NovaRepository
from .base import NovaTool
from .gmail_tool import make_dedupe_key

try:
    import ringkas as local_ringkas
except Exception:  # pragma: no cover
    local_ringkas = None  # type: ignore[assignment]

_DEADLINE_HINT = re.compile(
    r"\b(deadline|tenggat|kumpul|dikumpulkan|besok|senin|selasa|rabu|kamis|jumat|sabtu|minggu|rapat|meeting|tugas)\b",
    re.IGNORECASE,
)


def ingest_whatsapp_notification(
    repo: NovaRepository,
    *,
    user_id: str,
    sender: str,
    group_name: str,
    message_text: str,
    timestamp_key: str = "",
) -> dict[str, Any]:
    """Summarize incoming WhatsApp Android notification and extract task if relevant."""
    summary = local_ringkas.summarize(message_text, limit=2) if local_ringkas else message_text[:200]
    dedupe = make_dedupe_key("whatsapp", f"{group_name}:{sender}:{timestamp_key or message_text[:80]}")
    is_task = bool(_DEADLINE_HINT.search(message_text))
    category = "kampus" if re.search(r"\b(kelas|kuliah|dosen|praktikum|if-|tugas)\b", f"{group_name} {message_text}", re.I) else "komunitas"

    created_task = None
    if is_task:
        title = f"{sender}: {message_text.strip().splitlines()[0][:90]}"
        created_task = repo.create_or_update_task(
            {
                "user_id": user_id,
                "title": title,
                "detail": summary,
                "category": category,
                "origin": "whatsapp",
                "origin_ref": group_name or sender,
                "priority": 1 if re.search(r"\b(hari ini|segera|urgent|2 jam|rapat)\b", message_text, re.I) else 2,
                "dedupe_key": dedupe,
            }
        )
        repo.add_notification(
            title=f"WhatsApp · {group_name or sender}",
            body=summary or message_text[:140],
            level="urgent" if created_task["priority"] == 1 else "normal",
        )
    return {"summarized": summary, "task_created": created_task is not None, "task": created_task}


class WhatsAppTasksTool(NovaTool):
    name = "whatsapp_recent_tasks"
    description = "Membaca daftar tugas dan notifikasi terbaru yang masuk dari WhatsApp."
    risk = ToolRisk.READ
    parameters = {"type": "object", "properties": {"limit": {"type": "integer", "default": 10}}}

    def __init__(self, repo: NovaRepository) -> None:
        self.repo = repo

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        limit = max(1, min(30, int(arguments.get("limit", 10))))
        tasks = [t for t in self.repo.list_tasks() if t.get("origin") == "whatsapp"][:limit]
        fenced = [
            {
                **t,
                "title": wrap_untrusted_data("whatsapp", str(t.get("title") or "")),
                "detail": wrap_untrusted_data("whatsapp", str(t.get("detail") or "")),
            }
            for t in tasks
        ]
        return {"ok": True, "tasks": fenced}


class WhatsAppSendTool(NovaTool):
    name = "whatsapp_send_message"
    description = "Mengirim pesan WhatsApp melalui WhatsApp Cloud API atau gateway terkonfigurasi (wajib izin)."
    risk = ToolRisk.DESTRUCTIVE
    parameters = {
        "type": "object",
        "properties": {
            "to": {"type": "string", "description": "Nomor tujuan format internasional (contoh: 6281234567890)"},
            "message": {"type": "string", "description": "Isi pesan yang akan dikirim"},
        },
        "required": ["to", "message"],
    }

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()

    def describe_action(self, arguments: dict[str, Any]) -> str:
        return f"Kirim pesan WhatsApp ke {arguments.get('to', '?')}: {str(arguments.get('message', ''))[:80]}"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        token = self.settings.get_secret("whatsapp_api_token")
        phone_id = self.settings.whatsapp_phone_number_id.strip()
        custom_url = self.settings.whatsapp_api_url.strip()
        to_num = str(arguments["to"]).strip()
        text = str(arguments["message"]).strip()
        if not token:
            return {
                "ok": False,
                "message": "WhatsApp API Token belum diatur. Buka Pengaturan > WhatsApp untuk mengisinya.",
            }
        url = custom_url or (f"https://graph.facebook.com/v21.0/{phone_id}/messages" if phone_id else "")
        if not url:
            return {
                "ok": False,
                "message": "Phone Number ID Meta atau Custom Gateway URL WhatsApp belum diisi di Pengaturan.",
            }
        url_low = url.lower()
        if not (
            url_low.startswith("https://")
            or url_low.startswith(("http://127.0.0.1", "http://localhost"))
        ):
            return {
                "ok": False,
                "message": "Custom Gateway URL WhatsApp harus memakai HTTPS (atau HTTP loopback lokal).",
            }
        payload: dict[str, Any] = (
            {"target": to_num, "message": text}
            if custom_url and "graph.facebook.com" not in custom_url
            else {
                "messaging_product": "whatsapp",
                "to": to_num,
                "type": "text",
                "text": {"body": text},
            }
        )
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            return {"ok": True, "to": to_num, "response": resp.json()}
