"""Keep Windows desktop awake while Nova is active via SetThreadExecutionState."""

from __future__ import annotations

import ctypes
import sys

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


class KeepAwakeController:
    """Manage Windows sleep prevention cleanly and restore state on shutdown."""

    def __init__(self) -> None:
        self._active = False
        self._keep_display = True

    @property
    def active(self) -> bool:
        return self._active

    def enable(self, keep_display: bool = True) -> bool:
        """Prevent system sleep (and optionally display sleep)."""
        self._keep_display = keep_display
        if sys.platform != "win32":
            self._active = True
            return False
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED
        if keep_display:
            flags |= ES_DISPLAY_REQUIRED
        res = ctypes.windll.kernel32.SetThreadExecutionState(flags)
        self._active = res != 0
        return self._active

    def disable(self) -> bool:
        """Allow Windows to sleep normally again."""
        self._active = False
        if sys.platform != "win32":
            return False
        res = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        return res != 0

    def set_enabled(self, enabled: bool, keep_display: bool = True) -> bool:
        if enabled:
            return self.enable(keep_display=keep_display)
        return self.disable()
