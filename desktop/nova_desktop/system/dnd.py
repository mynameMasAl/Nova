"""Windows Focus Assist / Quiet Hours & Startup registration helpers."""

from __future__ import annotations

import sys
from pathlib import Path

if sys.platform == "win32":
    import winreg
else:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

QUIET_HOURS_KEY = r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME = "NovaDesktopAssistant"


def set_focus_assist(enabled: bool) -> tuple[bool, str]:
    """Toggle Windows toast/quiet mode preference cleanly for current user."""
    if winreg is None:
        return False, "Focus Assist hanya berjalan di Windows."
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, QUIET_HOURS_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            # NOC_GLOBAL_SETTING_TOASTS_ENABLED: 0 suppresses distracting banners, 1 enables
            winreg.SetValueEx(
                key,
                "NOC_GLOBAL_SETTING_TOASTS_ENABLED",
                0,
                winreg.REG_DWORD,
                0 if enabled else 1,
            )
            winreg.SetValueEx(
                key,
                "NOC_GLOBAL_SETTING_ALLOW_CRITICAL_TOASTS_ABOVE_LOCK",
                0,
                winreg.REG_DWORD,
                1,
            )
        return True, "Jangan Ganggu aktif." if enabled else "Jangan Ganggu dimatikan."
    except OSError as exc:
        return False, f"Tidak dapat mengubah Focus Assist: {exc}"


def get_windows_autostart() -> bool:
    """Return True if Nova is registered to launch at Windows sign-in."""
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, STARTUP_VALUE_NAME)
            return True
    except OSError:
        return False


def set_windows_autostart(enabled: bool, python_exe: Path, script_path: Path) -> tuple[bool, str]:
    """Register or unregister Nova Desktop in HKCU Run key."""
    if winreg is None:
        return False, "Mulai otomatis hanya tersedia di Windows."
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                pythonw = python_exe.with_name("pythonw.exe")
                exe = pythonw if pythonw.exists() else python_exe
                cmd = f'"{exe}" "{script_path}"'
                winreg.SetValueEx(key, STARTUP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
                return True, "Nova diatur untuk berjalan otomatis saat Windows menyala."
            try:
                winreg.DeleteValue(key, STARTUP_VALUE_NAME)
            except FileNotFoundError:
                pass
            return True, "Mulai otomatis dimatikan."
    except OSError as exc:
        return False, f"Gagal mengubah pengaturan mulai otomatis: {exc}"
