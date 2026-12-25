"""Gmail API integration (incremental history.list polling + local Sumy fallback)."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any, Optional

from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from ..agent.approval import ToolRisk
from ..agent.prompts import wrap_untrusted_data
from ..config import DATA_DIR, NovaSettings, get_fernet, get_settings
from ..db.repositories import NovaRepository
from .base import NovaTool

try:
    import ringkas as local_ringkas
except Exception:  # pragma: no cover
    local_ringkas = None  # type: ignore[assignment]

GMAIL_CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]
GOOGLE_TOKEN_FILE = DATA_DIR / "google_oauth_token.enc"


def load_google_credentials(settings: Optional[NovaSettings] = None) -> Optional[Credentials]:
    """Decrypt and refresh stored Google OAuth credentials for Gmail/Calendar."""
    cfg = settings or get_settings()
    if not GOOGLE_TOKEN_FILE.exists():
        return None
    try:
        fernet = get_fernet(cfg)
        raw = fernet.decrypt(GOOGLE_TOKEN_FILE.read_bytes())
        creds = Credentials.from_authorized_user_info(json.loads(raw.decode("utf-8")), GMAIL_CALENDAR_SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(GoogleRequest())
            save_google_credentials(creds, cfg)
        return creds
    except Exception:
        return None


def save_google_credentials(creds: Credentials, settings: Optional[NovaSettings] = None) -> None:
    """Encrypt Google OAuth credentials with Fernet on local disk."""
    cfg = settings or get_settings()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fernet = get_fernet(cfg)
    payload = creds.to_json().encode("utf-8")
    GOOGLE_TOKEN_FILE.write_bytes(fernet.encrypt(payload))


def authorize_google_workspace(settings: Optional[NovaSettings] = None) -> Credentials:
    """Launch desktop OAuth consent for Gmail + Google Calendar and save encrypted token."""
    cfg = settings or get_settings()
    secrets_path = cfg.google_client_secrets_path.strip()
    if not secrets_path or not Path(secrets_path).exists():
        raise FileNotFoundError(
            "GOOGLE_CLIENT_SECRETS_PATH belum diatur atau file client_secret.json tidak ditemukan."
        )
    flow = InstalledAppFlow.from_client_secrets_file(secrets_path, GMAIL_CALENDAR_SCOPES)
    creds = flow.run_local_server(port=0)
    save_google_credentials(creds, cfg)
    return creds


def _extract_body_snippet(payload: dict[str, Any]) -> str:
    body_data = (payload.get("body") or {}).get("data")
    if body_data:
        try:
            return base64.urlsafe_b64decode(body_data.encode("ascii")).decode("utf-8", errors="ignore")
        except Exception:
            pass
    for part in payload.get("parts") or []:
        if part.get("mimeType") == "text/plain" and (part.get("body") or {}).get("data"):
            try:
                return base64.urlsafe_b64decode(part["body"]["data"].encode("ascii")).decode("utf-8", errors="ignore")
            except Exception:
                continue
    return ""


def make_dedupe_key(origin: str, ref: str) -> str:
    return hashlib.sha256(f"{origin}:{ref}".encode("utf-8")).hexdigest()[:32]


class GmailListTool(NovaTool):
    name = "gmail_list"
    description = "Membaca daftar email terbaru di Gmail menggunakan history.list atau inbox terbaru."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "max_results": {"type": "integer", "default": 5},
        },
    }

    def __init__(self, repo: NovaRepository, settings: Optional[NovaSettings] = None) -> None:
        self.repo = repo
        self.settings = settings or get_settings()

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        creds = load_google_credentials(self.settings)
        if creds is None:
            return {
                "ok": False,
                "message": "Akun Gmail belum terhubung. Hubungkan melalui Pengaturan > Layanan terhubung > Gmail.",
                "emails": [],
            }
        max_results = max(1, min(15, int(arguments.get("max_results", 5))))
        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        last_hid = str(self.repo.local.get_pref("gmail_last_history_id", "") or "")
        msg_ids: list[str] = []

        if last_hid:
            try:
                hist = (
                    service.users()
                    .history()
                    .list(userId="me", startHistoryId=last_hid, historyTypes=["messageAdded"])
                    .execute()
                )
                for h in hist.get("history") or []:
                    for added in h.get("messagesAdded") or []:
                        mid = (added.get("message") or {}).get("id")
                        if mid and mid not in msg_ids:
                            msg_ids.append(mid)
                if hist.get("historyId"):
                    self.repo.local.set_pref("gmail_last_history_id", str(hist["historyId"]))
            except Exception:
                msg_ids = []

        if not msg_ids:
            listed = service.users().messages().list(userId="me", maxResults=max_results, labelIds=["INBOX"]).execute()
            msg_ids = [m["id"] for m in (listed.get("messages") or [])]

        emails: list[dict[str, Any]] = []
        newest_hid = last_hid
        for mid in msg_ids[:max_results]:
            detail = (
                service.users()
                .messages()
                .get(userId="me", id=mid, format="full")
                .execute()
            )
            if detail.get("historyId"):
                newest_hid = str(detail["historyId"])
            headers = {h["name"].lower(): h["value"] for h in (detail.get("payload") or {}).get("headers", [])}
            subject = headers.get("subject", "(Tanpa subjek)")
            sender = headers.get("from", "")
            snippet = detail.get("snippet", "")
            body = _extract_body_snippet(detail.get("payload") or {})[:1200] or snippet
            summary = local_ringkas.summarize(body, limit=2) if local_ringkas else snippet
            emails.append(
                {
                    "id": mid,
                    "from": sender,
                    "subject": subject,
                    "summary": summary or snippet,
                    "content": wrap_untrusted_data("gmail", f"Dari: {sender}\nSubjek: {subject}\n{body}"),
                    "dedupe_key": make_dedupe_key("gmail", mid),
                }
            )
        if newest_hid:
            self.repo.local.set_pref("gmail_last_history_id", newest_hid)
        return {"ok": True, "count": len(emails), "emails": emails}
