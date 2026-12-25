"""Floating Liquid Glass Nova Pill matching Figma Nova Pill · Keadaan.

The pill appears for voice activity and approvals, then hides after inactivity.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .icons import load_svg_icon
from .widgets import PillWaveformWidget, _exclude_from_capture

# Accent presets for the Nova Pill capsule (cool tones only, no purple/gradient).
ACCENT_OPTIONS: dict[str, tuple[int, int, int]] = {
    "Elektrik": (58, 70, 230),
    "Langit": (61, 139, 255),
    "Sian": (34, 184, 201),
    "Obsidian": (92, 104, 140),
}

# style_name -> (show_waveform, show_stop_button)
PILL_STYLES: dict[str, tuple[bool, bool]] = {
    "Lengkap": (True, True),
    "Ringkas": (True, False),
    "Minimal": (False, False),
}

SIZE_PRESETS: dict[str, tuple[int, int, int]] = {
    "Kecil": (38, 28, 14),
    "Sedang": (44, 32, 16),
    "Besar": (52, 36, 18),
}


def accent_rgb(name: str) -> tuple[int, int, int]:
    """Resolve an accent preset name to an RGB triple (default: Elektrik)."""
    return ACCENT_OPTIONS.get(name, ACCENT_OPTIONS["Elektrik"])


def _rgba(rgb: tuple[int, int, int], alpha: int) -> str:
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {max(0, min(255, alpha)) / 255.0:.3f})"


class LiquidGlassPillShell(QFrame):
    """Paints dark obsidian Liquid Glass capsule with top specular sheen & refractive rim."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._radius = 22.0
        self._listening = False
        self._accent = QColor(*ACCENT_OPTIONS["Elektrik"])
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("LiquidGlassPillShell { background: transparent; border: none; }")

    def set_shape(self, radius: float, listening: bool) -> None:
        self._radius = radius
        self._listening = listening
        self.update()

    def set_accent(self, rgb: tuple[int, int, int]) -> None:
        self._accent = QColor(*rgb)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))

        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.setClipPath(path)

        a = self._accent
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(24, 28, 42, 228))
        grad.setColorAt(0.45, QColor(10, 12, 18, 218))
        if self._listening:
            grad.setColorAt(1.0, QColor(int(a.red() * 0.34), int(a.green() * 0.34) + 8, int(a.blue() * 0.42) + 18, 230))
        else:
            grad.setColorAt(0.82, QColor(15, 18, 28, 222))
            grad.setColorAt(1.0, QColor(int(a.red() * 0.20) + 8, int(a.green() * 0.20) + 9, int(a.blue() * 0.24) + 16, 224))
        painter.fillRect(rect, QBrush(grad))

        # Top liquid glass specular sheen
        sheen = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + min(22.0, rect.height() * 0.4))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 44))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(rect, QBrush(sheen))

        painter.setClipping(False)
        if self._listening:
            rim = QColor(a.red(), a.green(), a.blue(), 195)
        else:
            rim = QColor(min(255, int(a.red() * 0.55) + 110), min(255, int(a.green() * 0.55) + 110), 255, 84)
        painter.setPen(QPen(rim, 1.0))
        painter.drawRoundedRect(rect, self._radius, self._radius)

        # Inset 1px top highlight
        inner = rect.adjusted(1.5, 1.0, -1.5, -1.0)
        painter.setPen(QPen(QColor(255, 255, 255, 86), 1.0))
        painter.drawLine(
            int(inner.left() + self._radius),
            int(inner.top()),
            int(inner.right() - self._radius),
            int(inner.top()),
        )


