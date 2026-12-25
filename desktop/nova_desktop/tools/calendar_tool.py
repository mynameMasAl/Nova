"""Google Calendar read and approval-gated event creation tools."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from googleapiclient.discovery import build

from ..agent.approval import ToolRisk
from ..config import NovaSettings, get_settings
from .base import NovaTool
from .gmail_tool import load_google_credentials


class CalendarListTool(NovaTool):
    name = "calendar_list"
    description = "Membaca daftar acara Google Kalender mendatang."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "days_ahead": {"type": "integer", "default": 7},
            "max_results": {"type": "integer", "default": 10},
        },
    }

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        creds = load_google_credentials(self.settings)
        if creds is None:
            return {
                "ok": False,
                "message": "Google Kalender belum terhubung. Hubungkan lewat Pengaturan > Google Kalender.",
                "events": [],
            }
        days = max(1, min(30, int(arguments.get("days_ahead", 7))))
        limit = max(1, min(25, int(arguments.get("max_results", 10))))
        now = datetime.now(timezone.utc)
        time_min = now.isoformat()
        time_max = (now + timedelta(days=days)).isoformat()
        service = build("calendar", "v3", credentials=creds, cache_discovery=False)
        res = (
            service.events()
            .list(
                calendarId="primary",
                timeMin=time_min,
                timeMax=time_max,
                maxResults=limit,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        events = [
            {
                "id": ev.get("id"),
                "summary": ev.get("summary", "(Tanpa judul)"),
                "start": (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date"),
                "end": (ev.get("end") or {}).get("dateTime") or (ev.get("end") or {}).get("date"),
            }
            for ev in (res.get("items") or [])
        ]
        return {"ok": True, "events": events}


class CalendarCreateTool(NovaTool):
    name = "calendar_create"
    description = "Membuat acara baru di Google Kalender. WAJIB melewati persetujuan Alvin terlebih dahulu."
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "start_iso": {"type": "string", "description": "ISO-8601 datetime, mis. 2026-12-26T20:00:00+07:00"},
            "end_iso": {"type": "string"},
            "description": {"type": "string"},
        },
        "required": ["summary", "start_iso"],
    }

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()

    def describe_action(self, arguments: dict[str, Any]) -> str:
        title = arguments.get("summary", "Acara baru")
        start = arguments.get("start_iso", "")
        return f"Tambahkan '{title}' ke Google Kalender pada {start}?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        creds = load_google_credentials(self.settings)
        if creds is None:
            return {"ok": False, "message": "Google Kalender belum terhubung."}
        start_iso = str(arguments["start_iso"])
        end_iso = arguments.get("end_iso")
        if not end_iso:
            dt = datetime.fromisoformat(start_iso)
            end_iso = (dt + timedelta(hours=1)).isoformat()
        body = {
            "summary": str(arguments["summary"]),
            "description": str(arguments.get("description", "Ditambahkan oleh Nova atas persetujuan Alvin.")),
            "start": {"dateTime": start_iso, "timeZone": "Asia/Jakarta"},
            "end": {"dateTime": end_iso, "timeZone": "Asia/Jakarta"},
        }
        service = build("calendar", "v3", credentials=creds, cache_discovery=False)
        created = service.events().insert(calendarId="primary", body=body).execute()
        return {"ok": True, "event_id": created.get("id"), "htmlLink": created.get("htmlLink")}
