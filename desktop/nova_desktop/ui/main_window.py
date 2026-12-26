"""Main PySide6 Desktop Window, System Tray, Hotkeys, and Navigation Shell."""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from ..api.app import NovaBackendServices
from ..config import DESKTOP_DIR, save_env_values
from ..system.desktop_controller import warm_installed_apps_cache
from ..system.dnd import set_windows_autostart
from ..system.hotkey import GlobalHotkeyListener
from ..system.permissions import PermissionStore
from ..tools.gmail_tool import load_google_credentials
from ..tools.screen_tool import ScreenControllerState
from ..tools.whatsapp_tool import ingest_whatsapp_notification
from .icons import load_svg_icon, load_svg_pixmap
from .live_view import NovaLiveViewWindow
from .pill import NovaPillWindow
from .theme import ThemePalette, build_app_stylesheet, build_palette, ensure_inter_font_loaded
from .views.beranda_view import BerandaView
from .views.masuk_view import MasukView
from .views.mode_view import ModeView
from .views.pengaturan_view import ActivityLogDialog, PengaturanView
from .views.suara_view import SuaraView
from .views.tugas_view import TugasView
from .widgets import AmbientBackgroundWidget, GlassCard, LiquidGlassSidebar, NovaCursorOverlay
from ..voice_controller import VoiceAgentCoordinator

logger = logging.getLogger(__name__)


class HotkeyBridge(QObject):
    """Thread-safe signal bridge from Win32 hook thread to Qt main thread."""

    toggle_listen = Signal()
    emergency_stop = Signal()
    cursor_move = Signal(int, int)
    cursor_glide = Signal(int, int, str, int)
    cursor_click = Signal(int, int, str)
    cursor_annotate = Signal(list, str)
    controller_status = Signal(str, str)
    login_succeeded = Signal()
    login_failed = Signal(str)


def create_tray_icon() -> QIcon:
    """Load flagship Nova Liquid Glass .ico icon (with painted fallback)."""
    ico_path = Path(__file__).resolve().parent.parent / "assets" / "nova_icon.ico"
    if ico_path.exists():
        return QIcon(str(ico_path))
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#3A46E6"))
    p.setPen(QPen(QColor(255, 255, 255, 160), 2.5))
    p.drawRoundedRect(4, 4, 56, 56, 28, 28)
    p.setPen(QColor("#FFFFFF"))
    p.setFont(QFont("Inter", 28, QFont.Weight.DemiBold))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "N")
    p.end()
    return QIcon(pm)


