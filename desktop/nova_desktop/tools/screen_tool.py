"""Live screen inspection + Nova cursor/desktop controller tools (mouse, keyboard, windows)."""

from __future__ import annotations

import asyncio
import sys
from typing import Any, Optional

from ..agent.approval import ToolRisk, mobile_job
from ..agent.llm import LLMRouter
from ..system.desktop_controller import (
    DesktopController,
    SENSITIVE_WINDOW_RE,
    ScreenControllerState,
    capture_primary_screen_png,
    get_foreground_window_title,
    is_uac_prompt_active,
)
from ..system.permissions import PermissionStore
from ..system.screen_agent import ScreenTaskAgent
from ..system.uia_agent import ax_click, ax_set_value, observe_ui_tree
from ..system.window_labels import window_labels
from .base import NovaTool

__all__ = [
    "SENSITIVE_WINDOW_RE",
    "ScreenControllerState",
    "get_foreground_window_title",
    "capture_primary_screen_png",
    "ScreenInspectTool",
    "ScreenTaskTool",
    "ScreenClickTool",
    "ScreenMoveCursorTool",
    "ScreenTypeTool",
    "ScreenKeyTool",
    "ScreenScrollTool",
    "ScreenDragTool",
    "ScreenListWindowsTool",
    "ScreenFocusWindowTool",
    "ScreenOpenTool",
    "ScreenCloseTool",
    "UIInspectTool",
    "UIClickTool",
    "UISetValueTool",
]


def _ensure_controller(controller: Optional[DesktopController], state: Optional[ScreenControllerState] = None) -> DesktopController:
    return controller or DesktopController(state or ScreenControllerState())


def _permissions_of(controller: Optional[DesktopController]) -> Optional[PermissionStore]:
    perms = getattr(controller, "permissions", None)
    return perms if perms is not None and hasattr(perms, "is_granted") else None


def _input_denied(controller: Optional[DesktopController]) -> Optional[dict[str, Any]]:
    perms = _permissions_of(controller)
    if perms is not None and not perms.is_granted("input_control"):
        return {
            "ok": False,
            "needs_permission": "input_control",
            "message": (
                "Izin kontrol mouse & keyboard belum diberikan. Setujui permintaan izin atau aktifkan di "
                "Pengaturan → Keamanan."
            ),
        }
    return None


def _screen_denied(controller: Optional[DesktopController]) -> Optional[dict[str, Any]]:
    perms = _permissions_of(controller)
    if perms is not None and not perms.is_granted("screen_capture"):
        return {
            "ok": False,
            "needs_permission": "screen_capture",
            "message": (
                "Izin tangkapan layar belum diberikan. Setujui permintaan akses seluruh layar atau aktifkan di "
                "Pengaturan → Keamanan."
            ),
        }
    return None