class NovaPillWindow(QWidget):
    """Floating Nova Pill capsule supporting idle, listening, thinking, speaking, error, answer card, approval card."""

    mic_clicked = Signal()
    stop_clicked = Signal()
    approval_decided = Signal(str, str)
    position_changed = Signal(int, int)

    SIZE_PRESETS = SIZE_PRESETS

    def __init__(
        self,
        *,
        size_name: str = "Sedang",
        auto_shrink: bool = False,
        style_name: str = "Lengkap",
        accent_name: str = "Elektrik",
        opacity: float = 1.0,
        always_on_top: bool = True,
        initial_pos: Optional[tuple[int, int]] = None,
    ) -> None:
        super().__init__(None)
        self._always_on_top = bool(always_on_top)
        self.setWindowFlags(self._window_flags())
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self._state = "idle"
        self._size_name = size_name if size_name in SIZE_PRESETS else "Sedang"
        self._style_name = style_name if style_name in PILL_STYLES else "Lengkap"
        self._accent_name = accent_name if accent_name in ACCENT_OPTIONS else "Elektrik"
        self._opacity = max(0.45, min(1.0, float(opacity)))
        self._auto_shrink = bool(auto_shrink)
        self._shrunk = False
        self._card_mode: Optional[str] = None
        self._approval_id: Optional[str] = None
        self._mic_pinned = False
        self._anchor_center_x: Optional[int] = None
        self._drag_origin: Optional[QPoint] = None

        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setOffset(0, 8)
        self._shadow.setBlurRadius(24)
        self._shadow.setColor(QColor(0, 0, 0, 115))

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(10, 10, 10, 10)
        self._root.setSpacing(0)

        self._shell = LiquidGlassPillShell()
        self._shell.setGraphicsEffect(self._shadow)
        self._shell_layout = QVBoxLayout(self._shell)
        self._shell_layout.setContentsMargins(10, 6, 8, 6)
        self._shell_layout.setSpacing(10)

        self._top_row = QHBoxLayout()
        self._top_row.setContentsMargins(6, 0, 0, 0)
        self._top_row.setSpacing(16)

        self.waveform = PillWaveformWidget()
        self._top_row.addWidget(self.waveform, alignment=Qt.AlignmentFlag.AlignVCenter)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.mic_btn = QPushButton()
        self.mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_btn.clicked.connect(self.mic_clicked.emit)
        self.stop_btn = QPushButton()
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.clicked.connect(self._on_stop)
        btn_row.addWidget(self.mic_btn)
        btn_row.addWidget(self.stop_btn)
        self._top_row.addLayout(btn_row)
        self._shell_layout.addLayout(self._top_row)

        self._card_box = QWidget()
        card_lay = QVBoxLayout(self._card_box)
        card_lay.setContentsMargins(6, 0, 6, 8)
        card_lay.setSpacing(10)

        self._card_text = QLabel()
        self._card_text.setWordWrap(True)
        self._card_text.setStyleSheet("color: rgba(255,255,255,0.92); font-size: 13px;")
        card_lay.addWidget(self._card_text)

        self._countdown_lbl = QLabel()
        self._countdown_lbl.setStyleSheet("color: rgba(255,255,255,0.60); font-size: 12px;")
        card_lay.addWidget(self._countdown_lbl)

        self._approval_btns = QWidget()
        ab_lay = QHBoxLayout(self._approval_btns)
        ab_lay.setContentsMargins(0, 0, 0, 0)
        ab_lay.setSpacing(8)
        self._approve_btn = QPushButton("Setujui")
        self._approve_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._approve_btn.setFixedHeight(36)
        self._approve_btn.setStyleSheet(
            "background: rgba(58, 70, 230, 0.92); border: 1px solid rgba(255,255,255,0.40);"
            "border-radius: 18px; color: #FFFFFF; font-weight: 600; font-size: 13px;"
        )
        self._approve_btn.clicked.connect(lambda: self._emit_approval("approved"))
        self._reject_btn = QPushButton("Tolak")
        self._reject_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reject_btn.setFixedHeight(36)
        self._reject_btn.setStyleSheet(
            "background: rgba(255,255,255,0.12); border: 1px solid rgba(255,255,255,0.28);"
            "border-radius: 18px; color: #FFFFFF; font-weight: 600; font-size: 13px;"
        )
        self._reject_btn.clicked.connect(lambda: self._emit_approval("rejected"))
        ab_lay.addWidget(self._approve_btn, 1)
        ab_lay.addWidget(self._reject_btn, 1)
        card_lay.addWidget(self._approval_btns)

        self._card_box.hide()
        self._shell_layout.addWidget(self._card_box)
        self._root.addWidget(self._shell)

        # Optional dim timer is disabled while active/processing/answering (never hides the pill).
        self._dim_timer = QTimer(self)
        self._dim_timer.setInterval(10_000)
        self._dim_timer.setSingleShot(True)
        self._dim_timer.timeout.connect(self._dim_idle)

        # Dismiss the window without changing its enabled preference.
        self._answer_timer = QTimer(self)
        self._answer_timer.setSingleShot(True)
        self._answer_timer.timeout.connect(self.dismiss)

        self._apply_window_opacity()
        self.apply_size(self._size_name)
        self.apply_style(self._style_name)
        self.set_accent(self._accent_name)
        self.set_state("idle")
        self._place_initial(initial_pos)
        _exclude_from_capture(self)

    def _window_flags(self):
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if self._always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        return flags

    def _place_initial(self, initial_pos: Optional[tuple[int, int]]) -> None:
        self.adjustSize()
        if initial_pos and initial_pos[0] is not None and initial_pos[1] is not None:
            self.move(int(initial_pos[0]), int(initial_pos[1]))
            self._anchor_center_x = int(initial_pos[0]) + self.width() // 2
            return
        screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - max(180, self.width())) // 2
            y = geo.y() + 18
            self.move(x, y)
            self._anchor_center_x = geo.x() + geo.width() // 2

    # ------------------------------------------------------------------ customization
    def apply_customization(
        self,
        *,
        size_name: Optional[str] = None,
        style_name: Optional[str] = None,
        accent_name: Optional[str] = None,
        opacity: Optional[float] = None,
        auto_shrink: Optional[bool] = None,
        always_on_top: Optional[bool] = None,
    ) -> None:
        if size_name is not None:
            self.apply_size(size_name)
        if style_name is not None:
            self.apply_style(style_name)
        if accent_name is not None:
            self.set_accent(accent_name)
        if opacity is not None:
            self.set_opacity(opacity)
        if auto_shrink is not None:
            self.set_auto_shrink(bool(auto_shrink))
        if always_on_top is not None:
            self.set_always_on_top(bool(always_on_top))

    def _resize_centered(self, fixed_width: Optional[int] = None) -> None:
        """Resize the pill while keeping its horizontal center anchored on screen."""
        old_center_x = self._anchor_center_x if self._anchor_center_x is not None else (self.x() + self.width() // 2)
        old_y = self.y()
        if fixed_width is not None:
            self._shell.setFixedWidth(fixed_width)
        else:
            self._shell.setMinimumWidth(0)
            self._shell.setMaximumWidth(16777215)
        self._shell_layout.activate()
        self._root.activate()
        self.adjustSize()
        # Use activated sizeHint directly because Qt may defer width updates past adjustSize().
        hint = self.sizeHint()
        target_w = (fixed_width + 20) if fixed_width is not None else max(hint.width(), self.minimumSizeHint().width())
        target_h = max(hint.height(), self.minimumSizeHint().height())
        new_x = old_center_x - target_w // 2
        screen = QGuiApplication.screenAt(self.frameGeometry().center()) or QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            new_x = max(geo.x() + 6, min(new_x, geo.right() - target_w - 6))
        self.setGeometry(new_x, old_y, target_w, target_h)

    def apply_size(self, size_name: str) -> None:
        self._size_name = size_name if size_name in SIZE_PRESETS else "Sedang"
        _h, btn_sz, icon_sz = SIZE_PRESETS[self._size_name]
        self.mic_btn.setFixedSize(btn_sz, btn_sz)
        self.stop_btn.setFixedSize(btn_sz, btn_sz)
        self.mic_btn.setIcon(load_svg_icon("mic_pill", size=icon_sz, dark_mode=True))
        self.stop_btn.setIcon(load_svg_icon("stop", size=icon_sz, dark_mode=True))
        self._update_styles()
        self._resize_centered(340 if self._card_mode else None)

    def apply_style(self, style_name: str) -> None:
        self._style_name = style_name if style_name in PILL_STYLES else "Lengkap"
        show_wave, show_stop = PILL_STYLES[self._style_name]
        self.waveform.setVisible(show_wave)
        self.stop_btn.setVisible(show_stop)
        self._update_styles()
        self._resize_centered(340 if self._card_mode else None)

    def set_accent(self, accent_name: str) -> None:
        self._accent_name = accent_name if accent_name in ACCENT_OPTIONS else "Elektrik"
        rgb = accent_rgb(self._accent_name)
        self._shell.set_accent(rgb)
        self._approve_btn.setStyleSheet(
            f"background: {_rgba(rgb, 235)}; border: 1px solid rgba(255,255,255,0.40);"
            "border-radius: 18px; color: #FFFFFF; font-weight: 600; font-size: 13px;"
        )
        self._update_styles()

    def set_opacity(self, opacity: float) -> None:
        self._opacity = max(0.45, min(1.0, float(opacity)))
        self._apply_window_opacity()

    def set_always_on_top(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._always_on_top:
            return
        self._always_on_top = enabled
        was_visible = self.isVisible()
        self.setWindowFlags(self._window_flags())
        if was_visible:
            self.show()
            self.raise_()

    def set_auto_shrink(self, enabled: bool) -> None:
        """Store preference; never dims or closes Nova Pill during active tasks."""
        self._auto_shrink = bool(enabled)
        self._dim_timer.stop()
        self.expand_from_dot()

    def set_mic_pinned(self, active: bool) -> None:
        """Visually mark the Nova Pill mic button active while continuous mode is ON."""
        self._mic_pinned = bool(active)
        self._update_styles()

    def _apply_window_opacity(self) -> None:
        self.setWindowOpacity(max(0.2, self._opacity))

    def _dim_idle(self) -> None:
        # Auto-dim/auto-close removed so Nova Pill never appears to vanish.
        self._shrunk = False
        self._apply_window_opacity()

    def expand_from_dot(self) -> None:
        """Wake the Nova Pill at full opacity."""
        self._shrunk = False
        self._apply_window_opacity()

    def set_state(self, state: str) -> None:
        self._state = state
        if self._card_mode != "approval" and (
            state in ("idle", "error") or (state == "listening" and not self._mic_pinned)
        ):
            self._answer_timer.start(6000 if self._card_mode == "answer" else 3500)
        else:
            self._answer_timer.stop()
        self._dim_timer.stop()
        if self._shrunk or state != "idle":
            self.expand_from_dot()
        self.waveform.set_state(state)
        self._update_styles()

    def set_levels(self, levels: list[float]) -> None:
        if self._state == "listening" and self.isVisible() and max(levels, default=0) > 0.15:
            self._answer_timer.start(3500)
        self.waveform.set_levels(levels)

    def show_answer_card(self, text: str, seconds: int = 0) -> None:
        self.expand_from_dot()
        self._answer_timer.stop()
        self._dim_timer.stop()
        self._card_mode = "answer"
        self._approval_id = None
        self._card_text.setText(text)
        self._approval_btns.hide()
        self._countdown_lbl.show()
        self._countdown_lbl.setText("Stop untuk menutup")
        self._card_box.show()
        self._update_styles()
        self._resize_centered(340)
        self.show()
        self.raise_()
        self._answer_timer.start(1000 * (seconds or 6))

    def show_approval_card(self, approval_id: str, summary: str) -> None:
        self.expand_from_dot()
        self._answer_timer.stop()
        self._dim_timer.stop()
        self._card_mode = "approval"
        self._approval_id = approval_id
        self.set_state("waiting_approval")
        self._card_text.setText(summary)
        self._countdown_lbl.setText("Kedaluwarsa dalam 1 jam")
        self._countdown_lbl.show()
        self._approval_btns.show()
        self._card_box.show()
        self._update_styles()
        self._resize_centered(340)
        self.show()
        self.raise_()

    def clear_card(self) -> None:
        self._answer_timer.stop()
        self._card_mode = None
        self._approval_id = None
        self._card_box.hide()
        self.set_state("idle")
        self._resize_centered(None)

    def enterEvent(self, event) -> None:  # noqa: N802
        if self._shrunk:
            self.expand_from_dot()
        super().enterEvent(event)

    def _on_stop(self) -> None:
        self.dismiss()
        self.stop_clicked.emit()

    def dismiss(self) -> None:
        self.clear_card()
        self._answer_timer.stop()
        self.hide()

    def _emit_approval(self, decision: str) -> None:
        aid = self._approval_id
        self.clear_card()
        if aid:
            self.approval_decided.emit(aid, decision)

    def _update_styles(self) -> None:
        _, btn_sz, _ = SIZE_PRESETS[self._size_name]
        radius = btn_sz // 2
        shell_rad = 28.0 if self._card_mode else 22.0
        rgb = accent_rgb(self._accent_name)

        if self._state == "listening":
            self._shadow.setOffset(0, 0)
            self._shadow.setBlurRadius(26)
            self._shadow.setColor(QColor(rgb[0], rgb[1], rgb[2], 165))
        elif self._state == "uac":
            self._shadow.setOffset(0, 0)
            self._shadow.setBlurRadius(26)
            self._shadow.setColor(QColor(245, 183, 61, 175))
        else:
            self._shadow.setOffset(0, 8)
            self._shadow.setBlurRadius(24)
            self._shadow.setColor(QColor(0, 0, 0, 115))

        mic_accent = self._state == "listening" or self._mic_pinned
        self._shell.set_shape(shell_rad, mic_accent)

        # Keep mic clickable in every state so user can toggle continuous listening off anytime.
        mic_active = True
        if mic_accent:
            mic_bg = _rgba(rgb, 235)
            mic_border = "rgba(255,255,255,0.45)"
        else:
            mic_bg = "rgba(255,255,255,0.16)"
            mic_border = _rgba(rgb, 150)
        self.mic_btn.setEnabled(mic_active)
        self.mic_btn.setStyleSheet(
            f"background: {mic_bg}; border: 1px solid {mic_border}; border-radius: {radius}px;"
        )

        stop_active = (
            self._state in ("listening", "thinking", "speaking", "waiting_approval", "uac")
            or self._card_mode is not None
        )
        stop_bg = "rgba(255,255,255,0.16)" if stop_active else "rgba(255,255,255,0.05)"
        stop_border = "rgba(255,255,255,0.32)" if stop_active else "rgba(255,255,255,0.12)"
        self.stop_btn.setEnabled(stop_active)
        self.stop_btn.setStyleSheet(
            f"background: {stop_bg}; border: 1px solid {stop_border}; border-radius: {radius}px;"
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            pos = event.globalPosition().toPoint() - self._drag_origin
            self.move(pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None:
            self._drag_origin = None
            p = self.pos()
            self._anchor_center_x = p.x() + self.width() // 2
            self.position_changed.emit(p.x(), p.y())
        super().mouseReleaseEvent(event)
