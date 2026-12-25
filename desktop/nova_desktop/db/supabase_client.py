"""Supabase REST/RPC client wrapper for Nova Desktop."""

from __future__ import annotations

import logging
from typing import Any, Optional

from supabase import Client, create_client

from ..config import NovaSettings, get_settings

logger = logging.getLogger(__name__)


class SupabaseGateway:
    """Thin wrapper around Supabase Python client with graceful offline degradation."""

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()
        self._client: Optional[Client] = None
        self._auth_token: str = ""

    def set_user_token(self, access_token: str) -> None:
        """Bind authenticated user JWT when service role key is not configured."""
        if access_token != self._auth_token:
            self._auth_token = access_token
            self._client = None

    @property
    def is_configured(self) -> bool:
        """Whether Supabase URL and either service role or publishable key are set."""
        url = self.settings.supabase_url.strip()
        key = (
            self.settings.get_secret("supabase_service_role_key")
            or self.settings.supabase_publishable_key.strip()
        )
        return bool(url.startswith("https://") and key)

    @property
    def has_service_role(self) -> bool:
        return bool(self.settings.get_secret("supabase_service_role_key"))

    def client(self) -> Optional[Client]:
        """Return configured Supabase Client or None when offline/unconfigured."""
        if not self.is_configured:
            return None
        if self._client is None:
            key = (
                self.settings.get_secret("supabase_service_role_key")
                or self.settings.supabase_publishable_key.strip()
            )
            client = create_client(self.settings.supabase_url.strip(), key)
            if not self.has_service_role and self._auth_token:
                try:
                    client.postgrest.auth(self._auth_token)
                except Exception:
                    pass
            self._client = client
        return self._client

    def desktop_tick(self, user_access_token: Optional[str] = None) -> int:
        """Call Phase-1 nova_desktop_tick() RPC as the signed-in user to keep heartbeat & process queue."""
        token = user_access_token or self._auth_token
        if not token or not self.settings.supabase_url:
            return 0
        try:
            temp = create_client(
                self.settings.supabase_url.strip(),
                self.settings.supabase_publishable_key.strip(),
            )
            temp.postgrest.auth(token)
            res = temp.rpc("nova_desktop_tick", {}).execute()
            return int(res.data or 0)
        except Exception as exc:
            logger.debug("nova_desktop_tick skipped: %s", exc)
            return 0

    def safe_upsert(self, table: str, row: dict[str, Any], on_conflict: str = "id") -> bool:
        """Upsert row to Supabase without breaking local workflow when offline."""
        c = self.client()
        if c is None:
            return False
        try:
            c.table(table).upsert(row, on_conflict=on_conflict).execute()
            return True
        except Exception as exc:
            logger.debug("Supabase upsert to %s failed: %s", table, exc)
            return False

    def safe_insert(self, table: str, row: dict[str, Any]) -> bool:
        c = self.client()
        if c is None:
            return False
        try:
            c.table(table).insert(row).execute()
            return True
        except Exception as exc:
            logger.debug("Supabase insert to %s failed: %s", table, exc)
            return False

    def safe_select(self, table: str, user_id: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
        c = self.client()
        if c is None:
            return []
        try:
            q = c.table(table).select("*").limit(limit)
            if user_id:
                col = "id" if table == "profiles" else "user_id"
                q = q.eq(col, user_id)
            return list(q.execute().data or [])
        except Exception as exc:
            logger.debug("Supabase select from %s failed: %s", table, exc)
            return []

    def check_connection(self) -> tuple[bool, str]:
        """Check whether Supabase endpoint is reachable and responsive."""
        c = self.client()
        if c is None:
            return False, "Belum dikonfigurasi"
        try:
            c.table("profiles").select("id").limit(1).execute()
            return True, "Terhubung"
        except Exception as exc:
            return False, f"Terputus ({type(exc).__name__})"