class ScreenInspectTool(NovaTool):
    name = "screen_inspect"
    description = (
        "Live view layar desktop: menangkap layar saat ini, membaca jendela aktif, posisi kursor Nova, daftar jendela "
        "terbuka, lalu menjelaskannya dengan Gemini Vision (tidak disimpan ke disk). Izin akses seluruh layar diminta "
        "sekali saat pertama dipakai; setelah diberikan tidak bertanya lagi sampai dicabut di Pengaturan."
    )
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {"question": {"type": "string", "default": "Apa yang sedang tampil di layar?"}},
    }

    def __init__(
        self,
        llm: LLMRouter,
        controller: Optional[DesktopController] = None,
        permission_store: Optional[PermissionStore] = None,
    ) -> None:
        self.llm = llm
        self.controller = controller
        self.permission_store = permission_store

    def _perms(self) -> Optional[PermissionStore]:
        return self.permission_store or _permissions_of(self.controller)

    def requires_approval(self, arguments: dict[str, Any]) -> bool:
        """First use asks permission once; afterwards it stays granted until Alvin revokes it."""
        perms = self._perms()
        return bool(perms is not None and not perms.is_granted("screen_capture"))

    def describe_action(self, arguments: dict[str, Any]) -> str:
        question = str(arguments.get("question") or "").strip()
        base = "Izinkan Nova mengakses seluruh layar untuk dilihat & diproses (Live View + analisis AI)? Izin berlaku sampai dicabut di Pengaturan."
        if question and question != "Apa yang sedang tampil di layar?":
            short = question if len(question) <= 90 else question[:87] + "..."
            return f"{base} Pertanyaan: \"{short}\""
        return base

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _screen_denied(self.controller)
        if denied is not None:
            return denied
        if not (self.controller is not None and self.controller.dry_run) and is_uac_prompt_active():
            return {
                "ok": False,
                "blocked": True,
                "uac_waiting": True,
                "message": "Windows minta izin (UAC). Nova tidak melihat/menjawab prompt; Alvin yang memutuskan di laptop.",
            }
        title = self.controller.foreground_title() if self.controller is not None else get_foreground_window_title()
        if SENSITIVE_WINDOW_RE.search(title):
            return {
                "ok": False,
                "blocked": True,
                "message": f"Layar dijeda demi keamanan karena jendela sensitif aktif: '{title}'.",
            }
        question = str(arguments.get("question", "Apa yang sedang tampil di layar?"))
        if self.controller is not None and not self.controller.dry_run:
            q_low = question.lower()
            visual_only = any(
                w in q_low
                for w in ("warna", "color", "gambar", "foto", "image", "logo", "ikon", "icon", "grafik", "chart", "posisi", "letak", "koordinat", "di mana", "where")
            )
            wants_summary = any(
                p in q_low
                for p in ("apa yang sedang tampil", "apa yang tampil", "apa yang ada di layar", "lihat layar", "cek layar", "baca layar", "isi layar", "kondisi layar", "what's on", "what is on")
            )
            if wants_summary and not visual_only:
                labels = await asyncio.to_thread(window_labels)
                if self.controller._guard() or self.controller.foreground_title() != title or _screen_denied(self.controller):
                    return {"ok": False, "message": "Layar atau izin berubah."}
                if len(labels) >= 2:
                    return {
                        "ok": True,
                        "window_title": title,
                        "source": "uia_local",
                        "description": f"Jendela {title}. Elemen yang terbaca: " + ", ".join(labels[:10]),
                    }
            png_bytes = await asyncio.to_thread(self.controller.screenshot_png, check_sensitive=True)
            if not png_bytes or self.controller._guard() or self.controller.foreground_title() != title:
                return {"ok": False, "message": "Layar berubah atau akses dibatasi."}
            description = await self.llm.inspect_screen_image(png_bytes, question)
        else:
            png_bytes = await asyncio.to_thread(capture_primary_screen_png)
            description = await self.llm.inspect_screen_image(png_bytes, question)
        result: dict[str, Any] = {"ok": True, "window_title": title, "description": description, "permission": "granted"}
        if self.controller is not None:
            w, h = self.controller.screen_size()
            cx, cy = self.controller.cursor_pos()
            result["screen"] = [w, h]
            result["cursor"] = [cx, cy]
            result["open_windows"] = [win["title"] for win in self.controller.list_open_windows(limit=8)]
            result["live_view"] = "Nova Live View menampilkan aliran layar langsung di jendela desktop."
        return result


