"""Windows dark/light theme switcher via HKCU Personalize registry keys."""

from __future__ import annotations

import ctypes
import sys

if sys.platform == "win32":
    import winreg
else:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
HWND_BROADCAST = 0xFFFF
WM_SETTINGCHANGE = 0x001A
SMTO_ABORTIFHUNG = 0x0002


def get_windows_theme() -> str:
    """Return 'light' or 'dark' based on current Windows AppsUseLightTheme."""
    if winreg is None:
        return "dark"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PERSONALIZE_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if int(val) == 1 else "dark"
    except OSError:
        return "dark"


def set_windows_theme(theme: str) -> tuple[bool, str]:
    """Apply 'dark' or 'light' theme to Windows Apps and System UI."""
    normalized = theme.lower().strip()
    if normalized not in ("dark", "light"):
        return False, "Tema harus 'dark' atau 'light'."
    if winreg is None:
        return False, "Pengaturan tema Windows hanya berjalan di Windows."

    value = 1 if normalized == "light" else 0
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, PERSONALIZE_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, value)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, value)
        try:
            ctypes.windll.user32.SendMessageTimeoutW(
                HWND_BROADCAST,
                WM_SETTINGCHANGE,
                0,
                "ImmersiveColorSet",
                SMTO_ABORTIFHUNG,
                1000,
                None,
            )
        except Exception:
            pass
        return True, f"Tema Windows diubah ke {normalized}."
    except OSError as exc:
        return False, f"Gagal mengubah tema Windows: {exc}"
