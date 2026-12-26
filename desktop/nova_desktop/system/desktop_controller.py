"""Nova's own desktop cursor & controller: live screen view and full input control.

This module is Qt-free and works directly with Win32 input APIs through ctypes,
so the agent tools, FastAPI endpoints, and the Qt overlay all share one engine.
Safety rules:
- Every action is blocked while `ScreenControllerState.stop_event` is set.
- Actions are blocked when the foreground window looks sensitive (banking,
  password manager, OTP, PIN, etc.).
- All real input is skipped when `DesktopController(dry_run=True)` (tests).
"""

from __future__ import annotations

import ctypes
import io
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import mss
from PIL import Image

SENSITIVE_WINDOW_RE = re.compile(
    r"(1password|bitwarden|keepass|lastpass|password|kata sandi|"
    r"\bbca\b|\bmandiri\b|\bbri\b|\bbni\b|\bgopay\b|\bovo\b|\bdana\b|\bshope ?pay\b|"
    r"\bpin\b|\botp\b|\b2fa\b|\bpasscode\b)",
    re.IGNORECASE,
)

IS_WINDOWS = sys.platform == "win32"

# ---------------------------------------------------------------------------
# Win32 bindings (lazy-safe: None on non-Windows)
# ---------------------------------------------------------------------------
_user32 = None
_kernel32 = None
_wintypes = None
_KEYBDINPUT = _MOUSEINPUT = _INPUTUNION = _INPUT = None
_WNDENUMPROC = None