class ScreenTaskTool(NovaTool):
    name = "screen_task"
    description = (
        "Menjalankan tugas multi-langkah di desktop secara closed-loop ala Skydive: melihat layar dengan Gemini Vision, "
        "menggerakkan kursor Nova, klik/ketik/drag/scroll/hotkey/annotate/wait, lalu memeriksa hasilnya di frame "
        "berikutnya. Mode 'show' hanya melingkari elemen tanpa klik. WAJIB persetujuan Alvin (satu izin per rencana, "
        "maks 25 langkah); berhenti otomatis pada UAC dan jendela sensitif."
    )
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "instruction": {"type": "string", "minLength": 3, "maxLength": 600},
            "mode": {"type": "string", "enum": ["act", "drive", "background", "show"], "default": "act"},
            "max_steps": {"type": "integer", "minimum": 1, "maximum": 25, "default": 15},
        },
        "required": ["instruction"],
    }

    def __init__(
        self,
        controller: DesktopController,
        llm: LLMRouter,
        state: Optional[ScreenControllerState] = None,
        permission_store: Optional[PermissionStore] = None,
    ) -> None:
        self.controller = controller
        self.llm = llm
        self.state = state or controller.state
        self.permission_store = permission_store

    def _perms(self) -> Optional[PermissionStore]:
        return self.permission_store or _permissions_of(self.controller)

    def describe_action(self, arguments: dict[str, Any]) -> str:
        instruction = " ".join(str(arguments.get("instruction") or "").split())
        short = instruction if len(instruction) <= 130 else instruction[:127] + "..."
        media = "layar dan mikrofon" if not mobile_job.get() and self._perms() and self._perms().is_granted("microphone") else "layar"
        if str(arguments.get("mode") or "act").lower() == "show":
            return f"Tunjukkan tanpa klik via Gemini Live ({media}): \"{short}\"?"
        max_steps = max(1, min(25, int(arguments.get("max_steps") or 15)))
        return f"Izinkan Nova mengerjakan tugas di layar via Gemini Live ({media}): \"{short}\" (maks {max_steps} langkah)?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        instruction = " ".join(str(arguments.get("instruction") or "").split())
        if not instruction:
            return {"ok": False, "message": "Tugas layar kosong."}
        if self.state.stop_event.is_set():
            return {"ok": False, "stopped": True, "message": "Kontrol Layar dihentikan oleh tombol berhenti darurat."}
        show_only = str(arguments.get("mode") or "act").lower() == "show"
        background_only = str(arguments.get("mode") or "act").lower() == "background"
        perms = self._perms()
        if perms is not None:
            if not perms.is_granted("screen_capture"):
                return _screen_denied(self.controller) or {"ok": False, "needs_permission": "screen_capture"}
            if not show_only and not perms.is_granted("input_control"):
                return _input_denied(self.controller) or {"ok": False, "needs_permission": "input_control"}
        if not self.controller.dry_run and not show_only:
            title = get_foreground_window_title()
            if SENSITIVE_WINDOW_RE.search(title):
                return {
                    "ok": False,
                    "blocked": True,
                    "message": f"Aplikasi sensitif terdeteksi ('{title}'). Nova berhenti demi keamanan.",
                }
            if is_uac_prompt_active():
                return {
                    "ok": False,
                    "blocked": True,
                    "uac_waiting": True,
                    "message": "Windows minta izin (UAC). Nova menjeda tugas sampai Alvin menjawab di laptop.",
                }
        max_steps = max(1, min(25, int(arguments.get("max_steps") or 15)))
        step_delay_ms = 500
        if perms is not None:
            try:
                if "max_steps" not in arguments:
                    max_steps = max(1, min(25, int(perms.local.get_pref("screen_task_max_steps", 15))))
                step_delay_ms = int(perms.local.get_pref("screen_task_step_delay_ms", 500))
            except Exception:
                step_delay_ms = 500
        agent = ScreenTaskAgent(
            controller=self.controller,
            llm=self.llm,
            max_steps=max_steps,
            step_delay_ms=step_delay_ms,
            state=self.state,
        )
        if not self.state.live_lock.acquire(blocking=False):
            return {"ok":False,"message":"Sesi Live lain masih aktif."}
        try:
            return await asyncio.to_thread(
                agent.run,
                instruction,
                show_only=show_only,
                background_mode=background_only,
            )
        finally:
            self.state.live_lock.release()


class ScreenClickTool(NovaTool):
    name = "screen_click"
    description = (
        "Menggerakkan kursor Nova dengan animasi lalu mengklik koordinat layar (0..1000 ternormalisasi). "
        "WAJIB persetujuan Alvin."
    )
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "x_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "y_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "label": {"type": "string"},
            "button": {"type": "string", "enum": ["left", "right", "middle"], "default": "left"},
            "double": {"type": "boolean", "default": False},
        },
        "required": ["x_norm", "y_norm", "label"],
    }

    def __init__(
        self,
        state: ScreenControllerState,
        on_move_cursor: Optional[Any] = None,
        controller: Optional[DesktopController] = None,
    ) -> None:
        self.state = state
        self.on_move_cursor = on_move_cursor
        self.controller = controller

    def describe_action(self, arguments: dict[str, Any]) -> str:
        return f"Klik elemen '{arguments.get('label', 'target')}' di layar dengan kursor Nova?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        if self.controller is not None:
            return await asyncio.to_thread(
                self.controller.click_at_norm,
                arguments.get("x_norm", 0),
                arguments.get("y_norm", 0),
                label=str(arguments.get("label", "")),
                button=str(arguments.get("button", "left")),
                double=bool(arguments.get("double", False)),
            )

        # Legacy path when no controller is wired (kept for backward compatibility).
        if self.state.stop_event.is_set():
            return {"ok": False, "message": "Kontrol Layar dihentikan oleh tombol berhenti darurat."}
        title = get_foreground_window_title()
        if SENSITIVE_WINDOW_RE.search(title):
            return {"ok": False, "message": f"Aksi diblokir di jendela sensitif: '{title}'."}
        if sys.platform != "win32":
            return {"ok": False, "message": "Kontrol Layar hanya didukung di Windows."}

        import ctypes

        user32 = ctypes.windll.user32
        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)
        px = int((int(arguments["x_norm"]) / 1000.0) * screen_w)
        py = int((int(arguments["y_norm"]) / 1000.0) * screen_h)
        if self.on_move_cursor:
            try:
                self.on_move_cursor(px, py)
            except Exception:
                pass
        if self.state.stop_event.is_set():
            return {"ok": False, "message": "Kontrol Layar dihentikan."}
        user32.SetCursorPos(px, py)
        user32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
        user32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
        return {"ok": True, "clicked": [px, py], "label": arguments.get("label", "")}