class NovaMainWindow(QMainWindow):
    """Primary desktop window with Login gate, Liquid Glass Sidebar, 5 Views, Tray, and Nova Pill."""

    def __init__(
        self,
        services: NovaBackendServices,
        *,
        on_quit_callback=None,
    ) -> None:
        super().__init__()
        self.svc = services
        self._on_quit_callback = on_quit_callback
        self._force_quit = False
        self._screen_state = getattr(self.svc, "screen_state", None) or ScreenControllerState()
        self._desktop = getattr(self.svc, "desktop", None)
        if self._desktop is None:
            from ..system.desktop_controller import DesktopController

            self._desktop = DesktopController(self._screen_state)
        if getattr(self.svc, "screen_state", None) is None:
            self.svc.screen_state = self._screen_state  # type: ignore[attr-defined]
        if getattr(self.svc, "desktop", None) is None:
            self.svc.desktop = self._desktop  # type: ignore[attr-defined]
        self._permissions = getattr(self.svc, "permissions", None) or PermissionStore(self.svc.repo.local)
        self.svc.permissions = self._permissions  # type: ignore[attr-defined]
        self._desktop.permissions = self._permissions
        if hasattr(self.svc, "tools"):
            self.svc.tools.permission_store = self._permissions  # type: ignore[attr-defined]
        self._pill_uac = False
        ensure_inter_font_loaded()
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setFont(QFont("Inter", 13))

        prefs = self.svc.repo.local.all_prefs()
        self._theme = str(prefs.get("theme", "dark"))
        self._glass = str(prefs.get("glass_effect", "Medium"))
        GlassCard.set_global_style(self._theme, self._glass)
        self._palette: ThemePalette = build_palette(self._theme, self._glass)

        self.setWindowTitle("Nova Desktop")
        self.resize(1380, 860)
        self.setMinimumSize(1080, 720)
        self.setWindowIcon(create_tray_icon())

        # Wire UI callbacks into tools
        self._bridge = HotkeyBridge(self)
        self.cursor_overlay = NovaCursorOverlay()
        self.cursor_overlay.set_accent_name(str(prefs.get("pill_accent", "Elektrik")))
        self._bridge.cursor_move.connect(self.cursor_overlay.show_at)
        self._bridge.cursor_glide.connect(self._on_cursor_glide)
        self._bridge.cursor_click.connect(self._on_cursor_click)
        self._bridge.cursor_annotate.connect(self._on_cursor_annotate)
        self._bridge.controller_status.connect(self._on_controller_status)

        # Nova's own desktop controller emits into Qt via the thread-safe bridge
        self._desktop.on_cursor_glide = lambda px, py, label, dur: self._bridge.cursor_glide.emit(
            int(px), int(py), str(label), int(dur)
        )
        self._desktop.on_cursor_click = lambda px, py, button: self._bridge.cursor_click.emit(
            int(px), int(py), str(button)
        )
        self._desktop.on_annotate = lambda boxes, label: self._bridge.cursor_annotate.emit(
            [dict(b) for b in (boxes or []) if isinstance(b, dict)], str(label)
        )
        self._desktop.on_status = lambda kind, text: self._bridge.controller_status.emit(str(kind), str(text))

        modes_tool = self.svc.tools.get("modes_activate")
        if modes_tool is not None:
            modes_tool.on_mode_activated = self._on_mode_activated_from_tool  # type: ignore[attr-defined]
        # Share the single Nova controller/state with every screen tool
        for tool_name in (
            "screen_inspect",
            "screen_task",
            "screen_click",
            "screen_move_cursor",
            "screen_type",
            "screen_key",
            "screen_scroll",
            "screen_drag",
            "screen_list_windows",
            "screen_focus_window",
            "screen_open",
        ):
            tool = self.svc.tools.get(tool_name)
            if tool is None:
                continue
            if hasattr(tool, "controller") and tool.controller is not self._desktop:
                tool.controller = self._desktop  # type: ignore[attr-defined]
            if hasattr(tool, "state"):
                tool.state = self._screen_state  # type: ignore[attr-defined]
            if hasattr(tool, "permission_store"):
                tool.permission_store = self._permissions  # type: ignore[attr-defined]
        click_tool = self.svc.tools.get("screen_click")
        if click_tool is not None:
            click_tool.state = self._screen_state  # type: ignore[attr-defined]
            click_tool.on_move_cursor = lambda x, y: self._bridge.cursor_move.emit(x, y)  # type: ignore[attr-defined]

        # Ambient background container
        self._bg = AmbientBackgroundWidget(self._palette)
        self.setCentralWidget(self._bg)
        bg_lay = QVBoxLayout(self._bg)
        bg_lay.setContentsMargins(0, 0, 0, 0)

        self._root_stack = QStackedWidget()
        bg_lay.addWidget(self._root_stack)

        # Page 0: MasukView
        self.masuk_view = MasukView(self._palette)
        self.masuk_view.google_login_clicked.connect(self._handle_google_login)
        self.masuk_view.local_mode_clicked.connect(self._enter_workspace)
        self._root_stack.addWidget(self.masuk_view)

        # Page 1: Authenticated Shell (Sidebar + Content stack)
        self._shell = QWidget()
        shell_lay = QHBoxLayout(self._shell)
        shell_lay.setContentsMargins(0, 0, 0, 0)
        shell_lay.setSpacing(0)

        self._sidebar = LiquidGlassSidebar(self._palette)
        self._sidebar.setObjectName("SidebarPanel")
        self._sidebar.setFixedWidth(272)
        sb_lay = QVBoxLayout(self._sidebar)
        sb_lay.setContentsMargins(20, 26, 20, 24)
        sb_lay.setSpacing(18)

        brand = QLabel("NOVA")
        brand.setStyleSheet("font-size: 20px; font-weight: 600; letter-spacing: 3px;")
        sb_lay.addWidget(brand)

        self._nav_buttons: dict[str, QPushButton] = {}
        self._nav_icons: dict[str, str] = {}
        nav_items = [
            ("beranda", "home", "Beranda"),
            ("tugas", "tasks", "Tugas"),
            ("suara", "mic", "Asisten suara"),
            ("mode", "modes", "Mode"),
            ("pengaturan", "settings", "Pengaturan"),
        ]
        for key, icon_name, label in nav_items:
            self._nav_icons[key] = icon_name
            btn = QPushButton(f"  {label}")
            btn.setProperty("navBtn", True)
            btn.setProperty("active", key == "beranda")
            btn.setFixedHeight(46)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(load_svg_icon(icon_name if key == "beranda" else f"{icon_name}_dim" if key != "suara" else "mic", size=20, dark_mode=(self._theme == "dark")))
            btn.clicked.connect(lambda _c=False, k=key: self.navigate(k))
            self._nav_buttons[key] = btn
            sb_lay.addWidget(btn)

        # Antrean hari ini Liquid Glass card in Sidebar
        self._sb_queue_card = GlassCard("subtle")
        q_lay = QVBoxLayout(self._sb_queue_card)
        q_lay.setContentsMargins(16, 14, 16, 14)
        q_lay.setSpacing(10)
        q_title = QLabel("Antrean hari ini")
        q_title.setStyleSheet("font-size: 13px; font-weight: 600;")
        q_lay.addWidget(q_title)
        self._sb_queue_items_lay = QVBoxLayout()
        self._sb_queue_items_lay.setSpacing(10)
        q_lay.addLayout(self._sb_queue_items_lay)
        q_lay.addStretch(1)
        sb_lay.addWidget(self._sb_queue_card, 1)

        # Status Desktop Alvin card in Sidebar
        self._sb_status_card = GlassCard("inner")
        st_lay = QHBoxLayout(self._sb_status_card)
        st_lay.setContentsMargins(12, 10, 12, 10)
        st_lay.setSpacing(12)
        self._avatar = QLabel("A")
        self._avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._avatar.setFixedSize(38, 38)
        self._avatar.setStyleSheet(
            "background: rgba(58,70,230,0.92); border: 1px solid rgba(255,255,255,0.45);"
            "border-radius: 19px; color: #FFFFFF; font-weight: 600; font-size: 15px;"
        )
        st_info = QVBoxLayout()
        st_info.setSpacing(1)
        self._sb_name_lbl = QLabel("Desktop Alvin")
        self._sb_name_lbl.setStyleSheet("font-size: 13px; font-weight: 600;")
        self._sb_sub_lbl = QLabel("Online · Supabase Cloud")
        self._sb_sub_lbl.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        st_info.addWidget(self._sb_name_lbl)
        st_info.addWidget(self._sb_sub_lbl)
        st_lay.addWidget(self._avatar)
        st_lay.addLayout(st_info, 1)
        sb_lay.addWidget(self._sb_status_card)

        shell_lay.addWidget(self._sidebar)

        # Content stack
        self._content_stack = QStackedWidget()
        self.beranda_view = BerandaView(self._palette)
        self.tugas_view = TugasView(self._palette)
        self.suara_view = SuaraView(self._palette)
        self.mode_view = ModeView(self._palette)
        self.pengaturan_view = PengaturanView(
            self._palette,
            self.svc.settings,
            on_test_whatsapp=self._test_whatsapp_webhook,
            local_store=self.svc.repo.local,
        )

        self._pages = {
            "beranda": 0,
            "tugas": 1,
            "suara": 2,
            "mode": 3,
            "pengaturan": 4,
        }
        self._content_stack.addWidget(self.beranda_view)
        self._content_stack.addWidget(self.tugas_view)
        self._content_stack.addWidget(self.suara_view)
        self._content_stack.addWidget(self.mode_view)
        self._content_stack.addWidget(self.pengaturan_view)
        shell_lay.addWidget(self._content_stack, 1)

        self._root_stack.addWidget(self._shell)

        # Floating Nova Pill + Voice Coordinator
        init_pos = None
        if prefs.get("pill_x") is not None and prefs.get("pill_y") is not None:
            init_pos = (int(prefs["pill_x"]), int(prefs["pill_y"]))
        self.pill = NovaPillWindow(
            size_name=str(prefs.get("pill_size", "Sedang")),
            auto_shrink=bool(prefs.get("pill_auto_shrink", False)),
            style_name=str(prefs.get("pill_style", "Lengkap")),
            accent_name=str(prefs.get("pill_accent", "Elektrik")),
            opacity=float(prefs.get("pill_opacity", 1.0) or 1.0),
            always_on_top=bool(prefs.get("pill_always_on_top", True)),
            initial_pos=init_pos,
        )
        self.live_view = NovaLiveViewWindow(
            self._desktop,
            self._screen_state,
            palette=self._palette,
            pref_enabled=False,
        )
        self.live_view.hide()
        self.voice = VoiceAgentCoordinator(self.svc, self._screen_state, self)
        self.voice.warm_ack_clips()
        warm_installed_apps_cache()
        import threading
        threading.Thread(target=self.svc.stt.warm, name="nova-stt-startup-warm", daemon=True).start()

        self._wire_signals()
        self._setup_tray()
        self._setup_hotkeys()
        self._apply_theme_everywhere()

        if self.svc.repo.session_mgr.is_signed_in:
            self._enter_workspace()
        else:
            self._root_stack.setCurrentIndex(0)

        if app_inst is not None:
            app_inst.applicationStateChanged.connect(self._sync_foreground_pill)
            self._sync_foreground_pill(app_inst.applicationState())

        # Periodic UI refresh (keeps jobs, approvals, and tasks fresh)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(4000)
        self._refresh_timer.timeout.connect(self.refresh_all_views)
        self._refresh_timer.start()

    def _wire_signals(self) -> None:
        # Pill <-> Voice
        self.pill.mic_clicked.connect(self.voice.toggle_listening)
        self.pill.stop_clicked.connect(self.voice.emergency_stop)
        self.pill.approval_decided.connect(self.voice.decide_approval)
        self.pill.position_changed.connect(self._save_pill_pos)
        self.voice.continuous_changed.connect(self.pill.set_mic_pinned)

        # Views <-> Voice
        self.beranda_view.voice_toggle_requested.connect(self.voice.toggle_listening)
        self.beranda_view.prompt_submitted.connect(self._submit_prompt)
        self.beranda_view.open_tasks_requested.connect(lambda: self.navigate("tugas"))
        self.beranda_view.open_modes_requested.connect(lambda: self.navigate("mode"))

        self.suara_view.voice_toggle_requested.connect(self.voice.toggle_listening)
        self.suara_view.duplex_requested.connect(self.voice.toggle_live)
        self.suara_view.stop_requested.connect(self.voice.emergency_stop)
        self.suara_view.message_submitted.connect(self._submit_prompt)
        self.suara_view.live_view_requested.connect(self._toggle_live_view)

        # Live View control window
        self.live_view.stop_requested.connect(self._stop_desktop_control)
        self.live_view.resume_requested.connect(self._resume_desktop_control)

        self.voice.state_changed.connect(self._on_voice_state)
        self.voice.levels_updated.connect(self._on_voice_levels)
        self.voice.answer_ready.connect(self._on_answer_ready)
        self.voice.approval_needed.connect(self._on_approval_needed)
        self.voice.data_updated.connect(self.refresh_all_views)

        # Tugas view
        self.tugas_view.approval_decided.connect(self.voice.decide_approval)
        self.tugas_view.task_completed.connect(self._complete_task)
        self.tugas_view.new_task_submitted.connect(self._create_new_task)

        # Mode view
        self.mode_view.mode_activated.connect(self._activate_mode)
        self.mode_view.mode_saved.connect(self._save_mode)

        # Pengaturan view
        self.pengaturan_view.pref_changed.connect(self._on_pref_changed)
        self.pengaturan_view.google_workspace_updated.connect(self._on_google_workspace_updated)
        self.pengaturan_view.ai_keys_updated.connect(self._save_ai_keys)
        self.pengaturan_view.whatsapp_updated.connect(self._save_whatsapp_settings)
        self.pengaturan_view.discord_updated.connect(self._save_discord_settings)
        self.pengaturan_view.request_activity_logs.connect(self._show_activity_logs)
        self.pengaturan_view.sign_out_requested.connect(self._sign_out)

        # Hotkeys
        self._bridge.toggle_listen.connect(self._on_hotkey_listen)
        self._bridge.emergency_stop.connect(self.voice.emergency_stop)
        # Google login worker (background thread) → GUI thread
        self._bridge.login_succeeded.connect(self._on_login_success)
        self._bridge.login_failed.connect(self._on_login_error)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(create_tray_icon(), self)
        self.tray.setToolTip("Nova Desktop Assistant")
        menu = QMenu()
        act_open = QAction("Buka Nova", self)
        act_open.triggered.connect(self.restore_window)
        act_pill = QAction("Tampilkan / Sembunyikan Nova Pill", self)
        act_pill.triggered.connect(self._toggle_pill_visibility)
        act_talk = QAction("Mulai / Selesai Bicara", self)
        act_talk.triggered.connect(self.voice.toggle_listening)
        act_quit = QAction("Keluar sepenuhnya", self)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_open)
        menu.addAction(act_pill)
        menu.addAction(act_talk)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _setup_hotkeys(self) -> None:
        self._hotkeys = GlobalHotkeyListener(
            on_toggle_listen=self._bridge.toggle_listen.emit,
            on_emergency_stop=self._bridge.emergency_stop.emit,
        )
        self._hotkeys.start()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_window()

    def restore_window(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _toggle_pill_visibility(self) -> None:
        vis = not self.pill.isVisible()
        self.pill.setVisible(vis)
        self.svc.repo.local.set_pref("pill_visible", vis)
        self.refresh_all_views()

    def _on_hotkey_listen(self) -> None:
        if not self.pill.isVisible():
            self.pill.show()
        self.pill.expand_from_dot()
        self.voice.toggle_listening()

    def _save_pill_pos(self, x: int, y: int) -> None:
        self.svc.repo.local.set_pref("pill_x", x)
        self.svc.repo.local.set_pref("pill_y", y)

    # ------------------------------------------------------------------ Nova cursor & live view (disabled)
    def _live_auto_open_enabled(self) -> bool:
        return False

    def _open_live_view(self) -> None:
        # Jendela preview Live View dihapus sesuai permintaan pengguna.
        self.live_view.hide()

    def _toggle_live_view(self) -> None:
        self.live_view.hide()

    def _on_cursor_glide(self, px: int, py: int, label: str, duration_ms: int) -> None:
        self.cursor_overlay.glide_to(px, py, label=label, duration_ms=duration_ms)
        self.live_view.set_cursor_hint(px, py)
        if label:
            self.suara_view.set_controller_status(label)
            self.live_view.notify_status(label)
        if self._live_auto_open_enabled() and not self.live_view.isVisible():
            self._open_live_view()

    def _on_cursor_click(self, px: int, py: int, button: str) -> None:
        self.cursor_overlay.pulse_click(px, py, button)

    def _on_cursor_annotate(self, boxes: list, label: str) -> None:
        if boxes:
            self.cursor_overlay.set_annotations(list(boxes), label)
        else:
            self.cursor_overlay.clear_annotations()

    def _on_controller_status(self, kind: str, text: str) -> None:
        if kind == "live_text":
            self.suara_view.set_voice_state("listening", text)
            return
        if kind in ("duplex", "duplex_end"):
            active = kind == "duplex"
            self.suara_view.duplex_btn.setText("Akhiri Live" if active else "Percakapan Live")
            self.suara_view.set_voice_state("listening" if active else "idle", text)
            self.pill.set_state("listening" if active else "idle")
            if active and "· Layar" in text and self._live_auto_open_enabled():
                self._open_live_view()
        self.suara_view.set_controller_status(text)
        self.live_view.notify_status(text)
        if kind == "uac":
            self._pill_uac = True
            self.pill.set_state("uac")
            self.suara_view.set_voice_state("uac", text)
            msg = text or "Windows minta izin, cek laptop ya."
            if self.pill.isVisible():
                self.pill.show_answer_card(msg, seconds=10)
            try:
                if self.tray.isVisible() and self.tray.supportsMessages():
                    self.tray.showMessage("Windows minta izin", msg, QSystemTrayIcon.MessageIcon.Warning, 5000)
            except Exception:
                pass
        elif self._pill_uac and kind == "control":
            self._pill_uac = False
            self.pill.set_state("thinking")
        if kind in ("control", "uac") and self._live_auto_open_enabled() and not self.live_view.isVisible():
            self._open_live_view()

    def _stop_desktop_control(self) -> None:
        self._screen_state.trigger_stop()
        self._desktop._record("stop", "Kontrol Layar dihentikan.")
        self.live_view.set_stopped(True)
        self.live_view.notify_status("Kontrol Layar dihentikan.")
        self.suara_view.set_controller_status("Kontrol desktop dijeda")

    def _resume_desktop_control(self) -> None:
        self._screen_state.reset()
        self._desktop._record("resume", "Kontrol Layar siap kembali.")
        self.live_view.set_stopped(False)
        self.live_view.notify_status("Kontrol Layar siap kembali.")
        self.suara_view.set_controller_status("")

    def _handle_google_login(self) -> None:
        self.masuk_view.set_status_message("Membuka browser untuk masuk dengan Google...")
        self.masuk_view.google_btn.setEnabled(False)

        def _bg() -> None:
            try:
                self.svc.repo.session_mgr.login_with_google_pkce()
            except Exception as exc:
                self._bridge.login_failed.emit(str(exc))
                return
            try:
                self.svc.repo.sync_user_token()
            except Exception as exc:  # pragma: no cover - best effort after login
                logger.warning("Sinkronisasi token setelah login gagal: %s", exc)
            try:
                self.svc.repo.pull_remote_tasks_to_local()
            except Exception as exc:  # pragma: no cover - best effort after login
                logger.warning("Sinkronisasi data awal setelah login gagal: %s", exc)
            # Emit a Qt signal (queued onto the GUI thread) instead of calling
            # QTimer.singleShot from a plain worker thread, which never fires.
            self._bridge.login_succeeded.emit()

        threading.Thread(target=_bg, name="nova-google-login", daemon=True).start()

    def _on_login_success(self) -> None:
        self.masuk_view.google_btn.setEnabled(True)
        self.masuk_view.set_status_message("")
        self._enter_workspace()

    def _on_login_error(self, msg: str) -> None:
        self.masuk_view.google_btn.setEnabled(True)
        self.masuk_view.set_status_message(
            f"Login Google belum selesai ({msg}). Pastikan provider Google & redirect URL "
            "http://127.0.0.1:43127/callback aktif di Supabase, atau gunakan mode lokal sementara."
        )

    def _enter_workspace(self) -> None:
        self._root_stack.setCurrentIndex(1)
        self.navigate("beranda")
        self.refresh_all_views()

    def _sign_out(self) -> None:
        self.svc.repo.session_mgr.clear_session()
        self._root_stack.setCurrentIndex(0)

    def navigate(self, key: str) -> None:
        if key not in self._pages:
            return
        self._content_stack.setCurrentIndex(self._pages[key])
        for k, btn in self._nav_buttons.items():
            active = k == key
            btn.setProperty("active", active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            ico_base = {"beranda": "home", "tugas": "tasks", "suara": "mic", "mode": "modes", "pengaturan": "settings"}[k]
            ico = ico_base if (active or ico_base == "mic") else f"{ico_base}_dim"
            btn.setIcon(load_svg_icon(ico, size=20, dark_mode=(self._theme == "dark")))
        self._sidebar.set_active_button(self._nav_buttons.get(key), animate=True)
        self.refresh_all_views()

    def _submit_prompt(self, text: str) -> None:
        self.voice.submit_text_command(text)

    def _sync_foreground_pill(self, state):
        if state == Qt.ApplicationState.ApplicationActive:
            self.pill.hide()
        elif self.svc.repo.local.get_pref("pill_visible", True):
            self.pill.show()
            self.pill.raise_()

    def _on_voice_state(self, state: str, msg: str) -> None:
        if state == "idle" and msg in ("Dihentikan.", "Mikrofon dinonaktifkan."):
            self.pill.dismiss()
        if QApplication.applicationState() != Qt.ApplicationState.ApplicationActive and state in ("listening", "thinking", "speaking", "waiting_approval") and bool(
            self.svc.repo.local.get_pref("pill_visible", True)
        ):
            if not self.pill.isVisible():
                self.pill.show()
            self.pill.raise_()
        self.pill.set_state(state)
        self.beranda_view.set_voice_listening(state == "listening")
        self.suara_view.set_voice_state(state, transcript=msg)

    def _on_voice_levels(self, bars: list[float]) -> None:
        self.pill.set_levels(bars)
        self.beranda_view.set_voice_listening(True, levels=bars)
        self.suara_view.set_voice_state("listening", levels=bars)

    def _on_answer_ready(self, reply: str) -> None:
        if QApplication.applicationState() != Qt.ApplicationState.ApplicationActive and not self.voice._cancel_token.is_set() and bool(self.svc.repo.local.get_pref("pill_visible", True)):
            self.pill.show_answer_card(reply)
        self.refresh_all_views()

    def _on_approval_needed(self, approval: dict[str, Any]) -> None:
        summary = (approval.get("payload") or {}).get("summary", approval.get("action_type", ""))
        if bool(self.svc.repo.local.get_pref("pill_visible", True)):
            self.pill.show_approval_card(approval["id"], summary)
        self.refresh_all_views()

    def _complete_task(self, task_id: str) -> None:
        for t in self.svc.repo.list_tasks():
            if t["id"] == task_id:
                t["status"] = "selesai"
                self.svc.repo.create_or_update_task(t)
                break
        self.refresh_all_views()

    def _create_new_task(self, title: str, kind_label: str, category: str) -> None:
        if "Riset" in kind_label:
            job = self.svc.repo.create_job("research", {"topic": title})
            self.voice.submit_text_command(f"Riset topik: {title}")
            self.svc.repo.update_job(job["id"], status="running", progress=25, progress_label="Mencari sumber")
        elif "Rapikan" in kind_label:
            self.voice.submit_text_command(f"Bantu rapikan berkas: {title}")
        else:
            self.svc.repo.create_or_update_task(
                {"title": title, "category": category, "origin": "manual", "status": "baru"}
            )
        self.refresh_all_views()

    def _activate_mode(self, mode_id: str) -> None:
        tool = self.svc.tools.get("modes_activate")
        if tool is None:
            return
        asyncio.run(tool.execute({"mode_name": mode_id}, user_id=self.svc.repo.active_user_id))
        self.refresh_all_views()

    def _save_mode(self, mode: dict[str, Any]) -> None:
        self.svc.repo.save_mode(mode)
        self.refresh_all_views()

    def _on_mode_activated_from_tool(self, mode: dict[str, Any]) -> None:
        QTimer.singleShot(0, lambda: self._apply_theme_change(mode.get("theme", "dark")))

    def _apply_theme_change(self, theme: str) -> None:
        self._theme = theme
        self.svc.repo.local.set_pref("theme", theme)
        self._apply_theme_everywhere()
        self.refresh_all_views()

    def _on_pref_changed(self, key: str, value: Any) -> None:
        if key == "pill_reset_pos":
            self.svc.repo.local.set_pref("pill_x", None)
            self.svc.repo.local.set_pref("pill_y", None)
            self.pill._place_initial(None)
            return

        self.svc.repo.local.set_pref(key, value)
        if key == "theme":
            self._theme = str(value)
            self._apply_theme_everywhere()
        elif key == "glass_effect":
            self._glass = str(value)
            self._apply_theme_everywhere()
        elif key == "prevent_sleep":
            self.svc.awake.set_enabled(bool(value), keep_display=True)
        elif key == "pill_visible":
            self.pill.setVisible(bool(value))
        elif key == "pill_size":
            self.pill.apply_size(str(value))
            return
        elif key == "pill_style":
            self.pill.apply_style(str(value))
            return
        elif key == "pill_accent":
            self.pill.set_accent(str(value))
            self.cursor_overlay.set_accent_name(str(value))
            return
        elif key == "pill_opacity":
            try:
                self.pill.set_opacity(float(value))
            except (TypeError, ValueError):
                pass
            return
        elif key == "pill_always_on_top":
            self.pill.set_always_on_top(bool(value))
            return
        elif key == "pill_auto_shrink":
            self.pill.set_auto_shrink(bool(value))
            return
        elif key == "ai_live_view_enabled":
            self.live_view.set_pref_enabled(bool(value))
        elif key in ("perm_microphone", "perm_screen_capture", "perm_input_control"):
            self._permissions.set(key[len("perm_"):], bool(value))
            return
        elif key == "auto_start_windows":
            ok, msg = set_windows_autostart(bool(value), Path(sys.executable), DESKTOP_DIR / "run_nova.py")
            if not ok:
                QMessageBox.warning(self, "Mulai otomatis", msg)
        self.refresh_all_views()

    def _on_google_workspace_updated(self) -> None:
        save_env_values({"GOOGLE_CLIENT_SECRETS_PATH": self.svc.settings.google_client_secrets_path})
        if load_google_credentials(self.svc.settings) is not None:
            self.pengaturan_view.show_feedback("Gmail dan Google Kalender terhubung.", ok=True)
        self.refresh_all_views()

    def _test_whatsapp_webhook(self) -> str:
        res = ingest_whatsapp_notification(
            self.svc.repo,
            user_id=self.svc.repo.active_user_id,
            sender="Dosen Wali",
            group_name="Kampus IF-A",
            message_text="Uji koneksi WhatsApp: Pengumpulan laporan proyek besok jam 19.00.",
            timestamp_key="test-ui",
        )
        self.refresh_all_views()
        return str(res.get("summarized") or "Pesan diterima")

    def _save_whatsapp_settings(self, payload: dict[str, Any]) -> None:
        self.svc.repo.local.set_pref("whatsapp_webhook_enabled", bool(payload.get("whatsapp_webhook_enabled", True)))
        kw = str(payload.get("whatsapp_priority_keywords", "")).strip()
        self.svc.repo.local.set_pref("whatsapp_priority_keywords", kw)
        self.svc.settings.whatsapp_priority_keywords = kw
        self.svc.settings.set_secret("whatsapp_webhook_secret", str(payload.get("whatsapp_webhook_secret", "")))
        self.svc.settings.set_secret("whatsapp_api_token", str(payload.get("whatsapp_api_token", "")))
        self.svc.settings.whatsapp_phone_number_id = str(payload.get("whatsapp_phone_number_id", "")).strip()
        self.svc.settings.whatsapp_api_url = str(payload.get("whatsapp_api_url", "")).strip()
        save_env_values(
            {
                "WHATSAPP_PRIORITY_KEYWORDS": kw,
                "WHATSAPP_PHONE_NUMBER_ID": self.svc.settings.whatsapp_phone_number_id,
                "WHATSAPP_API_URL": self.svc.settings.whatsapp_api_url,
            }
        )
        self.pengaturan_view.show_feedback("Pengaturan WhatsApp berhasil disimpan.", ok=True)
        self.refresh_all_views()

    def _save_discord_settings(self, payload: dict[str, Any]) -> None:
        self.svc.settings.set_secret("discord_bot_token", str(payload.get("discord_bot_token", "")))
        self.svc.settings.discord_guild_ids = str(payload.get("discord_guild_ids", "")).strip()
        self.svc.settings.discord_channel_ids = str(payload.get("discord_channel_ids", "")).strip()
        save_env_values(
            {
                "DISCORD_GUILD_IDS": self.svc.settings.discord_guild_ids,
                "DISCORD_CHANNEL_IDS": self.svc.settings.discord_channel_ids,
            }
        )
        self.pengaturan_view.show_feedback("Pengaturan integrasi Discord berhasil disimpan.", ok=True)
        self.refresh_all_views()

    def _save_ai_keys(self, payload: dict[str, str]) -> None:
        self.svc.repo.local.set_pref("ai_brain_mode", payload.get("ai_brain_mode", "auto"))
        ollama_mdl = payload.get("ai_ollama_model", self.svc.settings.ollama_model)
        self.svc.repo.local.set_pref("ai_ollama_model", ollama_mdl)
        new_gemini_key = str(payload.get("gemini_api_key") or "").strip()
        key_saved = True
        if new_gemini_key:
            key_saved = self.svc.settings.set_secret("gemini_api_key", new_gemini_key)
        try:
            limit = float(payload.get("ai_monthly_limit_usd", "5.0"))
        except ValueError:
            limit = 5.0
        self.svc.repo.local.set_pref("ai_monthly_limit_usd", limit)
        mode_label = {
            "auto": "Otomatis",
            "cloud": "Server Cloud",
            "gemini": "Gemini API",
            "local": "Lokal (Ollama)",
        }.get(str(payload.get("ai_brain_mode", "auto")), "Otomatis")
        feedback = f"Pengaturan otak AI disimpan (mode: {mode_label})."
        if not key_saved:
            feedback += " Catatan: Windows Credential Manager gagal menyimpan API key Gemini."
        self.pengaturan_view.show_feedback(feedback, ok=bool(key_saved))
        self.refresh_all_views()

    def _show_activity_logs(self) -> None:
        logs = self.svc.repo.list_command_logs(limit=60)
        ActivityLogDialog(logs, self._palette, self).exec()

    def _apply_theme_everywhere(self) -> None:
        from .widgets import GlassIconBadge

        prev = self._palette
        GlassCard.set_global_style(self._theme, self._glass)
        self._palette = build_palette(self._theme, self._glass)
        self.setStyleSheet(build_app_stylesheet(self._palette))
        self._bg.set_palette(self._palette)
        self._sidebar.set_theme(self._palette, self._glass)
        self._sb_sub_lbl.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        is_dark = self._theme == "dark"
        for key, btn in self._nav_buttons.items():
            base = self._nav_icons.get(key, "home")
            is_act = bool(btn.property("active"))
            ico = base if (is_act or key == "suara") else f"{base}_dim"
            btn.setIcon(load_svg_icon(ico, size=20, dark_mode=is_dark))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        for lbl in self.findChildren(QLabel):
            ss = lbl.styleSheet()
            if not ss:
                continue
            updated = ss
            for old_sec in (prev.text_secondary, "rgba(255, 255, 255, 0.74)", "#5B6475"):
                if old_sec in updated:
                    updated = updated.replace(old_sec, self._palette.text_secondary)
            for old_mut in (prev.text_muted, "rgba(255, 255, 255, 0.58)", "#6E7787"):
                if old_mut in updated:
                    updated = updated.replace(old_mut, self._palette.text_muted)
            if updated != ss:
                lbl.setStyleSheet(updated)
        for badge in self.findChildren(GlassIconBadge):
            badge.apply_palette(self._palette)
        self.masuk_view.apply_palette(self._palette)
        self.beranda_view.apply_palette(self._palette)
        self.tugas_view.apply_palette(self._palette)
        self.suara_view.apply_palette(self._palette)
        self.mode_view.apply_palette(self._palette)
        self.pengaturan_view.apply_palette(self._palette)
        self.live_view.apply_palette(self._palette)
        # Repaint all Liquid Glass widgets
        from .widgets import LiquidSegmentedControl
        for seg in self.findChildren(LiquidSegmentedControl):
            seg.apply_palette(self._palette)
        for w in self.findChildren(GlassCard):
            w.update()

    def refresh_all_views(self) -> None:
        tasks = self.svc.repo.list_tasks()
        approvals = self.svc.repo.list_approvals("pending")
        jobs = self.svc.repo.list_jobs()
        modes = self.svc.repo.list_modes()
        active_mode = next((m for m in modes if m.get("is_active")), None)
        summaries = self.svc.repo.list_summaries(limit=6)
        logs = self.svc.repo.list_command_logs(limit=1)
        last_cmd = logs[0]["command"] if logs else ""
        prefs = self.svc.repo.local.all_prefs()
        messages = self.svc.repo.list_chat_messages(limit=20)

        # Update sidebar queue list
        while self._sb_queue_items_lay.count():
            item = self._sb_queue_items_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        sidebar_items: list[tuple[str, str, str]] = []
        for t in tasks[:4]:
            sidebar_items.append(
                ("calendar" if t.get("origin") == "manual" else "mail", t["title"][:24], t.get("status", "baru").capitalize())
            )
        for j in jobs:
            if len(sidebar_items) >= 4:
                break
            if j.get("status") in ("queued", "running"):
                sidebar_items.append(("research", str((j.get("input") or {}).get("topic") or j["kind"])[:24], f"{j.get('progress', 0)}%"))
        if not sidebar_items:
            empty_sb = QLabel("Belum ada antrean")
            empty_sb.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
            self._sb_queue_items_lay.addWidget(empty_sb)
        else:
            for ico, title, sub in sidebar_items:
                row = QWidget()
                row.setFixedHeight(40)
                rl = QHBoxLayout(row)
                rl.setContentsMargins(0, 0, 0, 0)
                rl.setSpacing(10)
                i_lbl = QLabel()
                i_lbl.setPixmap(load_svg_pixmap(ico, size=17, dark_mode=(self._theme == "dark")))
                t_col = QVBoxLayout()
                t_col.setSpacing(0)
                tl = QLabel(title)
                tl.setStyleSheet("font-size: 13px; font-weight: 500;")
                sl = QLabel(sub)
                sl.setStyleSheet(f"font-size: 11px; color: {self._palette.text_muted};")
                t_col.addWidget(tl)
                t_col.addWidget(sl)
                rl.addWidget(i_lbl)
                rl.addLayout(t_col, 1)
                self._sb_queue_items_lay.addWidget(row)

        self.beranda_view.refresh_data(
            active_mode=active_mode,
            tasks=tasks,
            approvals=approvals,
            jobs=jobs,
            summaries=summaries,
            last_command=last_cmd,
            awake_active=self.svc.awake.active,
        )
        self.tugas_view.refresh_data(approvals=approvals, jobs=jobs, tasks=tasks)
        self.suara_view.refresh_messages(messages)
        self.mode_view.refresh_modes(modes)

        user_name = self.svc.repo.session_mgr.display_name
        self._avatar.setText(user_name[:1].upper() if user_name else "A")
        self._sb_name_lbl.setText(f"Desktop {user_name}")
        ws_connected = load_google_credentials(self.svc.settings) is not None
        wa_api_connected = bool(self.svc.settings.get_secret("whatsapp_api_token"))
        wa_webhook_on = bool(prefs.get("whatsapp_webhook_enabled", True))
        discord_connected = bool(self.svc.settings.get_secret("discord_bot_token"))
        db_status = "Terhubung" if self.svc.repo.supabase.is_configured else "Lokal"
        self.pengaturan_view.refresh_prefs(
            prefs,
            user_name=user_name,
            google_workspace_connected=ws_connected,
            db_status=db_status,
            whatsapp_api_connected=wa_api_connected,
            whatsapp_webhook_enabled=wa_webhook_on,
            discord_connected=discord_connected,
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._force_quit:
            # Closing settings window keeps Nova agent + Tray + Pill alive (NP-06)!
            event.ignore()
            self.hide()
            self.tray.showMessage(
                "Nova berjalan di latar belakang",
                "Nova Pill dan pintasan Shift+Ctrl+Alt tetap aktif.",
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
            return
        self._hotkeys.stop()
        self.voice.emergency_stop()
        self.pill.close()
        self.live_view.close()
        self.cursor_overlay.close()
        self.tray.hide()
        super().closeEvent(event)

    def _quit_app(self) -> None:
        self._force_quit = True
        if self._on_quit_callback:
            self._on_quit_callback()
        self.close()
        QApplication.quit()