if IS_WINDOWS:  # pragma: no branch
    from ctypes import wintypes as _wt

    _wintypes = _wt
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _user32.GetForegroundWindow.restype = _wt.HWND
    _user32.GetWindowTextLengthW.argtypes = [_wt.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [_wt.HWND, _wt.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.IsWindowVisible.argtypes = [_wt.HWND]
    _user32.IsWindowVisible.restype = _wt.BOOL
    _user32.IsIconic.argtypes = [_wt.HWND]
    _user32.IsIconic.restype = _wt.BOOL
    _user32.ShowWindow.argtypes = [_wt.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = _wt.BOOL
    _user32.SetForegroundWindow.argtypes = [_wt.HWND]
    _user32.SetForegroundWindow.restype = _wt.BOOL
    _user32.BringWindowToTop.argtypes = [_wt.HWND]
    _user32.BringWindowToTop.restype = _wt.BOOL
    _user32.GetWindowRect.argtypes = [_wt.HWND, ctypes.POINTER(_wt.RECT)]
    _user32.GetWindowRect.restype = _wt.BOOL
    _user32.GetWindowThreadProcessId.argtypes = [_wt.HWND, ctypes.POINTER(_wt.DWORD)]
    _user32.GetWindowThreadProcessId.restype = _wt.DWORD
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(_wt.POINT)]
    _user32.GetCursorPos.restype = _wt.BOOL
    _user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    _user32.SetCursorPos.restype = _wt.BOOL
    _user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    _user32.GetSystemMetrics.restype = ctypes.c_int
    _user32.mouse_event.argtypes = [_wt.DWORD, _wt.DWORD, _wt.DWORD, _wt.DWORD, ctypes.c_size_t]
    _user32.mouse_event.restype = None
    _user32.keybd_event.argtypes = [_wt.BYTE, _wt.BYTE, _wt.DWORD, ctypes.c_size_t]
    _user32.keybd_event.restype = None
    _user32.VkKeyScanW.argtypes = [_wt.WCHAR]
    _user32.VkKeyScanW.restype = ctypes.c_short
    _WNDENUMPROC = ctypes.WINFUNCTYPE(_wt.BOOL, _wt.HWND, _wt.LPARAM)
    _user32.EnumWindows.argtypes = [_WNDENUMPROC, _wt.LPARAM]
    _user32.EnumWindows.restype = _wt.BOOL
    _user32.PostMessageW.argtypes = [_wt.HWND, _wt.UINT, _wt.WPARAM, _wt.LPARAM]
    _user32.PostMessageW.restype = _wt.BOOL
    _user32.GetClassNameW.argtypes = [_wt.HWND, _wt.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.SetWindowDisplayAffinity.argtypes = [_wt.HWND, _wt.DWORD]
    _user32.SetWindowDisplayAffinity.restype = _wt.BOOL
    _kernel32.OpenProcess.argtypes = [_wt.DWORD, _wt.BOOL, _wt.DWORD]
    _kernel32.OpenProcess.restype = _wt.HANDLE
    _kernel32.CloseHandle.argtypes = [_wt.HANDLE]
    _kernel32.CloseHandle.restype = _wt.BOOL
    if hasattr(_kernel32, "QueryFullProcessImageNameW"):
        _kernel32.QueryFullProcessImageNameW.argtypes = [
            _wt.HANDLE,
            _wt.DWORD,
            _wt.LPWSTR,
            ctypes.POINTER(_wt.DWORD),
        ]
        _kernel32.QueryFullProcessImageNameW.restype = _wt.BOOL
    if hasattr(_user32, "OpenInputDesktop"):
        _user32.OpenInputDesktop.argtypes = [_wt.DWORD, _wt.BOOL, _wt.DWORD]
        _user32.OpenInputDesktop.restype = _wt.HANDLE
        _user32.CloseDesktop.argtypes = [_wt.HANDLE]
        _user32.CloseDesktop.restype = _wt.BOOL

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", _wt.WORD),
            ("wScan", _wt.WORD),
            ("dwFlags", _wt.DWORD),
            ("time", _wt.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", _wt.LONG),
            ("dy", _wt.LONG),
            ("mouseData", _wt.DWORD),
            ("dwFlags", _wt.DWORD),
            ("time", _wt.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("padding", ctypes.c_byte * 32)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", _wt.DWORD), ("u", _INPUTUNION)]

    _user32.SendInput.argtypes = [_wt.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    _user32.SendInput.restype = _wt.UINT


# ---------------------------------------------------------------------------
# Low-level input helpers
# ---------------------------------------------------------------------------
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800

VK_RETURN = 0x0D
VK_MENU = 0x12

KEY_NAME_TO_VK: dict[str, int] = {
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "insert": 0x2D, "ins": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "prior": 0x21, "pagedown": 0x22, "next": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "win": 0x5B, "lwin": 0x5B, "rwin": 0x5C, "cmd": 0x5B, "super": 0x5B,
    "alt": 0x12, "menu": 0x12, "altgr": 0xA5,
    "ctrl": 0x11, "control": 0x11, "shift": 0x10,
    "capslock": 0x14, "printscreen": 0x2C, "prtsc": 0x2C,
    "pause": 0x13, "play": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1,
    "volumeup": 0xAF, "volumedown": 0xAE, "volumemute": 0xAD,
    "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE,
    "slash": 0xBF, "backslash": 0xDC, "semicolon": 0xBA, "quote": 0xDE,
    "bracketleft": 0xDB, "bracketright": 0xDD, "backtick": 0xC0,
}
for _i in range(1, 13):
    KEY_NAME_TO_VK[f"f{_i}"] = 0x6F + _i  # F1=0x70 .. F12=0x7B
for _ch in "abcdefghijklmnopqrstuvwxyz":
    KEY_NAME_TO_VK[_ch] = ord(_ch.upper())
for _d in "0123456789":
    KEY_NAME_TO_VK[_d] = ord(_d)


def vk_for_key(name: str) -> int:
    """Resolve a key name ("ctrl", "s", "f5", "enter", "+") to a Windows VK code."""
    key = name.strip().lower()
    if not key:
        raise ValueError("Nama tombol kosong.")
    if key in KEY_NAME_TO_VK:
        return KEY_NAME_TO_VK[key]
    if len(key) == 1:
        ch = key.upper()
        if "A" <= ch <= "Z" or "0" <= ch <= "9":
            return ord(ch)
        if IS_WINDOWS and _user32 is not None:
            res = int(_user32.VkKeyScanW(key))
            if res != -1:
                return res & 0xFF
        raise ValueError(f"Tombol '{name}' tidak dikenali.")
    raise ValueError(f"Tombol '{name}' tidak dikenali.")


def parse_key_combo(combo: str) -> list[int]:
    """Parse 'ctrl+shift+s' / 'alt+f4' / 'enter' into an ordered list of VK codes.

    A literal '+' key is expressed as 'plus' (e.g. 'ctrl+plus') so the separator
    stays unambiguous.
    """
    parts = [p.strip() for p in combo.replace(" ", "").split("+")]
    if not parts or any(not p for p in parts):
        raise ValueError(f"Kombinasi tombol tidak valid: '{combo}'.")
    if len(parts) > 4:
        raise ValueError("Maksimal 4 tombol dalam satu kombinasi.")
    return [vk_for_key(p) for p in parts]


def _sleep_cancellable(seconds: float, stop_event: Optional[threading.Event]) -> bool:
    """Sleep in tiny slices; return False if emergency stop fired."""
    if seconds <= 0:
        return not (stop_event is not None and stop_event.is_set())
    deadline = time.monotonic() + seconds
    while True:
        if stop_event is not None and stop_event.is_set():
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        time.sleep(min(0.012, remaining))


def get_foreground_window_title() -> str:
    """Return active Windows foreground window title ('' on other platforms)."""
    if not IS_WINDOWS or _user32 is None:
        return ""
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = int(_user32.GetWindowTextLengthW(hwnd))
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def primary_screen_size() -> tuple[int, int]:
    """Primary monitor size in pixels."""
    if IS_WINDOWS and _user32 is not None:
        w = int(_user32.GetSystemMetrics(0))
        h = int(_user32.GetSystemMetrics(1))
        if w > 0 and h > 0:
            return w, h
    return 1920, 1080


def virtual_screen_rect() -> tuple[int, int, int, int]:
    """Virtual desktop bounding box (x, y, width, height) across all monitors."""
    if IS_WINDOWS and _user32 is not None:
        x = int(_user32.GetSystemMetrics(76))
        y = int(_user32.GetSystemMetrics(77))
        w = int(_user32.GetSystemMetrics(78))
        h = int(_user32.GetSystemMetrics(79))
        if w > 0 and h > 0:
            return x, y, w, h
    w, h = primary_screen_size()
    return 0, 0, w, h


_DPI_AWARENESS_SET = False


def set_dpi_awareness() -> bool:
    """Mark this process per-monitor DPI aware so normalized coords map to real pixels."""
    global _DPI_AWARENESS_SET
    if not IS_WINDOWS or _user32 is None or _DPI_AWARENESS_SET:
        return False
    _DPI_AWARENESS_SET = True
    try:
        if hasattr(_user32, "SetProcessDpiAwarenessContext"):
            _user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            _user32.SetProcessDpiAwarenessContext.restype = _wt.BOOL
            if _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
                return True
    except Exception:
        pass
    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        return True
    except Exception:
        pass
    try:
        _user32.SetProcessDPIAware()
        return True
    except Exception:
        return False


def exclude_hwnd_from_capture(hwnd: int) -> bool:
    """Exclude Nova's own overlay/Pill/Live View window from screen captures (WDA_EXCLUDEFROMCAPTURE)."""
    if not (IS_WINDOWS and _user32 is not None and hwnd):
        return False
    try:
        return bool(_user32.SetWindowDisplayAffinity(int(hwnd), 0x11))
    except Exception:
        return False


def is_uac_prompt_active() -> bool:
    """Best-effort detection of a Windows UAC consent prompt / secure desktop.

    Nova never answers UAC: when detected it must pause and tell Alvin to decide on the laptop.
    """
    if not (IS_WINDOWS and _user32 is not None):
        return False
    try:
        title = get_foreground_window_title().lower()
        if any(
            token in title
            for token in ("user account control", "kontrol akun pengguna", "windows security", "windows keamanan")
        ):
            return True
        if hasattr(_user32, "OpenInputDesktop"):
            # DESKTOP_SWITCHDESKTOP (0x0100): fails when the secure desktop (UAC/lock) is active.
            hdesk = _user32.OpenInputDesktop(0, False, 0x0100)
            if not hdesk:
                return True
            _user32.CloseDesktop(hdesk)
        return False
    except Exception:
        return False


def get_cursor_pos() -> tuple[int, int]:
    """Current real mouse cursor position in global screen pixels."""
    if IS_WINDOWS and _user32 is not None and _wintypes is not None:
        pt = _wintypes.POINT()
        if _user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    return 0, 0


def set_cursor_pos(x: int, y: int) -> None:
    if IS_WINDOWS and _user32 is not None:
        _user32.SetCursorPos(int(x), int(y))


def glide_cursor(
    x: int,
    y: int,
    *,
    duration_ms: int = 220,
    stop_event: Optional[threading.Event] = None,
    on_step: Optional[Callable[[int, int], None]] = None,
) -> tuple[int, int]:
    """Smoothly move the real cursor to (x, y). Returns the final position."""
    start_x, start_y = get_cursor_pos()
    if duration_ms <= 0:
        set_cursor_pos(x, y)
        if on_step:
            on_step(int(x), int(y))
        return int(x), int(y)
    steps = max(4, min(40, int(duration_ms / 16)))
    for i in range(1, steps + 1):
        if stop_event is not None and stop_event.is_set():
            return get_cursor_pos()
        t = i / steps
        eased = 1.0 - (1.0 - t) ** 3
        cx = int(round(start_x + (x - start_x) * eased))
        cy = int(round(start_y + (y - start_y) * eased))
        set_cursor_pos(cx, cy)
        if on_step:
            try:
                on_step(cx, cy)
            except Exception:
                pass
        if not _sleep_cancellable(duration_ms / 1000.0 / steps, stop_event):
            return get_cursor_pos()
    return get_cursor_pos()


def click_mouse(button: str = "left", double: bool = False, stop_event: Optional[threading.Event] = None) -> None:
    """Click at the current cursor position."""
    if not IS_WINDOWS or _user32 is None:
        return
    b = button.lower()
    if b == "right":
        down, up = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
    elif b == "middle":
        down, up = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
    else:
        down, up = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
    clicks = 2 if double else 1
    for i in range(clicks):
        _user32.mouse_event(down, 0, 0, 0, 0)
        _sleep_cancellable(0.02, stop_event)
        _user32.mouse_event(up, 0, 0, 0, 0)
        if i + 1 < clicks:
            _sleep_cancellable(0.08, stop_event)


def mouse_button(button: str = "left", down: bool = True) -> None:
    if not IS_WINDOWS or _user32 is None:
        return
    b = button.lower()
    if b == "right":
        flag = MOUSEEVENTF_RIGHTDOWN if down else MOUSEEVENTF_RIGHTUP
    elif b == "middle":
        flag = MOUSEEVENTF_MIDDLEDOWN if down else MOUSEEVENTF_MIDDLEUP
    else:
        flag = MOUSEEVENTF_LEFTDOWN if down else MOUSEEVENTF_LEFTUP
    _user32.mouse_event(flag, 0, 0, 0, 0)


def scroll_wheel(clicks: int) -> None:
    """Scroll the mouse wheel; positive scrolls up, negative scrolls down."""
    if not IS_WINDOWS or _user32 is None:
        return
    _user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(clicks) * 120, 0)


def press_key_combo(combo: str, stop_event: Optional[threading.Event] = None) -> list[str]:
    """Press and release a key combination via Win32 keybd_event."""
    vks = parse_key_combo(combo)
    if not IS_WINDOWS or _user32 is None:
        return [hex(v) for v in vks]
    for vk in vks:
        _user32.keybd_event(vk, 0, 0, 0)
        if not _sleep_cancellable(0.018, stop_event):
            break
    for vk in reversed(vks):
        _user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        _sleep_cancellable(0.012, stop_event)
    return [hex(v) for v in vks]


def _send_unicode_unit(unit: int) -> bool:
    if not (IS_WINDOWS and _user32 is not None and _INPUT is not None):
        return False
    down = _INPUT(type=INPUT_KEYBOARD)
    down.u.ki = _KEYBDINPUT(0, unit, KEYEVENTF_UNICODE, 0, 0)
    up = _INPUT(type=INPUT_KEYBOARD)
    up.u.ki = _KEYBDINPUT(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
    arr = (_INPUT * 2)(down, up)
    sent = int(_user32.SendInput(2, arr, ctypes.sizeof(_INPUT)))
    return sent > 0


def type_unicode_text(text: str, stop_event: Optional[threading.Event] = None, *, max_chars: int = 6000) -> int:
    """Type arbitrary Unicode text into the focused window. Returns chars typed."""
    if not text:
        return 0
    clean = text[:max_chars]
    typed = 0
    if not IS_WINDOWS or _user32 is None:
        return 0
    raw = clean.encode("utf-16-le", errors="ignore")
    for i in range(0, len(raw), 2):
        if stop_event is not None and stop_event.is_set():
            break
        unit = int.from_bytes(raw[i : i + 2], "little")
        if unit == 0x0A:  # newline -> Enter
            _user32.keybd_event(VK_RETURN, 0, 0, 0)
            _user32.keybd_event(VK_RETURN, 0, KEYEVENTF_KEYUP, 0)
        elif unit == 0x0D:
            continue
        else:
            _send_unicode_unit(unit)
        typed += 1
        if typed % 12 == 0:
            time.sleep(0.004)
    return typed


def list_windows(visible_only: bool = True, limit: int = 80) -> list[dict[str, Any]]:
    """Enumerate top-level windows in z-order (frontmost first)."""
    if not (IS_WINDOWS and _user32 is not None and _WNDENUMPROC is not None and _wintypes is not None):
        return []
    results: list[dict[str, Any]] = []

    @_WNDENUMPROC
    def _cb(hwnd, _lparam):
        try:
            if visible_only and not _user32.IsWindowVisible(hwnd):
                return True
            length = int(_user32.GetWindowTextLengthW(hwnd))
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title:
                return True
            minimized = bool(_user32.IsIconic(hwnd))
            rect = _wintypes.RECT()
            if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                if not minimized:
                    return True
                w, h = 0, 0
            else:
                w = int(rect.right - rect.left)
                h = int(rect.bottom - rect.top)
                if not minimized and (w < 80 or h < 40):
                    return True
            pid = _wintypes.DWORD(0)
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            results.append(
                {
                    "title": title[:160],
                    "hwnd": int(hwnd),
                    "pid": int(pid.value),
                    "rect": [int(rect.left), int(rect.top), w, h],
                    "minimized": minimized,
                }
            )
        except Exception:
            pass
        return len(results) < limit

    try:
        _user32.EnumWindows(_cb, 0)
    except Exception:
        pass
    return results


def find_window(title_substring: str) -> Optional[dict[str, Any]]:
    """Find a visible window whose title contains ``title_substring`` (case-insensitive)."""
    needle = title_substring.strip().lower()
    if not needle:
        return None
    windows = list_windows(visible_only=True)
    for w in windows:
        if w["title"].lower() == needle:
            return w
    for w in windows:
        if needle in w["title"].lower():
            return w
    return None


def focus_window(title_substring: str) -> Optional[dict[str, Any]]:
    """Bring the matching window to the foreground."""
    target = find_window(title_substring)
    if target is None:
        return None
    if not (IS_WINDOWS and _user32 is not None):
        return target
    hwnd = target["hwnd"]
    try:
        if target.get("minimized"):
            _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        else:
            _user32.ShowWindow(hwnd, 5)  # SW_SHOW
        # Tap Alt to release the Windows foreground lock, then focus.
        _user32.keybd_event(VK_MENU, 0, 0, 0)
        _user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    return target


OPEN_APP_ALIASES: dict[str, str] = {
    "file explorer": "explorer",
    "explorer": "explorer",
    "windows explorer": "explorer",
    "berkas penjelajah": "explorer",
    "penjelajah berkas": "explorer",
    "file manager": "explorer",
    "file eksplorer": "explorer",
    "eksplorer": "explorer",
    "windows eksplorer": "explorer",
    "kalkulator": "calc",
    "calculator": "calc",
    "catatan": "notepad",
    "notepad": "notepad",
    "pengaturan": "ms-settings:",
    "settings": "ms-settings:",
    "command prompt": "cmd",
    "terminal": "wt",
    "windows terminal": "wt",
    "task manager": "taskmgr",
    "paint": "mspaint",
    "kamera": "microsoft.windows.camera:",
    "camera": "microsoft.windows.camera:",
    "google chrome": "chrome",
    "chrome": "chrome",
    "microsoft edge": "msedge",
    "edge": "msedge",
    "firefox": "firefox",
    "spotify": "spotify",
    "whatsapp": "whatsapp:",
    "whatsapp desktop": "whatsapp:",
    "whatapp": "whatsapp:",
    "watsap": "whatsapp:",
    "wa": "whatsapp:",
    "vs code": "code",
    "vs kod": "code",
    "vscode": "code",
    "visual studio code": "code",
    "visual studio quad": "code",
    "visualan studio": "code",
    "visual studio": "code",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
}


import json
import re
import threading

_APP_CACHE_LOCK = threading.Lock()
_INSTALLED_APPS_CACHE: Optional[list[tuple[str, str]]] = None  # [(lower_name, app_id)]
_APP_CLEAN_RE = re.compile(r"[^a-z0-9]+")
_SKIP_APP_WORDS = ("uninstall", "uninstaller", "readme", "help", "documentation", "release notes", "license")


def _norm_app_key(name: str) -> str:
    return _APP_CLEAN_RE.sub("", name.lower()).strip()


def load_installed_apps(force: bool = False) -> list[tuple[str, str]]:
    """Index all installed Windows Start Menu / UWP apps (cached in memory)."""
    global _INSTALLED_APPS_CACHE
    with _APP_CACHE_LOCK:
        if _INSTALLED_APPS_CACHE is not None and not force:
            return _INSTALLED_APPS_CACHE
    apps: list[tuple[str, str]] = []
    if IS_WINDOWS:
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=0x08000000,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                raw = json.loads(proc.stdout)
                if isinstance(raw, dict):
                    raw = [raw]
                for item in raw:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("Name") or "").strip()
                    app_id = str(item.get("AppID") or "").strip()
                    low = name.lower()
                    if not name or not app_id or app_id.lower().startswith(("http://", "https://")):
                        continue
                    if any(w in low for w in _SKIP_APP_WORDS):
                        continue
                    apps.append((name, app_id))
        except Exception:
            pass
    with _APP_CACHE_LOCK:
        _INSTALLED_APPS_CACHE = apps
    return apps


def warm_installed_apps_cache() -> None:
    """Warm installed Windows app index asynchronously so voice opens are instant."""
    if not IS_WINDOWS:
        return
    threading.Thread(target=load_installed_apps, kwargs={"force": True}, name="nova-app-index", daemon=True).start()


def find_installed_app(query: str) -> Optional[tuple[str, str]]:
    """Return best-matching (display_name, AppID) for any installed Windows app."""
    low = " ".join(str(query or "").lower().split())
    if not low or len(low) < 2:
        return None
    q_norm = _norm_app_key(low)
    if not q_norm:
        return None
    apps = load_installed_apps()
    # 1. Exact lowercase match (prefer non-AutoGenerated AppIDs when duplicated).
    exact = [(n, aid) for n, aid in apps if n.lower() == low]
    if exact:
        exact.sort(key=lambda x: ("autogenerated" in x[1].lower(), len(x[1])))
        return exact[0]
    # 2. Exact alphanumeric match (handles "cap cut" -> "CapCut", "obs" -> prefix below).
    norm_exact = [(n, aid) for n, aid in apps if _norm_app_key(n) == q_norm]
    if norm_exact:
        norm_exact.sort(key=lambda x: ("autogenerated" in x[1].lower(), len(x[1])))
        return norm_exact[0]
    # 3. Prefix / whole-word match (min 3 chars to avoid false positives).
    if len(q_norm) >= 3:
        partial = [
            (n, aid)
            for n, aid in apps
            if n.lower().startswith(low) or _norm_app_key(n).startswith(q_norm)
        ]
        if partial:
            partial.sort(key=lambda x: (len(x[0]), "autogenerated" in x[1].lower()))
            return partial[0]
        contains = [
            (n, aid)
            for n, aid in apps
            if re.search(rf"\b{re.escape(low)}\b", n.lower())
        ]
        if contains:
            contains.sort(key=lambda x: (len(x[0]), "autogenerated" in x[1].lower()))
            return contains[0]
        # 4. Leading-token fallback for spoken suffixes ("blender 3D" -> "Blender 5.2").
        tokens = [t for t in re.findall(r"[a-z0-9]+", low) if len(t) >= 4 and t not in {"aplikasi", "program", "desktop", "windows", "microsoft", "studio", "player", "viewer", "file", "open", "buka"}]
        if len(low.split()) >= 2 and tokens:
            lead = tokens[0]
            lead_hits = [
                (n, aid)
                for n, aid in apps
                if re.search(rf"\b{re.escape(lead)}\b", n.lower())
            ]
            if lead_hits:
                lead_hits.sort(key=lambda x: (len(x[0]), "autogenerated" in x[1].lower()))
                return lead_hits[0]
    return None


_PROTECTED_PROCS = frozenset({
    "csrss", "wininit", "winlogon", "lsass", "services", "smss", "svchost",
    "dwm", "system", "idle", "csrss.exe", "wininit.exe", "winlogon.exe",
    "lsass.exe", "services.exe", "smss.exe", "svchost.exe", "dwm.exe",
})

_PROTECTED_WINDOW_CLASSES = frozenset({
    "progman", "workerw", "shell_traywnd", "shell_secondarytraywnd", "dv2controlhost",
})

_CLOSE_ALIAS_MAP: dict[str, tuple[str, ...]] = {
    "blender": ("blender",),
    "blender 3d": ("blender",),
    "chrome": ("chrome", "google chrome"),
    "google chrome": ("chrome", "google chrome"),
    "edge": ("msedge", "microsoft edge", "edge"),
    "microsoft edge": ("msedge", "microsoft edge", "edge"),
    "firefox": ("firefox", "mozilla firefox"),
    "brave": ("brave",),
    "opera": ("opera",),
    "vscode": ("code", "visual studio code"),
    "vs code": ("code", "visual studio code"),
    "visual studio code": ("code", "visual studio code"),
    "code": ("code", "visual studio code"),
    "visual studio": ("devenv", "visual studio"),
    "notepad": ("notepad",),
    "catatan": ("notepad",),
    "calculator": ("calculatorapp", "calc", "calculator", "kalkulator"),
    "kalkulator": ("calculatorapp", "calc", "calculator", "kalkulator"),
    "paint": ("mspaint", "paint"),
    "mspaint": ("mspaint", "paint"),
    "word": ("winword", "microsoft word", "word"),
    "microsoft word": ("winword", "microsoft word", "word"),
    "excel": ("excel", "microsoft excel"),
    "microsoft excel": ("excel", "microsoft excel"),
    "powerpoint": ("powerpnt", "powerpoint", "power point"),
    "ppt": ("powerpnt", "powerpoint"),
    "outlook": ("olk", "outlook"),
    "capcut": ("capcut",),
    "cct": ("capcut",),
    "photoshop": ("photoshop", "adobe photoshop"),
    "premiere": ("adobe premiere pro", "premiere"),
    "after effects": ("afterfx", "after effects"),
    "obs": ("obs64", "obs32", "obs studio", "obs"),
    "obs studio": ("obs64", "obs32", "obs studio", "obs"),
    "whatsapp": ("whatsapp",),
    "wa": ("whatsapp",),
    "telegram": ("telegram",),
    "discord": ("discord",),
    "spotify": ("spotify",),
    "zoom": ("zoom",),
    "slack": ("slack",),
    "notion": ("notion",),
    "figma": ("figma",),
    "canva": ("canva",),
    "vlc": ("vlc", "vlc media player"),
    "steam": ("steam",),
    "cmd": ("cmd", "command prompt"),
    "command prompt": ("cmd", "command prompt"),
    "powershell": ("powershell", "pwsh"),
    "terminal": ("windowsterminal", "terminal"),
    "windows terminal": ("windowsterminal", "terminal"),
    "task manager": ("taskmgr", "task manager"),
    "pengaturan": ("systemsettings", "settings", "pengaturan"),
    "settings": ("systemsettings", "settings"),
    "file explorer": ("explorer", "file explorer"),
    "explorer": ("explorer", "file explorer"),
    "android studio": ("studio64", "android studio"),
    "cursor": ("cursor",),
    "antigravity": ("antigravity",),
    "chatgpt": ("chatgpt",),
}

_CLOSE_NOISE_WORDS = frozenset({
    "aplikasi", "app", "apps", "program", "software", "jendela", "window", "windows",
    "ini", "itu", "tersebut", "yang", "sedang", "lagi", "terbuka", "buka", "aktif",
    "jalan", "berjalan", "di", "ke", "pada", "layar", "laptop", "desktop", "pc",
    "komputer", "saya", "aku", "ku", "nya", "dong", "ya", "yah", "deh", "sih",
    "aja", "saja", "sekarang", "now", "please", "tolong", "coba", "versi", "version",
})

_CLOSE_QUALIFIER_WORDS = frozenset({
    "3d", "2d", "browser", "editor", "video", "foto", "photo", "music", "musik",
    "player", "viewer", "lts", "pro", "plus", "free", "beta", "studio", "suite",
    "microsoft", "adobe", "google", "mozilla", "app",
})

_ACTIVE_CLOSE_TARGETS = frozenset({
    "jendela", "jendela ini", "jendela aktif", "aplikasi ini", "aplikasi aktif", "window",
})


def _get_process_stem(pid: int) -> str:
    """Return lowercased executable stem (e.g. 'blender') for a Win32 PID."""
    if not IS_WINDOWS or _kernel32 is None or pid <= 0:
        return ""
    if not hasattr(_kernel32, "QueryFullProcessImageNameW"):
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = _wintypes.DWORD(len(buf))
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).stem.lower()
    except Exception:
        pass
    finally:
        try:
            _kernel32.CloseHandle(handle)
        except Exception:
            pass
    return ""


def _get_window_class(hwnd: int) -> str:
    if not IS_WINDOWS or _user32 is None or hwnd <= 0:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(128)
        if _user32.GetClassNameW(_wt.HWND(hwnd), buf, len(buf)) > 0:
            return buf.value.strip().lower()
    except Exception:
        pass
    return ""


def _extract_close_terms(target: str) -> tuple[str, tuple[str, ...], list[str], bool]:
    """Return (normalized_core, alias_terms, fallback_tokens, is_active_only)."""
    raw_low = " ".join(re.sub(r"[,.!?;:\"'“”]+", " ", str(target or "").lower()).split())
    if raw_low in _ACTIVE_CLOSE_TARGETS:
        return raw_low, (raw_low,), [], True
    if raw_low in {"nova desktop", "nova"}:
        return raw_low, (), [], False

    # 1. Strip generic speech filler ("tutup aplikasi blender 3D ini yang terbuka" -> "blender 3d").
    raw_tokens = re.findall(r"[a-z0-9+.#-]+", raw_low)
    filtered = [t for t in raw_tokens if t not in _CLOSE_NOISE_WORDS]
    if not filtered:
        return "", (), [], False
    joined = " ".join(filtered)

    # 2. Check alias map before removing qualifiers ("visual studio code", "obs studio", "blender 3d").
    if joined in _CLOSE_ALIAS_MAP:
        return joined, _CLOSE_ALIAS_MAP[joined], [t for t in filtered if len(t) >= 3 and t not in _CLOSE_QUALIFIER_WORDS], False

    # 3. Strip descriptive qualifiers ("blender 3d" -> "blender", "capcut video editor" -> "capcut").
    core_tokens = [t for t in filtered if t not in _CLOSE_QUALIFIER_WORDS and not re.fullmatch(r"\d+(?:\.\d+)*", t)]
    core = " ".join(core_tokens) if core_tokens else joined
    if core in _CLOSE_ALIAS_MAP:
        return core, _CLOSE_ALIAS_MAP[core], [t for t in core_tokens if len(t) >= 3], False

    # 4. Also check contiguous bigrams/leading tokens against alias map ("google chrome browser").
    terms: list[str] = [joined]
    if core and core != joined:
        terms.append(core)
    for tok in core_tokens:
        if tok in _CLOSE_ALIAS_MAP:
            for a in _CLOSE_ALIAS_MAP[tok]:
                if a not in terms:
                    terms.append(a)
    fallback = [t for t in core_tokens if len(t) >= 3]
    if not fallback and filtered:
        fallback = [t for t in filtered if len(t) >= 3]
    return core, tuple(terms), fallback, False


def _select_close_candidates(
    target: str,
    windows: list[dict[str, Any]],
    *,
    my_pid: int = 0,
    ppid: int = 0,
    front_hwnd: int = 0,
    proc_lookup: Optional[Callable[[int], str]] = None,
    class_lookup: Optional[Callable[[int], str]] = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Select matching windows in priority order: exe stem > title phrase > exe token > title word."""
    core, terms, tokens, active_only = _extract_close_terms(target)
    if not core:
        return "", []
    get_proc = proc_lookup or _get_process_stem
    get_cls = class_lookup or _get_window_class
    allow_nova = "nova" in core
    raw_low = " ".join(str(target or "").lower().split())

    safe_windows: list[tuple[dict[str, Any], str, str, str]] = []
    proc_cache: dict[int, str] = {}
    for win in windows:
        hwnd = int(win.get("hwnd") or 0)
        pid = int(win.get("pid") or 0)
        title = str(win.get("title") or "").strip()
        if not hwnd or not title or pid in (my_pid, ppid):
            continue
        t_low = title.lower()
        if t_low == "program manager":
            continue
        if "nova desktop" in t_low and not allow_nova:
            continue
        if pid not in proc_cache:
            proc_cache[pid] = str(get_proc(pid) or "").lower().removesuffix(".exe")
        exe_stem = proc_cache[pid]
        if exe_stem in _PROTECTED_PROCS:
            continue
        cls_low = str(get_cls(hwnd) or "").lower()
        if cls_low in _PROTECTED_WINDOW_CLASSES:
            continue
        safe_windows.append((win, t_low, exe_stem, cls_low))

    if active_only:
        return core, [w for w, _t, _e, _c in safe_windows if int(w.get("hwnd") or 0) == front_hwnd]

    term_set = {t.lower().removesuffix(".exe") for t in terms if len(t) >= 2}
    # Priority 1: Exact executable stem match (never accidentally hits a browser tab titled e.g. "Blender tutorial").
    p1: list[dict[str, Any]] = []
    for win, t_low, exe_stem, cls_low in safe_windows:
        if not exe_stem:
            continue
        if exe_stem == "explorer":
            if "explorer" in term_set or "file explorer" in term_set or "file explorer" in raw_low:
                if cls_low == "cabinetwclass" or "file explorer" in t_low:
                    p1.append(win)
            continue
        if exe_stem in term_set:
            p1.append(win)
    if p1:
        return core, p1

    # Priority 2: Exact/alias substring in window title (covers UWP/web tabs like "WhatsApp - Brave").
    p2 = [
        win for win, t_low, exe_stem, cls_low in safe_windows
        if (exe_stem != "explorer" or cls_low == "cabinetwclass" or "file explorer" in t_low)
        and any(t in t_low for t in term_set if t != "explorer" or "file explorer" in t_low)
    ]
    if p2:
        return core, p2

    if not tokens:
        return core, []

    # Priority 3: Word/stem fallback on executable name (skip generic host wrappers) then title word-boundary.
    _GENERIC_HOSTS = frozenset({"explorer", "applicationframehost", "rundll32", "dllhost", "conhost"})
    token_res = [re.compile(rf"\b{re.escape(tok)}\b", re.IGNORECASE) for tok in tokens]
    p3_exe = [
        win for win, _t, exe_stem, _c in safe_windows
        if exe_stem and exe_stem not in _GENERIC_HOSTS
        and any(len(tok) >= 4 and (exe_stem == tok or exe_stem.startswith(tok)) for tok in tokens)
    ]
    if p3_exe:
        return core, p3_exe

    p3_title = [
        win for win, t_low, exe_stem, cls_low in safe_windows
        if (exe_stem != "explorer" or cls_low == "cabinetwclass" or "file explorer" in t_low)
        and any(rx.search(t_low) for rx in token_res)
    ]
    return core, p3_title


def close_app_windows(target: str) -> dict[str, Any]:
    """Gracefully close Windows app windows matching ``target`` (never kills OS shell/self)."""
    clean = " ".join(str(target or "").strip().split())
    if not clean or len(clean) < 2:
        return {"ok": False, "message": "Nama aplikasi kosong."}
    if not IS_WINDOWS:
        return {"ok": False, "message": "Tutup aplikasi hanya tersedia di Windows."}

    import os as _os
    my_pid = _os.getpid()
    ppid = _os.getppid()
    front = int(_user32.GetForegroundWindow() or 0)
    core, candidates = _select_close_candidates(
        clean,
        list_windows(visible_only=True, limit=250),
        my_pid=my_pid,
        ppid=ppid,
        front_hwnd=front,
    )
    WM_CLOSE = 0x0010
    closed_titles: list[str] = []
    for win in candidates:
        hwnd = int(win.get("hwnd") or 0)
        title = str(win.get("title") or "")
        try:
            if not _user32.PostMessageW(_wt.HWND(hwnd), WM_CLOSE, 0, 0):
                continue
            closed_titles.append(title)
        except Exception:
            continue

    if closed_titles:
        label = core.title() if core and core not in _ACTIVE_CLOSE_TARGETS else clean
        return {
            "ok": True,
            "target": clean,
            "matched_app": core,
            "closed_count": len(closed_titles),
            "closed": closed_titles[:5],
            "message": f"Permintaan tutup dikirim ke {len(closed_titles)} jendela ({label}). Simpan perubahan jika diminta.",
        }

    if core in {"nova desktop", "nova"}:
        return {"ok": False, "target": clean, "closed_count": 0, "message": "Nova Desktop tidak menutup dirinya sendiri lewat perintah ini agar koneksi tetap aktif."}

    return {"ok": False, "target": clean, "closed_count": 0, "message": f"Tidak menemukan jendela atau proses '{clean}' yang sedang berjalan."}


_UNSAFE_CMD_META_RE = re.compile(r'[&|;`$<>%^!()\r\n\x00"]')
_UNSAFE_URI_SCHEMES = ("javascript:", "vbscript:", "data:", "jscript:", "mhtml:", "file:")
_SAFE_URI_PREFIXES = ("ms-settings:", "microsoft.windows.camera:", "whatsapp:", "mailto:")


def open_target(target: str) -> bool:
    """Open a URL, existing file/folder, alias, or ANY installed Windows app."""
    clean = target.strip().strip('"\'')
    if not clean or len(clean) > 600 or any(ch in clean for ch in ("\r", "\n", "\x00")):
        return False
    low = " ".join(clean.lower().split())
    if low in ("file explorer", "explorer", "windows explorer", "berkas penjelajah", "file eksplorer", "eksplorer"):
        if IS_WINDOWS:
            subprocess.Popen(["explorer", str(Path.home())], creationflags=0x08000000)
            return True
        return bool(webbrowser.open(Path.home().as_uri()))
    clean = OPEN_APP_ALIASES.get(low, clean)
    low = " ".join(clean.lower().split())
    if low.startswith(_UNSAFE_URI_SCHEMES):
        return False
    if low.startswith(("http://", "https://", "www.")):
        if low.startswith("www."):
            clean = "https://" + clean
        parsed = urlparse(clean)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return False
        return bool(webbrowser.open(clean))
    if os.path.exists(clean):
        if IS_WINDOWS:
            os.startfile(clean)  # type: ignore[attr-defined]
            return True
        return bool(webbrowser.open(clean))
    if IS_WINDOWS:
        # Dynamic lookup for any installed Windows app (CapCut, Discord, Figma, OBS, Zoom, etc.)
        # unless target is already a URI scheme or an explicit classic alias/exe.
        if ":" not in clean and not clean.lower().endswith(".exe") and low not in set(OPEN_APP_ALIASES.values()):
            matched = find_installed_app(clean)
            if matched is not None:
                _name, app_id = matched
                if not app_id or any(ch in app_id for ch in ("\r", "\n", "\x00")):
                    return False
                subprocess.Popen(
                    ["explorer.exe", f"shell:AppsFolder\\{app_id}"],
                    shell=False,
                    creationflags=0x08000000,
                )
                return True
        if ":" in clean and not low.startswith(_SAFE_URI_PREFIXES):
            return False
        # Prevent cmd.exe command-injection metacharacters before invoking `cmd /c start`.
        if _UNSAFE_CMD_META_RE.search(clean):
            return False
        subprocess.Popen(
            ["cmd", "/c", "start", "", clean],
            shell=False,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
        return True
    return False


# ---------------------------------------------------------------------------
# Screen capture (strictly in memory)
# ---------------------------------------------------------------------------
def grab_frame_rgb(max_width: int = 1280, monitor_index: int = 1) -> tuple[bytes, int, int, tuple[int, int, int, int]]:
    """Capture a monitor and return (rgb_bytes, width, height, monitor_rect)."""
    factory = getattr(mss, "MSS", None) or mss.mss
    with factory() as sct:
        mons = sct.monitors
        mon = mons[monitor_index] if len(mons) > monitor_index else mons[0]
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.rgb)
        if max_width > 0 and img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, max(1, int(img.height * ratio))), Image.Resampling.LANCZOS)
        rect = (int(mon["left"]), int(mon["top"]), int(mon["width"]), int(mon["height"]))
        return img.tobytes(), img.width, img.height, rect


def capture_primary_screen_png(max_width: int = 1280) -> bytes:
    """Capture primary monitor screenshot strictly in memory (never written to disk)."""
    rgb, w, h, _rect = grab_frame_rgb(max_width=max_width, monitor_index=1)
    img = Image.frombytes("RGB", (w, h), rgb)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class ScreenControllerState:
    """Shared emergency-stop guard for screen automation (used by voice + tools)."""

    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.live_lock = threading.Lock()

    @property
    def is_stopped(self) -> bool:
        return self.stop_event.is_set()

    def trigger_stop(self) -> None:
        self.stop_event.set()

    def reset(self) -> None:
        if not self.live_lock.locked():
            self.stop_event.clear()


class DesktopController:
    """Nova's own cursor/controller engine: view screen + operate mouse, keyboard, windows."""

    def __init__(
        self,
        state: Optional[ScreenControllerState] = None,
        *,
        dry_run: bool = False,
        permissions: Optional[Any] = None,
    ) -> None:
        self.state = state or ScreenControllerState()
        self.dry_run = bool(dry_run)
        self.permissions = permissions
        set_dpi_awareness()
        self.actions: list[dict[str, Any]] = []
        self._lock = threading.RLock()
        self.status_text = "Siap"
        self.last_action = ""
        self.last_label = ""
        self.on_cursor_glide: Optional[Callable[[int, int, str, int], None]] = None
        self.on_cursor_click: Optional[Callable[[int, int, str], None]] = None
        self.on_status: Optional[Callable[[str, str], None]] = None
        self.on_annotate: Optional[Callable[[list[dict[str, Any]], str], None]] = None

    # -- bookkeeping ---------------------------------------------------------
    def _record(self, action: str, detail: str) -> None:
        with self._lock:
            self.last_action = action
            self.actions.append({"action": action, "detail": detail, "at": time.time()})
            if len(self.actions) > 40:
                del self.actions[:-40]
            self.status_text = detail or action

    def _set_label(self, text: str) -> None:
        with self._lock:
            self.last_label = text
            self.status_text = text
        if self.on_status is not None and not self.dry_run:
            try:
                self.on_status("control", text)
            except Exception:
                pass

    def _emit_glide(self, px: int, py: int, label: str, duration_ms: int) -> None:
        if self.on_cursor_glide is None:
            return
        try:
            self.on_cursor_glide(int(px), int(py), label, int(duration_ms))
        except Exception:
            pass

    def _emit_click(self, px: int, py: int, button: str) -> None:
        if self.on_cursor_click is None:
            return
        try:
            self.on_cursor_click(int(px), int(py), button)
        except Exception:
            pass

    # -- guards --------------------------------------------------------------
    def _guard(self, *, check_sensitive: bool = True) -> Optional[str]:
        if self.state.stop_event.is_set():
            return "Kontrol Layar dihentikan oleh tombol berhenti darurat."
        if check_sensitive and not self.dry_run:
            if is_uac_prompt_active():
                return "Windows minta izin (UAC). Nova menjeda kontrol dan menunggu Alvin menjawab di laptop."
            title = get_foreground_window_title()
            if SENSITIVE_WINDOW_RE.search(title):
                return f"Aksi diblokir di jendela sensitif: '{title}'."
        return None

    def foreground_title(self) -> str:
        return "" if self.dry_run else get_foreground_window_title()

    def screen_size(self) -> tuple[int, int]:
        return primary_screen_size()

    def cursor_pos(self) -> tuple[int, int]:
        return (0, 0) if self.dry_run else get_cursor_pos()

    def normalize_to_px(self, x_norm: Any, y_norm: Any) -> tuple[int, int]:
        """Map normalized 0..1000 coordinates on the primary screen to pixels."""
        try:
            nx = max(0.0, min(1000.0, float(x_norm)))
            ny = max(0.0, min(1000.0, float(y_norm)))
        except (TypeError, ValueError):
            raise ValueError("Koordinat harus berupa angka 0..1000.")
        w, h = primary_screen_size()
        return int(round(nx / 1000.0 * (w - 1))), int(round(ny / 1000.0 * (h - 1)))

    # -- cursor & pointer actions -------------------------------------------
    def move_to_norm(self, x_norm: Any, y_norm: Any, *, label: str = "", duration_ms: int = 240) -> dict[str, Any]:
        px, py = self.normalize_to_px(x_norm, y_norm)
        return self.move_to_px(px, py, label=label or "Menunjuk", duration_ms=duration_ms)

    def move_to_px(
        self,
        px: int,
        py: int,
        *,
        label: str = "",
        duration_ms: int = 240,
        animate: bool = True,
        check_sensitive: bool = True,
    ) -> dict[str, Any]:
        err = self._guard(check_sensitive=check_sensitive)
        if err:
            return {"ok": False, "message": err}
        dur = max(0, int(duration_ms)) if animate else 0
        text = label or "Menggerakkan kursor Nova"
        self._set_label(text)
        self._emit_glide(px, py, text, dur)
        if not self.dry_run:
            if dur > 0:
                glide_cursor(px, py, duration_ms=dur, stop_event=self.state.stop_event)
            else:
                set_cursor_pos(px, py)
        self._record("move_cursor", text)
        return {"ok": True, "cursor": [int(px), int(py)], "label": label}

    def click_at_norm(
        self,
        x_norm: Any,
        y_norm: Any,
        *,
        label: str = "",
        button: str = "left",
        double: bool = False,
        animate: bool = True,
        duration_ms: int = 220,
    ) -> dict[str, Any]:
        px, py = self.normalize_to_px(x_norm, y_norm)
        err = self._guard()
        if err:
            return {"ok": False, "message": err}
        text = label or "Mengklik"
        self._set_label(text)
        self._emit_glide(px, py, text, duration_ms if animate else 0)
        if not self.dry_run:
            if animate:
                glide_cursor(px, py, duration_ms=duration_ms, stop_event=self.state.stop_event)
            else:
                set_cursor_pos(px, py)
            err = self._guard()
            if err:
                return {"ok": False, "message": err}
        self._emit_click(px, py, button)
        if not self.dry_run:
            click_mouse(button=button, double=double, stop_event=self.state.stop_event)
        self._record("click", f"{text} ({button}{', 2x' if double else ''}) @ {px},{py}")
        return {"ok": True, "clicked": [int(px), int(py)], "label": label, "button": button}

    def drag_norm(
        self,
        from_x_norm: Any,
        from_y_norm: Any,
        to_x_norm: Any,
        to_y_norm: Any,
        *,
        label: str = "",
        button: str = "left",
        duration_ms: int = 320,
    ) -> dict[str, Any]:
        x1, y1 = self.normalize_to_px(from_x_norm, from_y_norm)
        x2, y2 = self.normalize_to_px(to_x_norm, to_y_norm)
        err = self._guard()
        if err:
            return {"ok": False, "message": err}
        text = label or "Menyeret"
        self._set_label(text)
        self._emit_glide(x1, y1, f"{text} (mulai)", 180)
        if not self.dry_run:
            glide_cursor(x1, y1, duration_ms=180, stop_event=self.state.stop_event)
            err = self._guard()
            if err:
                return {"ok": False, "message": err}
            self._emit_click(x1, y1, button)
            mouse_button(button, True)
            _sleep_cancellable(0.06, self.state.stop_event)
            self._emit_glide(x2, y2, text, duration_ms)
            glide_cursor(x2, y2, duration_ms=duration_ms, stop_event=self.state.stop_event)
            mouse_button(button, False)
        self._record("drag", f"{text} {x1},{y1} -> {x2},{y2}")
        return {"ok": True, "from": [x1, y1], "to": [x2, y2], "label": label}

    def scroll(
        self,
        direction: str = "down",
        amount: int = 3,
        *,
        x_norm: Optional[Any] = None,
        y_norm: Optional[Any] = None,
    ) -> dict[str, Any]:
        err = self._guard()
        if err:
            return {"ok": False, "message": err}
        try:
            n = max(1, min(15, int(amount)))
        except (TypeError, ValueError):
            n = 3
        d = str(direction or "down").lower()
        clicks = -n if d in ("down", "bawah") else n
        text = f"Gulir {'ke bawah' if clicks < 0 else 'ke atas'} {n} langkah"
        if x_norm is not None and y_norm is not None:
            px, py = self.normalize_to_px(x_norm, y_norm)
            self._emit_glide(px, py, text, 160)
            if not self.dry_run:
                glide_cursor(px, py, duration_ms=160, stop_event=self.state.stop_event)
                err = self._guard()
                if err:
                    return {"ok": False, "message": err}
        self._set_label(text)
        if not self.dry_run:
            scroll_wheel(clicks)
        self._record("scroll", text)
        return {"ok": True, "direction": d, "amount": n}

    # -- keyboard ------------------------------------------------------------
    def type_text(self, text: str) -> dict[str, Any]:
        err = self._guard()
        if err:
            return {"ok": False, "message": err}
        clean = str(text or "")
        if not clean.strip():
            return {"ok": False, "message": "Teks kosong."}
        typed = 0 if self.dry_run else type_unicode_text(clean, self.state.stop_event)
        self._set_label("Mengetik teks")
        self._record("type_text", f"Mengetik {len(clean)} karakter")
        return {"ok": True, "typed_chars": typed if not self.dry_run else len(clean)}

    def press_keys(self, combo: str) -> dict[str, Any]:
        err = self._guard()
        if err:
            return {"ok": False, "message": err}
        try:
            vks = parse_key_combo(str(combo or ""))
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}
        if not self.dry_run:
            press_key_combo(str(combo), self.state.stop_event)
        text = f"Menekan {combo}"
        self._set_label(text)
        self._record("press_keys", text)
        return {"ok": True, "keys": [hex(v) for v in vks], "combo": combo}

    # -- windows & apps ------------------------------------------------------
    def list_open_windows(self, limit: int = 30) -> list[dict[str, Any]]:
        if self.dry_run:
            return []
        try:
            return list_windows(visible_only=True, limit=max(1, min(80, int(limit))))
        except Exception:
            return []

    def focus_window_by_title(self, title: str) -> dict[str, Any]:
        err = self._guard(check_sensitive=False)
        if err:
            return {"ok": False, "message": err}
        needle = str(title or "").strip()
        if not needle:
            return {"ok": False, "message": "Judul jendela kosong."}
        if self.dry_run:
            self._record("focus_window", f"Fokus ke jendela '{needle}'")
            return {"ok": True, "window": {"title": needle}}
        found = focus_window(needle)
        if found is None:
            return {"ok": False, "message": f"Jendela dengan judul '{needle}' tidak ditemukan."}
        self._set_label(f"Fokus ke {found['title'][:40]}")
        self._record("focus_window", f"Fokus ke '{found['title']}'")
        return {"ok": True, "window": found}

    def open_item(self, target: str) -> dict[str, Any]:
        err = self._guard()
        if err:
            return {"ok": False, "message": err}
        clean = str(target or "").strip()
        if not clean:
            return {"ok": False, "message": "Target kosong."}
        ok = True if self.dry_run else open_target(clean)
        if not ok:
            return {"ok": False, "message": f"Gagal membuka '{clean}'."}
        self._set_label(f"Membuka {clean[:36]}")
        self._record("open", f"Membuka '{clean}'")
        return {"ok": True, "target": clean}

    def close_app(self, target: str) -> dict[str, Any]:
        err = self._guard(check_sensitive=False)
        if err:
            return {"ok": False, "message": err}
        clean = str(target or "").strip()
        if not clean:
            return {"ok": False, "message": "Nama aplikasi kosong."}
        if self.dry_run:
            self._record("close_app", f"Menutup '{clean}'")
            return {"ok": True, "target": clean, "closed_count": 1}
        res = close_app_windows(clean)
        if res.get("ok"):
            self._set_label(f"Menutup {clean[:36]}")
            self._record("close_app", f"Menutup '{clean}' ({res.get('closed_count', 0)} jendela)")
        return res

    # -- annotations ("tunjukkan saja" overlay) ------------------------------
    def show_annotations(self, boxes: list[dict[str, Any]], label: str = "") -> dict[str, Any]:
        err = self._guard(check_sensitive=False)
        if err:
            return {"ok": False, "message": err}
        clean = [dict(b) for b in (boxes or []) if isinstance(b, dict)]
        text = label or "Tunjukkan"
        self._set_label(text)
        if self.on_annotate is not None:
            try:
                self.on_annotate(clean, text)
            except Exception:
                pass
        self._record("annotate", f"Anotasi {len(clean)} elemen: {text}")
        return {"ok": True, "annotations": len(clean), "label": label}

    def clear_annotations(self) -> None:
        if self.on_annotate is not None:
            try:
                self.on_annotate([], "")
            except Exception:
                pass

    # -- live screen view ----------------------------------------------------
    def live_frame(self, max_width: int = 960) -> Optional[tuple[bytes, int, int]]:
        """Return (rgb_bytes, w, h) for the live view window; None if capture fails."""
        try:
            rgb, w, h, _rect = grab_frame_rgb(max_width=max_width, monitor_index=1)
            return rgb, w, h
        except Exception:
            return None

    def screenshot_png(self, max_width: int = 1280, *, check_sensitive: bool = False) -> Optional[bytes]:
        if check_sensitive:
            err = self._guard()
            if err:
                return None
        try:
            return capture_primary_screen_png(max_width=max_width)
        except Exception:
            return None