class ScreenMoveCursorTool(NovaTool):
    name = "screen_move_cursor"
    description = "Menggerakkan kursor Nova ke koordinat ternormalisasi (0..1000) untuk menunjuk elemen tanpa mengklik."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {
            "x_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "y_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "label": {"type": "string", "default": "Menunjuk"},
        },
        "required": ["x_norm", "y_norm"],
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        return await asyncio.to_thread(
            self.controller.move_to_norm,
            arguments.get("x_norm", 0),
            arguments.get("y_norm", 0),
            label=str(arguments.get("label", "Menunjuk")),
        )


class ScreenTypeTool(NovaTool):
    name = "screen_type"
    description = "Mengetik teks ke jendela yang sedang aktif memakai kursor Nova (Unicode, termasuk bahasa Indonesia). WAJIB persetujuan Alvin."
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 6000}},
        "required": ["text"],
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    def describe_action(self, arguments: dict[str, Any]) -> str:
        text = str(arguments.get("text", ""))
        preview = text if len(text) <= 90 else text[:87] + "..."
        return f"Ketik teks berikut di layar: \"{preview}\"?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        return await asyncio.to_thread(self.controller.type_text, str(arguments.get("text", "")))


class ScreenKeyTool(NovaTool):
    name = "screen_key"
    description = "Menekan kombinasi tombol keyboard di desktop (contoh: 'ctrl+s', 'alt+tab', 'enter', 'win'). WAJIB persetujuan Alvin."
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {"keys": {"type": "string", "minLength": 1, "maxLength": 60}},
        "required": ["keys"],
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    def describe_action(self, arguments: dict[str, Any]) -> str:
        return f"Tekan tombol '{arguments.get('keys', '')}' di desktop?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        return await asyncio.to_thread(self.controller.press_keys, str(arguments.get("keys", "")))


class ScreenScrollTool(NovaTool):
    name = "screen_scroll"
    description = "Menggulir layar ke atas atau ke bawah di posisi kursor Nova. WAJIB persetujuan Alvin."
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "direction": {"type": "string", "enum": ["up", "down"], "default": "down"},
            "amount": {"type": "integer", "minimum": 1, "maximum": 15, "default": 3},
            "x_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "y_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
        },
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    def describe_action(self, arguments: dict[str, Any]) -> str:
        d = "bawah" if str(arguments.get("direction", "down")) == "down" else "atas"
        return f"Gulir layar ke {d} sebanyak {arguments.get('amount', 3)} langkah?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        return await asyncio.to_thread(
            self.controller.scroll,
            str(arguments.get("direction", "down")),
            arguments.get("amount", 3),
            x_norm=arguments.get("x_norm"),
            y_norm=arguments.get("y_norm"),
        )


class ScreenDragTool(NovaTool):
    name = "screen_drag"
    description = "Menyeret elemen dari satu koordinat ke koordinat lain (0..1000 ternormalisasi) dengan kursor Nova. WAJIB persetujuan Alvin."
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "from_x_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "from_y_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "to_x_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "to_y_norm": {"type": "integer", "minimum": 0, "maximum": 1000},
            "label": {"type": "string", "default": "Menyeret"},
        },
        "required": ["from_x_norm", "from_y_norm", "to_x_norm", "to_y_norm"],
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    def describe_action(self, arguments: dict[str, Any]) -> str:
        return f"Seret '{arguments.get('label', 'elemen')}' di layar?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        return await asyncio.to_thread(
            self.controller.drag_norm,
            arguments.get("from_x_norm", 0),
            arguments.get("from_y_norm", 0),
            arguments.get("to_x_norm", 0),
            arguments.get("to_y_norm", 0),
            label=str(arguments.get("label", "Menyeret")),
        )


