"""Hard approval gate blocking sensitive/destructive actions outside LLM control."""

from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Awaitable, Optional

from ..db.repositories import NovaRepository

mobile_job = ContextVar("mobile_job", default="")


class ToolRisk(str, Enum):
    READ = "read"
    LIGHT_WRITE = "light_write"
    SENSITIVE_WRITE = "sensitive_write"
    DESTRUCTIVE = "destructive"


class ApprovalRequiredError(RuntimeError):
    """Raised when a tool requires explicit human approval before execution."""

    def __init__(self, approval: dict[str, Any]) -> None:
        self.approval = approval
        super().__init__(f"Menunggu persetujuan untuk {approval.get('action_type')}")


class ApprovalGate:
    """Enforces explicit user approval for calendar, file, script, and outbound message actions."""

    def __init__(
        self,
        repo: NovaRepository,
        on_new_approval: Optional[Callable[[dict[str, Any]], Awaitable[None]]] = None,
    ) -> None:
        self.repo = repo
        self.on_new_approval = on_new_approval

    @staticmethod
    def requires_approval(risk: ToolRisk) -> bool:
        return risk in (ToolRisk.SENSITIVE_WRITE, ToolRisk.DESTRUCTIVE)

    async def request_approval(
        self,
        *,
        user_id: str,
        action_type: str,
        summary: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Create a 1-hour expiring pending approval record and notify clients."""
        payload = {
            "summary": summary,
            "tool_name": tool_name,
            "arguments": arguments,
        }
        if mobile_job.get():
            payload.update(mobile_job=mobile_job.get(), source="Nova Live · HP")
        rec = self.repo.create_approval(action_type, payload, user_id=user_id)
        self.repo.add_notification(
            title="Persetujuan diperlukan",
            body=summary,
            level="urgent",
        )
        if self.on_new_approval is not None:
            try:
                await self.on_new_approval(rec)
            except Exception:
                pass
        return rec

    def verify_approved(self, approval_id: str) -> tuple[bool, Optional[dict[str, Any]], str]:
        """Verify an approval exists, is approved, and has not expired."""
        rec = self.repo.get_approval(approval_id)
        if not rec:
            return False, None, "Permintaan persetujuan tidak ditemukan."
        if rec["status"] == "expired":
            return False, rec, "Permintaan persetujuan sudah kedaluwarsa (melebihi 1 jam)."
        expires_at = datetime.fromisoformat(rec["expires_at"].replace("Z", "+00:00"))
        if expires_at < datetime.now(timezone.utc):
            self.repo.local.expire_stale_approvals()
            return False, rec, "Permintaan persetujuan sudah kedaluwarsa (melebihi 1 jam)."
        if rec["status"] != "approved":
            return False, rec, f"Status persetujuan adalah '{rec['status']}', aksi diblokir."
        return True, rec, "Disetujui."
