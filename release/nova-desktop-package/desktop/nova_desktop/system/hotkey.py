"""Global Windows keyboard hook for Shift+Ctrl+Alt, Ctrl+Alt+Space, and Emergency Stop."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import Callable, Optional

if sys.platform == "win32":
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
else:  # pragma: no cover
    wintypes = None
    user32 = None
    kernel32 = None

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012

VK_SHIFT = 0x10
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_CONTROL = 0x11
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_MENU = 0x12
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_SPACE = 0x20
VK_ESCAPE = 0x1B

SHIFT_KEYS = {VK_SHIFT, VK_LSHIFT, VK_RSHIFT}
CTRL_KEYS = {VK_CONTROL, VK_LCONTROL, VK_RCONTROL}
ALT_KEYS = {VK_MENU, VK_LMENU, VK_RMENU}
MODIFIER_KEYS = SHIFT_KEYS | CTRL_KEYS | ALT_KEYS


class ChordDetector:
    """Pure-Python state machine matching exact Shift+Ctrl+Alt release-without-other-keys,
    plus Ctrl+Alt+Space and Ctrl+Alt+Esc."""

    def __init__(
        self,
        on_toggle_listen: Optional[Callable[[], None]] = None,
        on_emergency_stop: Optional[Callable[[], None]] = None,
    ) -> None:
        self.on_toggle_listen = on_toggle_listen
        self.on_emergency_stop = on_emergency_stop
        self._down: set[int] = set()
        self._combo_armed = False
        self._polluted = False
        self._last_escape_at = 0.0

    def _has_ctrl(self) -> bool:
        return bool(self._down & CTRL_KEYS)

    def _has_alt(self) -> bool:
        return bool(self._down & ALT_KEYS)

    def _has_shift(self) -> bool:
        return bool(self._down & SHIFT_KEYS)

    def handle_key(self, vk_code: int, is_down: bool) -> Optional[str]:
        """Process a key event and return triggered action name if any."""
        if is_down:
            was_down = vk_code in self._down
            self._down.add(vk_code)
            if vk_code in MODIFIER_KEYS:
                if self._has_ctrl() and self._has_alt() and self._has_shift() and not self._polluted:
                    self._combo_armed = True
                return None

            # Any non-modifier key cancels standalone Shift+Ctrl+Alt arming.
            self._polluted = True
            self._combo_armed = False

            # Zero-latency local kill-switch: double Esc (press twice within 0.6s) stops Nova locally.
            if vk_code == VK_ESCAPE and not was_down and not (
                self._has_ctrl() or self._has_alt() or self._has_shift()
            ):
                now = time.monotonic()
                if now - self._last_escape_at <= 0.6:
                    self._last_escape_at = 0.0
                    if self.on_emergency_stop:
                        self.on_emergency_stop()
                    return "emergency_stop"
                self._last_escape_at = now
                return None

            if not was_down and self._has_ctrl() and self._has_alt():
                if vk_code == VK_SPACE:
                    if self.on_toggle_listen:
                        self.on_toggle_listen()
                    return "toggle_listen"
                if vk_code == VK_ESCAPE:
                    if self.on_emergency_stop:
                        self.on_emergency_stop()
                    return "emergency_stop"
            return None

        # Key up
        self._down.discard(vk_code)
        triggered: Optional[str] = None
        if self._combo_armed and not (self._down & MODIFIER_KEYS):
            self._combo_armed = False
            if self.on_toggle_listen:
                self.on_toggle_listen()
            triggered = "toggle_listen"
        if not self._down:
            self._polluted = False
            self._combo_armed = False
        return triggered


class GlobalHotkeyListener:
    """Background Windows WH_KEYBOARD_LL message loop driving ChordDetector."""

    def __init__(
        self,
        on_toggle_listen: Optional[Callable[[], None]] = None,
        on_emergency_stop: Optional[Callable[[], None]] = None,
    ) -> None:
        self.detector = ChordDetector(on_toggle_listen, on_emergency_stop)
        self._thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._hook: Optional[int] = None
        self._proc_ref: Any = None
        self._running = False

    def start(self) -> bool:
        """Start background low-level keyboard hook on Windows."""
        if sys.platform != "win32" or self._running:
            return False
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, name="nova-hotkeys", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        """Unhook keyboard hook and terminate message pump."""
        self._running = False
        if sys.platform == "win32" and self._thread_id and user32 is not None:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _run_loop(self) -> None:  # pragma: no cover
        assert user32 is not None and kernel32 is not None and wintypes is not None
        self._thread_id = kernel32.GetCurrentThreadId()

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("vkCode", wintypes.DWORD),
                ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
            ]

        HOOKPROC = ctypes.WINFUNCTYPE(
            ctypes.c_longlong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long,
            ctypes.c_int,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )

        def callback(nCode: int, wParam: int, lParam: int) -> int:
            if nCode >= 0 and lParam:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                is_up = wParam in (WM_KEYUP, WM_SYSKEYUP)
                if is_down or is_up:
                    try:
                        self.detector.handle_key(int(kb.vkCode), is_down)
                    except Exception:
                        pass
            return user32.CallNextHookEx(self._hook, nCode, wParam, lParam)

        self._proc_ref = HOOKPROC(callback)
        hmod = kernel32.GetModuleHandleW(None)
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc_ref, hmod, 0)
        if not self._hook:
            self._running = False
            return

        msg = wintypes.MSG()
        while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