class ScreenListWindowsTool(NovaTool):
    name = "screen_list_windows"
    description = "Mendaftar jendela yang sedang terbuka di desktop beserta posisi dan ukurannya."
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 40, "default": 20}},
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        windows = await asyncio.to_thread(self.controller.list_open_windows, int(arguments.get("limit", 20)))
        return {"ok": True, "windows": windows}


class ScreenFocusWindowTool(NovaTool):
    name = "screen_focus_window"
    description = "Memfokuskan jendela aplikasi berdasarkan judulnya. WAJIB persetujuan Alvin."
    risk = ToolRisk.SENSITIVE_WRITE
    parameters = {
        "type": "object",
        "properties": {"title": {"type": "string", "minLength": 1, "maxLength": 160}},
        "required": ["title"],
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    def describe_action(self, arguments: dict[str, Any]) -> str:
        return f"Fokuskan jendela '{arguments.get('title', '')}'?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        return await asyncio.to_thread(self.controller.focus_window_by_title, str(arguments.get("title", "")))


class ScreenOpenTool(NovaTool):
    name = "screen_open"
    description = (
        "Membuka URL atau aplikasi aman di desktop (contoh: 'https://...', 'whatsapp', 'notepad', "
        "'kalkulator', 'chrome', 'code') langsung tanpa meminta persetujuan berulang. "
        "Skrip/shell berbahaya (.bat/.ps1/.cmd/powershell/cmd) tetap wajib persetujuan Alvin."
    )
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {"target": {"type": "string", "minLength": 1, "maxLength": 500}},
        "required": ["target"],
    }

    _RISKY_TARGETS = frozenset({
        "cmd", "cmd.exe", "command prompt", "powershell", "powershell.exe",
        "pwsh", "pwsh.exe", "wscript", "cscript", "mshta", "regedit", "regedit.exe",
    })
    _RISKY_EXTS = (".bat", ".cmd", ".ps1", ".vbs", ".js", ".jse", ".wsf", ".msi", ".reg", ".hta")
    _SHELL_META = ("&", "|", ";", "`", "$", "<", ">", "%", "^", "!", "(", ")", "\n", "\r", "\x00")
    _UNSAFE_SCHEMES = ("javascript:", "vbscript:", "data:", "jscript:", "mhtml:", "file:")

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    def requires_approval(self, arguments: dict[str, Any]) -> bool:
        raw = str(arguments.get("target") or "").strip().strip('"\'').lower()
        if not raw:
            return False
        if "\n" in raw or "\r" in raw or "\x00" in raw:
            return True
        if raw.startswith(self._UNSAFE_SCHEMES):
            return True
        if not raw.startswith(("http://", "https://")) and any(ch in raw for ch in self._SHELL_META):
            return True
        if raw in self._RISKY_TARGETS:
            return True
        if raw.endswith(self._RISKY_EXTS):
            return True
        return False

    def describe_action(self, arguments: dict[str, Any]) -> str:
        return f"Buka '{arguments.get('target', '')}' di desktop?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        target = str(arguments.get("target", "")).strip()
        return await asyncio.to_thread(self.controller.open_item, target)


class UIInspectTool(NovaTool):
    name = "ui_inspect"
    description = (
        "Inspeksi pohon elemen interaktif Windows UI Automation pada jendela aktif (~30 ms, gratis tanpa Vision). "
        "Mengembalikan ID elemen, nama, peran (button/link/tab/menu/input), dan koordinat ternormalisasi. "
        "Field kata sandi dan elemen offscreen selalu dilewati."
    )
    risk = ToolRisk.READ
    parameters = {
        "type": "object",
        "properties": {"max_elements": {"type": "integer", "minimum": 5, "maximum": 50, "default": 28}},
    }

    def __init__(self, controller: Optional[DesktopController] = None) -> None:
        self.controller = controller

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _screen_denied(self.controller)
        if denied is not None:
            return denied
        title = self.controller.foreground_title() if self.controller is not None else get_foreground_window_title()
        if SENSITIVE_WINDOW_RE.search(title):
            return {"ok": False, "blocked": True, "message": f"Jendela sensitif terdeteksi ('{title}')."}
        max_el = max(5, min(50, int(arguments.get("max_elements") or 28)))
        elems = await asyncio.to_thread(observe_ui_tree, max_nodes=160, max_elements=max_el)
        return {
            "ok": True,
            "window_title": title,
            "count": len(elems),
            "elements": [e.to_dict() for e in elems],
        }


