"""Unified repository synchronizing local SQLite state and Supabase."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from ..auth import DesktopSessionManager
from ..config import NovaSettings, get_settings
from .local_store import LocalStore
from .supabase_client import SupabaseGateway


class NovaRepository:
    """High-level data access layer used by both FastAPI endpoints and PySide6 UI."""

    def __init__(
        self,
        settings: Optional[NovaSettings] = None,
        local: Optional[LocalStore] = None,
        supabase: Optional[SupabaseGateway] = None,
        session_mgr: Optional[DesktopSessionManager] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.local = local or LocalStore()
        self.supabase = supabase or SupabaseGateway(self.settings)
        self.session_mgr = session_mgr or DesktopSessionManager(self.settings)
        if self.session_mgr.is_signed_in:
            self.supabase.set_user_token(self.session_mgr.session.get("access_token", ""))

    @property
    def active_user_id(self) -> str:
        return self.session_mgr.user_id

    def is_uuid_user(self) -> bool:
        uid = self.active_user_id
        return len(uid) == 36 and uid.count("-") == 4

    def sync_user_token(self) -> None:
        if self.session_mgr.is_signed_in:
            self.session_mgr.refresh_if_needed()
            self.supabase.set_user_token(self.session_mgr.session.get("access_token", ""))

    def list_tasks(self) -> list[dict[str, Any]]:
        return self.local.list_tasks(self.active_user_id)

    def create_or_update_task(self, task: dict[str, Any]) -> dict[str, Any]:
        payload = dict(task)
        payload.setdefault("user_id", self.active_user_id)
        saved = self.local.upsert_task(payload)
        if self.is_uuid_user():
            self.supabase.safe_upsert("tasks", saved)
        return saved

    def list_modes(self) -> list[dict[str, Any]]:
        return self.local.list_modes()

    def get_active_mode(self) -> Optional[dict[str, Any]]:
        for mode in self.local.list_modes():
            if mode.get("is_active"):
                return mode
        return None

    def save_mode(self, mode: dict[str, Any]) -> dict[str, Any]:
        saved = self.local.save_mode(mode)
        if self.is_uuid_user():
            row = {
                "id": saved["id"],
                "user_id": self.active_user_id,
                "name": saved["name"],
                "theme": saved["theme"],
                "dnd": saved["dnd"],
                "playlist_url": saved.get("playlist_url"),
                "allowed_notifications": saved.get("allowed_notifications", []),
                "is_active": saved["is_active"],
            }
            self.supabase.safe_upsert("modes", row)
        return saved

    def activate_mode(self, mode_id_or_name: str) -> Optional[dict[str, Any]]:
        mode = self.local.activate_mode(mode_id_or_name)
        if mode and self.is_uuid_user():
            self.supabase.safe_upsert(
                "modes",
                {
                    "id": mode["id"],
                    "user_id": self.active_user_id,
                    "name": mode["name"],
                    "theme": mode["theme"],
                    "dnd": mode["dnd"],
                    "playlist_url": mode.get("playlist_url"),
                    "allowed_notifications": mode.get("allowed_notifications", []),
                    "is_active": True,
                },
            )
        return mode

    def create_approval(self, action_type: str, payload: dict[str, Any], user_id: Optional[str] = None) -> dict[str, Any]:
        uid = user_id or self.active_user_id
        rec = self.local.create_approval(uid, action_type, payload)
        if len(uid) == 36 and uid.count("-") == 4:
            self.supabase.safe_upsert(
                "approvals",
                {
                    "id": rec["id"],
                    "user_id": uid,
                    "action_type": rec["action_type"],
                    "payload": rec["payload"],
                    "status": rec["status"],
                    "expires_at": rec["expires_at"],
                },
            )
        return rec

    def list_approvals(self, status_filter: Optional[str] = None) -> list[dict[str, Any]]:
        return self.local.list_approvals(status_filter)

    def get_approval(self, approval_id: str) -> Optional[dict[str, Any]]:
        return self.local.get_approval(approval_id)

    def decide_approval(self, approval_id: str, decision: str) -> Optional[dict[str, Any]]:
        rec = self.local.decide_approval(approval_id, decision)
        if rec and not rec.get("_conflict") and self.is_uuid_user():
            self.supabase.safe_upsert(
                "approvals",
                {
                    "id": rec["id"],
                    "user_id": self.active_user_id,
                    "action_type": rec["action_type"],
                    "payload": rec["payload"],
                    "status": rec["status"],
                    "decided_at": rec["decided_at"],
                    "expires_at": rec["expires_at"],
                },
            )
        return rec

    def create_job(self, kind: str, job_input: dict[str, Any], user_id: Optional[str] = None) -> dict[str, Any]:
        uid = user_id or self.active_user_id
        job = self.local.create_job(uid, kind, job_input)
        if len(uid) == 36 and uid.count("-") == 4:
            self.supabase.safe_upsert(
                "jobs",
                {
                    "id": job["id"],
                    "user_id": uid,
                    "kind": job["kind"],
                    "input": job["input"],
                    "status": job["status"],
                },
            )
        return job

    def update_job(self, job_id: str, **kwargs: Any) -> Optional[dict[str, Any]]:
        job = self.local.update_job(job_id, **kwargs)
        if job and self.is_uuid_user():
            self.supabase.safe_upsert(
                "jobs",
                {
                    "id": job["id"],
                    "user_id": self.active_user_id,
                    "kind": job["kind"],
                    "input": job["input"],
                    "status": job["status"],
                    "result": job.get("result"),
                    "error": job.get("error"),
                    "finished_at": job.get("finished_at"),
                },
            )
        return job

    def get_job(self, job_id: str) -> Optional[dict[str, Any]]:
        return self.local.get_job(job_id)

    def list_jobs(self) -> list[dict[str, Any]]:
        return self.local.list_jobs()

    def add_summary(self, origin: str, short_text: str, summary_date: Optional[str] = None) -> dict[str, Any]:
        day = summary_date or datetime.now(timezone.utc).date().isoformat()
        rec = self.local.add_summary(self.active_user_id, origin, day, short_text)
        if self.is_uuid_user():
            self.supabase.safe_upsert("summaries", rec)
        return rec

    def list_summaries(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.local.list_summaries(limit=limit)

    def add_notification(self, title: str, body: str, level: str = "normal") -> dict[str, Any]:
        rec = self.local.add_notification(self.active_user_id, title, body, level)
        if self.is_uuid_user():
            self.supabase.safe_upsert("notifications", rec)
        return rec

    def list_notifications(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.local.list_notifications(limit=limit)

    def log_command(self, command: str, result: str, user_id: Optional[str] = None) -> None:
        uid = user_id or self.active_user_id
        self.local.log_command(uid, command, result)
        if len(uid) == 36 and uid.count("-") == 4:
            self.supabase.safe_insert(
                "command_log",
                {
                    "user_id": uid,
                    "command": command,
                    "result": result,
                },
            )

    def list_command_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.local.list_command_logs(limit=limit)

    def add_chat_message(self, role: str, content: str) -> None:
        self.local.add_chat_message(self.active_user_id, role, content)

    def list_chat_messages(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.local.list_chat_messages(limit=limit)

    def pull_remote_tasks_to_local(self) -> int:
        """Pull remote tasks & phase-1 nova_tasks into local cache if signed in."""
        if not self.is_uuid_user():
            return 0
        count = 0
        for row in self.supabase.safe_select("tasks", user_id=self.active_user_id):
            self.local.upsert_task(row)
            count += 1
        for row in self.supabase.safe_select("nova_tasks", limit=50):
            if row.get("owner_id") == self.active_user_id:
                self.local.upsert_task(
                    {
                        "id": row["id"],
                        "user_id": self.active_user_id,
                        "title": row["title"],
                        "category": "project",
                        "origin": "manual",
                        "deadline": row.get("due_at"),
                        "status": "selesai" if row.get("completed") else "baru",
                        "dedupe_key": f"phase1:{row['id']}",
                    }
                )
                count += 1
        return count
