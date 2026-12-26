"""Desktop permission store: the source of truth for Nova's capability grants.

OS-level permissions (Windows microphone privacy, UAC consent) can only be granted
or answered by Alvin himself; Nova never clicks UAC prompts or changes OS privacy
settings silently. This store only records in-app grants that Alvin approves via
the Nova Pill / Settings (all three default to on in full desktop mode and can
be revoked at any time).
"""

from __future__ import annotations

import subprocess
import sys

from ..db.local_store import LocalStore

PERMISSION_KINDS = ("microphone", "screen_capture", "input_control")
DEFAULT_PERMISSIONS: dict[str, bool] = {
    "microphone": True,
    "screen_capture": True,
    "input_control": True,
}


class PermissionStore:
    """Persist per-kind permission grants in local prefs (desktop is source of truth)."""

    def __init__(self, local: LocalStore) -> None:
        self.local = local

    @staticmethod
    def _key(kind: str) -> str:
        return f"perm_{kind}"

    def is_granted(self, kind: str) -> bool:
        return bool(self.local.get_pref(self._key(kind), DEFAULT_PERMISSIONS.get(kind, False)))

    def grant(self, kind: str) -> None:
        self.local.set_pref(self._key(kind), True)

    def revoke(self, kind: str) -> None:
        self.local.set_pref(self._key(kind), False)

    def set(self, kind: str, granted: bool) -> None:
        self.local.set_pref(self._key(kind), bool(granted))

    def snapshot(self) -> dict[str, bool]:
        return {kind: self.is_granted(kind) for kind in PERMISSION_KINDS}


def open_windows_privacy_page(page: str = "microphone") -> bool:
    """Open a Windows privacy settings page so Alvin can grant/revoke OS permission himself."""
    if sys.platform != "win32":
        return False
    uri = "ms-settings:privacy-microphone" if page == "microphone" else "ms-settings:privacy"
    try:
        subprocess.Popen(["cmd", "/c", "start", "", uri], creationflags=0x08000000)
        return True
    except Exception:
        return False
