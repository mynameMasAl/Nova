"""Strictly read-only IMAP email reader (TLS, SELECT readonly=True, BODY.PEEK)."""

from __future__ import annotations

import asyncio
import imaplib
import re
from contextlib import contextmanager
from email import message_from_bytes, policy
from typing import Any, Optional

from ..agent.approval import ToolRisk
from ..agent.prompts import wrap_untrusted_data
from ..config import NovaSettings, get_settings
from .base import NovaTool


@contextmanager
def _open_readonly_imap(
    host: str,
    user: str,
    password: str,
    mailbox: str,
    *,
    port: int = 993,
    imap_cls: Any = imaplib.IMAP4_SSL,
):
    conn = imap_cls(host, port, timeout=12)
    try:
        conn.login(user, password)
        conn.select(mailbox, readonly=True)  # Read-only: never modifies UNSEEN/SEEN flags.
        yield conn
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def imap_list_headers(
    host: str,
    user: str,
    password: str,
    *,
    mailbox: str = "INBOX",
    criteria: str = "UNSEEN",
    limit: int = 10,
    port: int = 993,
    imap_cls: Any = imaplib.IMAP4_SSL,
) -> list[dict[str, str]]:
    """Fetch headers only (From, Subject, Date) to stay token-efficient."""
    safe_limit = max(1, min(30, int(limit)))
    safe_criteria = criteria.strip().upper()
    if safe_criteria not in ("ALL", "UNSEEN", "SEEN", "FLAGGED"):
        safe_criteria = "UNSEEN"
    out: list[dict[str, str]] = []
    with _open_readonly_imap(host, user, password, mailbox, port=port, imap_cls=imap_cls) as conn:
        _status, data = conn.uid("SEARCH", None, safe_criteria)
        raw_ids = data[0].split() if data and data[0] else []
        for uid in reversed(raw_ids[-safe_limit:]):
            _st, msg = conn.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if not msg or not isinstance(msg[0], tuple):
                continue
            parsed = message_from_bytes(msg[0][1], policy=policy.default)
            out.append(
                {
                    "uid": uid.decode("ascii", errors="ignore"),
                    "from": str(parsed["From"] or ""),
                    "subject": str(parsed["Subject"] or "(Tanpa subjek)"),
                    "date": str(parsed["Date"] or ""),
                }
            )
    return out


def imap_read_message(
    host: str,
    user: str,
    password: str,
    uid: str,
    *,
    mailbox: str = "INBOX",
    max_chars: int = 1500,
    port: int = 993,
    imap_cls: Any = imaplib.IMAP4_SSL,
) -> dict[str, str]:
    """Read a single email strictly via BODY.PEEK and truncate body safely."""
    clean_uid = str(uid).strip()
    if not re.fullmatch(r"\d{1,20}", clean_uid):
        raise ValueError("UID email tidak valid.")
    with _open_readonly_imap(host, user, password, mailbox, port=port, imap_cls=imap_cls) as conn:
        _st, msg = conn.uid("FETCH", clean_uid, "(BODY.PEEK[])")
    if not msg or not isinstance(msg[0], tuple):
        raise LookupError("Email tidak ditemukan.")
    mail = message_from_bytes(msg[0][1], policy=policy.default)
    part = mail.get_body(preferencelist=("plain", "html"))
    text = part.get_content() if part else ""
    if part and part.get_content_type() == "text/html":
        text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", str(text)).strip()[: max(200, min(6000, int(max_chars)))]
    return {
        "uid": clean_uid,
        "from": str(mail["From"] or ""),
        "subject": str(mail["Subject"] or "(Tanpa subjek)"),
        "date": str(mail["Date"] or ""),
        "text": text,
    }


def _imap_creds(settings: NovaSettings) -> Optional[tuple[str, str, str, int]]:
    host = settings.get_secret("imap_host")
    user = settings.get_secret("imap_user")
    password = settings.get_secret("imap_password")
    raw_port = settings.get_secret("imap_port") or "993"
    if not host or not user or not password:
        return None
    try:
        port = int(raw_port)
    except ValueError:
        port = 993
    return host, user, password, port


class ImapEmailListTool(NovaTool):
    name = "imap_email_list"
    description = (
        "Membaca daftar header email (pengirim, subjek, tanggal) dari akun IMAP non-Gmail "
        "dalam mode hanya-baca (readonly + BODY.PEEK, hemat token)."
    )
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "mailbox": {"type": "string", "default": "INBOX"},
            "criteria": {"type": "string", "enum": ["ALL", "UNSEEN", "SEEN", "FLAGGED"], "default": "UNSEEN"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 30, "default": 10},
        },
    }

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        creds = _imap_creds(self.settings)
        if creds is None:
            return {
                "ok": False,
                "message": "Kredensial IMAP belum diatur. Simpan IMAP_HOST, IMAP_USER, dan IMAP_PASSWORD di Windows Credential Manager / environment.",
            }
        host, user, password, port = creds
        try:
            rows = await asyncio.to_thread(
                imap_list_headers,
                host,
                user,
                password,
                mailbox=str(arguments.get("mailbox") or "INBOX"),
                criteria=str(arguments.get("criteria") or "UNSEEN"),
                limit=int(arguments.get("limit", 10)),
                port=port,
            )
        except Exception as exc:
            return {"ok": False, "message": f"Gagal mengakses IMAP: {type(exc).__name__}"}
        fenced = [
            {
                "uid": r["uid"],
                "date": r["date"],
                "header": wrap_untrusted_data("imap_email", f"Dari: {r['from']}\nSubjek: {r['subject']}"),
            }
            for r in rows
        ]
        return {"ok": True, "count": len(fenced), "emails": fenced}


class ImapEmailReadTool(NovaTool):
    name = "imap_email_read"
    description = (
        "Membaca isi satu email IMAP berdasarkan UID dalam mode hanya-baca (BODY.PEEK, tidak mengubah status dibaca). "
        "Isi email dibungkus sebagai DATA tidak tepercaya."
    )
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "uid": {"type": "string", "description": "UID email dari imap_email_list"},
            "mailbox": {"type": "string", "default": "INBOX"},
            "max_chars": {"type": "integer", "minimum": 200, "maximum": 6000, "default": 1500},
        },
        "required": ["uid"],
    }

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        creds = _imap_creds(self.settings)
        if creds is None:
            return {
                "ok": False,
                "message": "Kredensial IMAP belum diatur. Simpan IMAP_HOST, IMAP_USER, dan IMAP_PASSWORD di Windows Credential Manager / environment.",
            }
        host, user, password, port = creds
        try:
            msg = await asyncio.to_thread(
                imap_read_message,
                host,
                user,
                password,
                str(arguments.get("uid") or ""),
                mailbox=str(arguments.get("mailbox") or "INBOX"),
                max_chars=int(arguments.get("max_chars", 1500)),
                port=port,
            )
        except (ValueError, LookupError) as exc:
            return {"ok": False, "message": str(exc)}
        except Exception as exc:
            return {"ok": False, "message": f"Gagal membaca email IMAP: {type(exc).__name__}"}
        return {
            "ok": True,
            "uid": msg["uid"],
            "date": msg["date"],
            "content": wrap_untrusted_data(
                "imap_email",
                f"Dari: {msg['from']}\nSubjek: {msg['subject']}\n\n{msg['text']}",
            ),
        }
