"""Nova Live View — floating window streaming the desktop screen + Nova controller status.

Captures frames strictly in memory on a worker thread (never written to disk),
renders them in a lightweight preview, and shows where Nova's own cursor is and
what action it is performing. Control can be paused/resumed from the window.
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..system.desktop_controller import DesktopController, ScreenControllerState
from .icons import load_svg_icon
from .theme import ThemePalette, build_palette
from .widgets import _exclude_from_capture


class _CaptureRelay(QObject):
    """Queues worker-thread capture results back onto the GUI thread."""

    captured = Signal(dict)


class NovaLiveViewWindow(QWidget):
    """Live-view companion window for Nova's desktop cursor & controller."""

    stop_requested = Signal()
    resume_requested = Signal()
    closed = Signal()

    def __init__(
        self,
        controller: DesktopController,
        state: Optional[ScreenControllerState] = None,
        *,
        palette: Optional[ThemePalette] = None,
        capture_interval_ms: int = 200,
        pref_enabled: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.Tool)
        self.setWindowTitle("Nova Live View")
        self.setMinimumSize(620, 480)
        self.resize(760, 580)
        self._controller = controller
        self._state = state or controller.state
        self._palette = palette or build_palette("dark", "Medium")
        self._pref_enabled = bool(pref_enabled)
        self._capturing = False
        self._stopped = False
        self._last_pixmap: Optional[QPixmap] = None
        self._last_frame_size: tuple[int, int] = (0, 0)
        self._status_text = "Siap"
        self._last_action = "Belum ada aksi"
        self._cursor_xy = (0, 0)
        self._screen_wh = (0, 0)
        self._foreground = ""
        self._relay = _CaptureRelay(self)
        self._relay.captured.connect(self._on_captured)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        # Header
        header = QHBoxLayout()
        header.setSpacing(10)
        self._dot = QLabel()
        self._dot.setFixedSize(12, 12)
        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self._title_lbl = QLabel("Nova Live View")
        self._title_lbl.setStyleSheet("font-size: 18px; font-weight: 600;")
        self._sub_lbl = QLabel("Aliran layar langsung & kendali kursor Nova (tidak disimpan ke disk)")
        self._sub_lbl.setStyleSheet("font-size: 12px;")
        title_col.addWidget(self._title_lbl)
        title_col.addWidget(self._sub_lbl)
        header.addWidget(self._dot, alignment=Qt.AlignmentFlag.AlignVCenter)
        header.addLayout(title_col, 1)
        self._state_chip = QLabel("Live · Siap")
        self._state_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._state_chip.setMinimumWidth(128)
        self._state_chip.setFixedHeight(30)
        header.addWidget(self._state_chip)
        root.addLayout(header)

        # Screen preview
        self._preview_frame = QFrame()
        pf_lay = QVBoxLayout(self._preview_frame)
        pf_lay.setContentsMargins(8, 8, 8, 8)
        self._preview_lbl = QLabel('Belum ada bingkai layar. Klik "Segarkan" atau jalankan perintah Nova.')
        self._preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_lbl.setWordWrap(True)
        self._preview_lbl.setMinimumSize(560, 300)
        self._preview_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        pf_lay.addWidget(self._preview_lbl)
        root.addWidget(self._preview_frame, 1)

        # Status info
        self._info_frame = QFrame()
        info_lay = QVBoxLayout(self._info_frame)
        info_lay.setContentsMargins(14, 12, 14, 12)
        info_lay.setSpacing(6)
        self._cursor_lbl = QLabel("Kursor Nova: —  ·  Layar: —")
        self._window_lbl = QLabel("Jendela aktif: —")
        self._action_lbl = QLabel("Status: Siap  ·  Aksi terakhir: —")
        self._action_lbl.setWordWrap(True)
        for lbl in (self._cursor_lbl, self._window_lbl, self._action_lbl):
            lbl.setStyleSheet("font-size: 12px;")
            info_lay.addWidget(lbl)
        root.addWidget(self._info_frame)

        # Controls
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(10)
        self._refresh_btn = QPushButton("  Segarkan")
        self._refresh_btn.setFixedHeight(40)
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.setIcon(load_svg_icon("eye", size=16, dark_mode=True))
        self._refresh_btn.clicked.connect(self.refresh_now)
        self._stop_btn = QPushButton("  Hentikan Kontrol")
        self._stop_btn.setFixedHeight(40)
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setIcon(load_svg_icon("stop", size=16, dark_mode=True))
        self._stop_btn.clicked.connect(self.stop_requested.emit)
        self._resume_btn = QPushButton("  Lanjutkan Kontrol")
        self._resume_btn.setFixedHeight(40)
        self._resume_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._resume_btn.setIcon(load_svg_icon("check", size=16, dark_mode=True))
        self._resume_btn.clicked.connect(self.resume_requested.emit)
        ctrl_row.addWidget(self._refresh_btn)
        ctrl_row.addStretch(1)
        ctrl_row.addWidget(self._stop_btn)
        ctrl_row.addWidget(self._resume_btn)
        root.addLayout(ctrl_row)

        self._timer = QTimer(self)
        self._timer.setInterval(max(150, int(capture_interval_ms)))
        self._timer.timeout.connect(self._tick)

        self.apply_palette(self._palette)
        self._sync_controls()
        _exclude_from_capture(self)

    # -- public API ---------------------------------------------------------
    @property
    def pref_enabled(self) -> bool:
        return self._pref_enabled

    @property
    def last_pixmap(self) -> Optional[QPixmap]:
        return self._last_pixmap

    def set_pref_enabled(self, enabled: bool) -> None:
        self._pref_enabled = bool(enabled)
        if not self._pref_enabled:
            self.hide()

    def refresh_now(self) -> None:
        """Capture a frame immediately (even when the timer is idle)."""
        if self._capturing:
            return
        self._spawn_capture()

    def notify_status(self, text: str) -> None:
        self._status_text = (text or "Siap").strip() or "Siap"
        self._sync_controls()

    def set_cursor_hint(self, px: int, py: int) -> None:
        self._cursor_xy = (int(px), int(py))
        self._sync_controls()

    def set_stopped(self, stopped: bool) -> None:
        self._stopped = bool(stopped)
        self._sync_controls()

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        is_dark = palette.mode == "dark"
        bg = "#0B0E17" if is_dark else "#F5F6FB"
        surface = "#121728" if is_dark else "#FFFFFF"
        border = "rgba(255,255,255,0.16)" if is_dark else "#E3E7F0"
        text = palette.text_primary
        muted = palette.text_muted
        accent = palette.accent_solid
        if not is_dark:
            accent = "#1F6FEB"
        self.setStyleSheet(
            f"NovaLiveViewWindow {{ background: {bg}; border: 1px solid {border}; border-radius: 20px; }}"
            f" QLabel {{ color: {text}; background: transparent; }}"
            f" QFrame#livePreviewFrame {{ background: #05060A; border: 1px solid {border}; border-radius: 14px; }}"
            f" QLabel#livePreviewLabel {{ color: rgba(255,255,255,0.62); font-size: 13px; }}"
            f" QFrame#liveInfoFrame {{ background: {surface}; border: 1px solid {border}; border-radius: 14px; }}"
            f" QLabel#liveViewChip {{ background: rgba(58,70,230,0.16); color: {text}; border: 1px solid {accent};"
            f" border-radius: 15px; font-size: 12px; font-weight: 600; padding: 0 10px; }}"
            f" QPushButton#livePrimaryBtn {{ background: {accent}; color: #FFFFFF; border: 1px solid rgba(255,255,255,0.32);"
            f" border-radius: 13px; padding: 0 16px; font-weight: 600; font-size: 13px; }}"
            f" QPushButton#liveSecondaryBtn {{ background: rgba(255,255,255,0.08); color: {text};"
            f" border: 1px solid {border}; border-radius: 13px; padding: 0 14px; font-weight: 500; font-size: 13px; }}"
            f" QPushButton#liveDangerBtn {{ background: rgba(255,92,108,0.16); color: {text};"
            f" border: 1px solid rgba(255,92,108,0.70); border-radius: 13px; padding: 0 14px; font-weight: 600; font-size: 13px; }}"
            f" QPushButton#liveDangerBtn:disabled, QPushButton#livePrimaryBtn:disabled {{ color: {muted};"
            f" border: 1px solid {border}; background: rgba(255,255,255,0.04); }}"
        )
        self._title_lbl.setStyleSheet(f"font-size: 18px; font-weight: 600; color: {text};")
        self._sub_lbl.setStyleSheet(f"font-size: 12px; color: {muted};")
        self._state_chip.setObjectName("liveViewChip")
        self._state_chip.setStyleSheet("")  # let window stylesheet rule apply
        self._preview_frame.setObjectName("livePreviewFrame")
        self._preview_lbl.setObjectName("livePreviewLabel")
        self._info_frame.setObjectName("liveInfoFrame")
        for lbl in (self._cursor_lbl, self._window_lbl, self._action_lbl):
            lbl.setStyleSheet(f"font-size: 12px; color: {muted};")
        self._refresh_btn.setObjectName("liveSecondaryBtn")
        self._stop_btn.setObjectName("liveDangerBtn")
        self._resume_btn.setObjectName("livePrimaryBtn")
        self._dot.setStyleSheet(
            f"background: {accent}; border-radius: 6px; border: 1px solid rgba(255,255,255,0.45);"
        )
        for btn in (self._refresh_btn, self._stop_btn, self._resume_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._sync_controls()

    # -- capture pipeline ---------------------------------------------------
    def _spawn_capture(self) -> None:
        self._capturing = True
        self._sync_controls()
        controller = self._controller

        def _bg() -> None:
            payload: dict[str, Any] = {"rgb": None, "w": 0, "h": 0}
            try:
                allowed = controller.permissions is None or controller.permissions.is_granted("screen_capture")
                frame = controller.live_frame(max_width=960) if allowed and not controller._guard() else None
                if frame is not None:
                    payload["rgb"], payload["w"], payload["h"] = frame
                payload["cursor"] = controller.cursor_pos()
                payload["screen"] = controller.screen_size()
                payload["title"] = controller.foreground_title()
                payload["status"] = controller.status_text
                payload["action"] = controller.last_action
                payload["stopped"] = bool(self._state and self._state.is_stopped)
            except Exception:
                payload["error"] = True
            try:
                self._relay.captured.emit(payload)
            except RuntimeError:
                pass

        threading.Thread(target=_bg, name="nova-live-view", daemon=True).start()

    def _tick(self) -> None:
        if not self.isVisible() or self._capturing or not self._pref_enabled:
            return
        self._spawn_capture()

    def _on_captured(self, payload: dict[str, Any]) -> None:
        self._capturing = False
        rgb = payload.get("rgb")
        w = int(payload.get("w") or 0)
        h = int(payload.get("h") or 0)
        if rgb and w > 0 and h > 0:
            img = QImage(rgb, w, h, w * 3, QImage.Format.Format_RGB888).copy()
            self._last_pixmap = QPixmap.fromImage(img)
            self._last_frame_size = (w, h)
            self._render_preview()
        else:
            self._last_pixmap = None
            self._last_frame_size = (0, 0)
            self._preview_lbl.setText("Pratinjau dijeda. Periksa izin layar dan jendela aktif.")
        cursor = payload.get("cursor") or (0, 0)
        screen = payload.get("screen") or (0, 0)
        self._cursor_xy = (int(cursor[0]), int(cursor[1]))
        self._screen_wh = (int(screen[0]), int(screen[1]))
        self._foreground = str(payload.get("title") or "")
        self._status_text = str(payload.get("status") or "Siap")
        self._last_action = str(payload.get("action") or "")
        self._stopped = bool(payload.get("stopped")) or bool(self._state and self._state.is_stopped)
        self._sync_controls()

    def _render_preview(self) -> None:
        if self._last_pixmap is None:
            return
        target = self._preview_lbl.size()
        if target.width() < 8 or target.height() < 8:
            return
        scaled = self._last_pixmap.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._preview_lbl.setPixmap(scaled)

    def _sync_controls(self) -> None:
        stopped = bool(self._stopped or (self._state and self._state.is_stopped))
        if stopped:
            self._state_chip.setText("Kontrol dijeda")
        elif self._capturing:
            self._state_chip.setText("Memuat layar...")
        else:
            self._state_chip.setText("Live · Siap")
        self._cursor_lbl.setText(
            f"Kursor Nova: ({self._cursor_xy[0]}, {self._cursor_xy[1]})"
            f"  ·  Layar: {self._screen_wh[0]}×{self._screen_wh[1]}"
            + (f"  ·  Bingkai: {self._last_frame_size[0]}×{self._last_frame_size[1]}" if self._last_frame_size[0] else "")
        )
        title = self._foreground.strip()
        if len(title) > 72:
            title = title[:71] + "…"
        self._window_lbl.setText(f"Jendela aktif: {title or '—'}")
        action = self._last_action.strip() or "—"
        if len(action) > 90:
            action = action[:89] + "…"
        self._action_lbl.setText(f"Status: {self._status_text}  ·  Aksi terakhir: {action}")
        self._resume_btn.setEnabled(stopped)
        self._stop_btn.setEnabled(not stopped)

    # -- Qt events ----------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._pref_enabled:
            self._timer.start()
            QTimer.singleShot(60, self._tick)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._render_preview()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self.closed.emit()
        super().closeEvent(event)