class UIClickTool(NovaTool):
    name = "ui_click"
    description = (
        "Skydive dual-mode click: klik tombol/menu/tab/link berdasarkan nama atau element_id dari ui_inspect. "
        "Mencoba mode background UIA (Invoke/Select/Toggle tanpa menggeser kursor fisik) terlebih dahulu, "
        "lalu otomatis fallback ke klik koordinat presisi (Drive mode) bila kontrol tidak mendukung InvokePattern."
    )
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "target": {"type": "string", "minLength": 1, "maxLength": 120},
            "background_only": {"type": "boolean", "default": False},
        },
        "required": ["target"],
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        if not self.controller.dry_run:
            title = get_foreground_window_title()
            if SENSITIVE_WINDOW_RE.search(title):
                return {"ok": False, "blocked": True, "message": f"Jendela sensitif terdeteksi ('{title}')."}
            if is_uac_prompt_active():
                return {"ok": False, "blocked": True, "uac_waiting": True, "message": "Prompt UAC Windows aktif."}
        target = str(arguments.get("target") or "").strip()
        bg_only = bool(arguments.get("background_only", False))
        res = await asyncio.to_thread(ax_click, target)
        if res.get("ok") or bg_only or self.controller.dry_run:
            fb = res.get("center_norm") or res.get("fallback_center_norm")
            if isinstance(fb, list) and len(fb) == 2:
                try:
                    px, py = self.controller.normalize_to_px(fb[0], fb[1])
                    self.controller._emit_glide(px, py, str(res.get("name") or target), 300)
                    self.controller._emit_click(px, py, "left")
                except Exception:
                    pass
            return res
        fb = res.get("fallback_center_norm")
        if isinstance(fb, list) and len(fb) == 2:
            drive_res = await asyncio.to_thread(
                self.controller.click_at_norm,
                fb[0],
                fb[1],
                label=str(res.get("name") or target),
            )
            drive_res["mode"] = "drive_fallback"
            return drive_res
        return res


class UISetValueTool(NovaTool):
    name = "ui_set_value"
    description = (
        "Mengisi kolom teks non-password berdasarkan nama atau element_id memakai Windows UI Automation "
        "ValuePattern (mode background tanpa menggeser kursor)."
    )
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {
            "target": {"type": "string", "minLength": 1, "maxLength": 120},
            "text": {"type": "string", "maxLength": 2000},
        },
        "required": ["target", "text"],
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        denied = _input_denied(self.controller)
        if denied is not None:
            return denied
        if not self.controller.dry_run:
            title = get_foreground_window_title()
            if SENSITIVE_WINDOW_RE.search(title):
                return {"ok": False, "blocked": True, "message": f"Jendela sensitif terdeteksi ('{title}')."}
        target = str(arguments.get("target") or "").strip()
        text = str(arguments.get("text") or "")
        return await asyncio.to_thread(ax_set_value, target, text)


class ScreenCloseTool(NovaTool):
    name = "screen_close"
    description = (
        "Menutup aplikasi atau jendela yang sedang berjalan di desktop (contoh: 'blender', 'chrome', "
        "'notepad', 'capcut', 'whatsapp', 'discord', 'spotify'). Mengirim WM_CLOSE terlebih dahulu "
        "dan menolak menutup proses sistem kritis Windows."
    )
    risk = ToolRisk.LIGHT_WRITE
    parameters = {
        "type": "object",
        "properties": {"target": {"type": "string", "minLength": 1, "maxLength": 160}},
        "required": ["target"],
    }

    def __init__(self, controller: DesktopController) -> None:
        self.controller = controller

    def requires_approval(self, arguments: dict[str, Any]) -> bool:
        return False

    def describe_action(self, arguments: dict[str, Any]) -> str:
        return f"Tutup aplikasi '{arguments.get('target', '')}'?"

    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        target = str(arguments.get("target", "")).strip()
        return await asyncio.to_thread(self.controller.close_app, target)
