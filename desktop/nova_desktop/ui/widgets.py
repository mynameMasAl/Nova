"""Custom painted Liquid Glass widgets matching Figma Nova designs: Ambient background, Liquid Glass Card, Orb, Switch, Waveform, Cursor."""

from __future__ import annotations

import math
import time
from typing import Any, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Property,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .icons import load_svg_pixmap
from .theme import ThemePalette, build_app_stylesheet


def _glass_params(mode: str, intensity: str, variant: str) -> tuple[int, int, int, int]:
    """Return (top_alpha, mid_alpha, border_alpha, specular_alpha) for Liquid Glass rendering."""
    is_dark = mode != "light"
    if intensity == "Off":
        return (245, 245, 235, 0) if not is_dark else (28, 33, 46, 0)
    scale = {"Light": 0.65, "Medium": 1.0, "Bold": 1.45}.get(intensity, 1.0)
    v_boost = {"hero": 1.2, "card": 1.0, "subtle": 0.85, "inner": 0.78}.get(variant, 1.0)
    if is_dark:
        top_a = min(140, int(46 * scale * v_boost))
        mid_a = min(110, int(24 * scale * v_boost))
        brd_a = min(140, int(72 * scale))
        spec_a = min(155, int(96 * scale))
        return top_a, mid_a, brd_a, spec_a
    top_a = min(248, int(218 * min(1.15, scale)))
    mid_a = min(235, int(175 * min(1.15, scale)))
    brd_a = 245
    spec_a = 235
    return top_a, mid_a, brd_a, spec_a


class AmbientBackgroundWidget(QWidget):
    """Paints #05060A (dark) or #F5F6FB (light) with Figma's two ambient blue radial glows."""

    def __init__(self, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._palette = palette

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(self._palette.bg))

        w = float(self.width())
        h = float(self.height())
        alpha_top = 128 if self._palette.mode == "dark" else 48
        alpha_bot = 104 if self._palette.mode == "dark" else 38

        # Cahaya biru 1 (top-right)
        g1 = QRadialGradient(w * 0.86, h * 0.12, max(w, h) * 0.44)
        g1.setColorAt(0.0, QColor(58, 70, 230, alpha_top))
        g1.setColorAt(0.50, QColor(58, 70, 230, int(alpha_top * 0.38)))
        g1.setColorAt(1.0, QColor(58, 70, 230, 0))
        painter.fillRect(self.rect(), QBrush(g1))

        # Cahaya biru 2 (bottom-left)
        g2 = QRadialGradient(w * 0.12, h * 0.88, max(w, h) * 0.40)
        g2.setColorAt(0.0, QColor(58, 70, 230, alpha_bot))
        g2.setColorAt(0.50, QColor(58, 70, 230, int(alpha_bot * 0.34)))
        g2.setColorAt(1.0, QColor(58, 70, 230, 0))
        painter.fillRect(self.rect(), QBrush(g2))


class LiquidGlassSidebar(QFrame):
    """Translucent Liquid Glass left sidebar with right hairline edge and bouncy gliding nav pill."""

    def __init__(self, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._glass_effect = "Medium"
        self._target_btn: Optional[QWidget] = None
        self._ind_x = 20.0
        self._ind_y = 0.0
        self._ind_w = 0.0
        self._ind_h = 0.0
        self._glide_strength = 0.0

        curve = QEasingCurve(QEasingCurve.Type.OutBack)
        curve.setOvershoot(1.6)
        self._anim_y = QPropertyAnimation(self, b"indicatorY", self)
        self._anim_y.setDuration(440)
        self._anim_y.setEasingCurve(curve)
        self._anim_y.finished.connect(self._on_anim_done)

    def get_indicator_y(self) -> float:
        return self._ind_y

    def set_indicator_y(self, val: float) -> None:
        delta = abs(val - self._ind_y)
        self._ind_y = val
        self._glide_strength = min(1.0, max(self._glide_strength * 0.85, delta / 18.0))
        self.update()

    indicatorY = Property(float, get_indicator_y, set_indicator_y)

    def _on_anim_done(self) -> None:
        self._glide_strength = 0.0
        self.update()

    def set_active_button(self, btn: Optional[QWidget], animate: bool = True) -> None:
        """Slide the Liquid Glass nav indicator smoothly with bouncy overshoot to btn."""
        self._target_btn = btn
        if btn is None:
            return
        g = btn.geometry()
        if g.width() <= 0 or g.height() <= 0:
            QTimer.singleShot(0, lambda b=btn: self.set_active_button(b, animate=False))
            return
        if (
            btn is self._target_btn
            and self._ind_h > 0
            and abs(self._ind_y - float(g.y())) < 0.5
            and self._anim_y.state() != QPropertyAnimation.State.Running
        ):
            return
        self._ind_x = float(g.x())
        self._ind_w = float(g.width())
        self._ind_h = float(g.height())
        if not animate or not self.isVisible() or self._ind_y <= 0.0:
            self._anim_y.stop()
            self._ind_y = float(g.y())
            self._glide_strength = 0.0
            self.update()
            return
        self._anim_y.stop()
        self._anim_y.setStartValue(self._ind_y)
        self._anim_y.setEndValue(float(g.y()))
        self._anim_y.start()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._target_btn is not None:
            QTimer.singleShot(0, lambda: self.set_active_button(self._target_btn, animate=False))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._target_btn is not None and self._anim_y.state() != QPropertyAnimation.State.Running:
            self.set_active_button(self._target_btn, animate=False)

    def set_theme(self, palette: ThemePalette, glass_effect: str) -> None:
        self._palette = palette
        self._glass_effect = glass_effect
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        is_dark = self._palette.mode == "dark"
        if self._glass_effect == "Off":
            painter.fillRect(r, QColor("#0B0E16" if is_dark else "#FFFFFF"))
        else:
            grad = QLinearGradient(r.topLeft(), r.bottomRight())
            if is_dark:
                grad.setColorAt(0.0, QColor(255, 255, 255, 22))
                grad.setColorAt(0.5, QColor(255, 255, 255, 13))
                grad.setColorAt(1.0, QColor(58, 70, 230, 18))
            else:
                grad.setColorAt(0.0, QColor(255, 255, 255, 195))
                grad.setColorAt(1.0, QColor(240, 244, 255, 165))
            painter.fillRect(r, QBrush(grad))
        edge_col = QColor(255, 255, 255, 48) if is_dark else QColor(225, 229, 235, 230)
        painter.setPen(QPen(edge_col, 1.0))
        painter.drawLine(int(r.right()), 0, int(r.right()), int(r.bottom()))

        # Bouncy Liquid Glass gliding navigation indicator
        if self._ind_w > 0 and self._ind_h > 0:
            pill_rect = QRectF(self._ind_x + 0.5, self._ind_y + 0.5, self._ind_w - 1.0, self._ind_h - 1.0)
            rad = 16.0
            if self._glide_strength > 0.05:
                glow = QColor(61, 139, 255, int(68 * self._glide_strength))
                painter.setPen(QPen(glow, 3.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(pill_rect.adjusted(-1.0, -1.0, 1.0, 1.0), rad + 1.0, rad + 1.0)

            pgrad = QLinearGradient(pill_rect.topLeft(), pill_rect.bottomRight())
            if is_dark:
                pgrad.setColorAt(0.0, QColor(255, 255, 255, 38))
                pgrad.setColorAt(0.5, QColor(255, 255, 255, 22))
                pgrad.setColorAt(1.0, QColor(58, 70, 230, 42))
            else:
                pgrad.setColorAt(0.0, QColor(255, 255, 255, 240))
                pgrad.setColorAt(1.0, QColor(225, 235, 255, 215))

            painter.setBrush(QBrush(pgrad))
            brd = QColor(255, 255, 255, 84) if is_dark else QColor(31, 111, 235, 72)
            painter.setPen(QPen(brd, 1.0))
            painter.drawRoundedRect(pill_rect, rad, rad)

            # Top inset specular sheen on active nav capsule
            sheen_pen = QPen(QColor(255, 255, 255, 115 if is_dark else 245), 1.0)
            painter.setPen(sheen_pen)
            painter.drawLine(
                int(pill_rect.left() + rad),
                int(pill_rect.top() + 1.0),
                int(pill_rect.right() - rad),
                int(pill_rect.top() + 1.0),
            )


class GlassCard(QFrame):
    """Liquid Glass container painting translucent sheen, inset top specular rim, and refractive border."""

    _RADIUS_MAP = {"hero": 32.0, "card": 26.0, "subtle": 22.0, "inner": 20.0}
    _GLOBAL_THEME_MODE = "dark"
    _GLOBAL_GLASS_EFFECT = "Medium"

    @classmethod
    def set_global_style(cls, mode: str, glass_effect: str) -> None:
        cls._GLOBAL_THEME_MODE = mode
        cls._GLOBAL_GLASS_EFFECT = glass_effect

    def __init__(self, variant: str = "card", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._variant = variant
        self._radius = self._RADIUS_MAP.get(variant, 26.0)
        self._highlighted = False
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("GlassCard { background: transparent; border: none; }")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_highlighted(self, highlighted: bool) -> None:
        self._highlighted = highlighted
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))
        mode = GlassCard._GLOBAL_THEME_MODE
        intensity = GlassCard._GLOBAL_GLASS_EFFECT
        top_a, mid_a, brd_a, spec_a = _glass_params(mode, intensity, self._variant)

        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.setClipPath(path)

        is_dark = mode != "light"
        if intensity == "Off":
            painter.fillRect(rect, QColor("#12161F" if is_dark else "#FFFFFF"))
        else:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            if is_dark:
                boost = 18 if self._highlighted else 0
                grad.setColorAt(0.0, QColor(255, 255, 255, min(160, top_a + boost)))
                grad.setColorAt(0.45, QColor(255, 255, 255, min(120, mid_a + boost // 2)))
                grad.setColorAt(1.0, QColor(58, 70, 230, 34 if self._highlighted else 20))
            else:
                grad.setColorAt(0.0, QColor(255, 255, 255, top_a))
                grad.setColorAt(0.6, QColor(255, 255, 255, mid_a))
                grad.setColorAt(1.0, QColor(225, 233, 255, min(230, mid_a + 15)))
            painter.fillRect(rect, QBrush(grad))

            # Subtle Liquid Glass top sheen highlight
            if spec_a > 0:
                sheen = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + min(42.0, rect.height() * 0.35))
                sheen.setColorAt(0.0, QColor(255, 255, 255, int(spec_a * 0.30)))
                sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
                painter.fillRect(rect, QBrush(sheen))

        painter.setClipping(False)
        # Subtle layered outer ambient shadow (replaces QGraphicsDropShadowEffect to avoid sibling bleed)
        if self._variant in ("hero", "card"):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for pad, alpha in ((1.0, 28), (2.0, 14)):
                painter.setPen(QPen(QColor(0, 0, 0, alpha), 1.5))
                painter.drawRoundedRect(rect.adjusted(-pad, 0.0, pad, pad * 1.5), self._radius + pad, self._radius + pad)

        # Outer refractive border
        border_color = (
            QColor(115, 140, 255, min(200, brd_a + 45))
            if (is_dark and self._highlighted)
            else QColor(255, 255, 255, brd_a)
        )
        painter.setPen(QPen(border_color, 1.0))
        painter.drawRoundedRect(rect, self._radius, self._radius)

        # Inset 1px top specular edge (Figma shadow-[inset_0px_1px_1px_0px_#ffffff61])
        if spec_a > 0:
            inner_rect = rect.adjusted(1.5, 1.0, -1.5, -1.0)
            spec_pen = QPen(QColor(255, 255, 255, spec_a), 1.0)
            painter.setPen(spec_pen)
            painter.drawArc(
                QRectF(inner_rect.left(), inner_rect.top(), self._radius * 2, self._radius * 2),
                90 * 16,
                90 * 16,
            )
            painter.drawLine(
                int(inner_rect.left() + self._radius),
                int(inner_rect.top()),
                int(inner_rect.right() - self._radius),
                int(inner_rect.top()),
            )
            painter.drawArc(
                QRectF(inner_rect.right() - self._radius * 2, inner_rect.top(), self._radius * 2, self._radius * 2),
                0,
                90 * 16,
            )


class NovaSwitch(QPushButton):
    """Exact 46x26 animated pill switch matching Figma's Sakelar SVG."""

    toggled_value = Signal(bool)

    def __init__(self, checked: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(46, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._knob_x = 33.0 if checked else 13.0
        self._anim = QPropertyAnimation(self, b"knobX", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.clicked.connect(self._on_click)

    def get_knob_x(self) -> float:
        return self._knob_x

    def set_knob_x(self, val: float) -> None:
        self._knob_x = val
        self.update()

    knobX = Property(float, get_knob_x, set_knob_x)

    def set_state_silent(self, checked: bool) -> None:
        self.blockSignals(True)
        self.setChecked(checked)
        self._knob_x = 33.0 if checked else 13.0
        self.blockSignals(False)
        self.update()

    def _on_click(self) -> None:
        target = 33.0 if self.isChecked() else 13.0
        self._anim.stop()
        self._anim.setStartValue(self._knob_x)
        self._anim.setEndValue(target)
        self._anim.start()
        self.toggled_value.emit(self.isChecked())

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_dark = GlassCard._GLOBAL_THEME_MODE != "light"
        if self.isChecked():
            bg = QColor("#3A46E6")
            brd = QColor(255, 255, 255, 84)
        elif is_dark:
            bg = QColor(255, 255, 255, 55)
            brd = QColor(255, 255, 255, 70)
        else:
            bg = QColor(27, 30, 36, 46)
            brd = QColor(27, 30, 36, 68)
        painter.setPen(QPen(brd, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(0.5, 0.5, 45, 25), 12.5, 12.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(self._knob_x - 10, 3, 20, 20))


class NovaGlassOrb(QWidget):
    """Liquid Glass Bola kaca Nova with refraction gradient, specular rim, and listening pulse."""

    clicked = Signal()

    def __init__(
        self,
        size: int = 230,
        mode: str = "mic",
        dark_mode: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._size = size
        self._mode = mode
        self._dark_mode = dark_mode
        self._listening = False
        self._phase = 0.0
        self._bars = [0.15] * 9
        self.setFixedSize(size, size)
        if mode in ("mic", "wave"):
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._glow = QGraphicsDropShadowEffect(self)
        self._glow.setOffset(0, 14)
        self._glow.setBlurRadius(38)
        self._glow.setColor(QColor(0, 0, 0, 90))
        self.setGraphicsEffect(self._glow)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def set_dark_mode(self, dark: bool) -> None:
        self._dark_mode = dark
        self.update()

    def set_listening(self, listening: bool) -> None:
        self._listening = listening
        if listening:
            self._glow.setOffset(0, 0)
            self._glow.setBlurRadius(46)
            self._glow.setColor(QColor(59, 69, 229, 165))
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._glow.setOffset(0, 14)
            self._glow.setBlurRadius(38)
            self._glow.setColor(QColor(0, 0, 0, 90))
            self._timer.stop()
            self._bars = [0.15] * 9
            self.update()

    def set_levels(self, bars7: list[float]) -> None:
        if len(bars7) >= 7:
            self._bars = [bars7[0], bars7[1], bars7[2], bars7[3], bars7[4], bars7[5], bars7[6], bars7[3], bars7[1]]
            self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.13) % math.tau
        pulse = 38 + 12 * (0.5 + 0.5 * math.sin(self._phase))
        self._glow.setBlurRadius(pulse)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._mode in ("mic", "wave"):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)

        # Diagonal liquid glass orb body
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        if self._dark_mode:
            grad.setColorAt(0.0, QColor(255, 255, 255, 112))
            grad.setColorAt(0.38, QColor(255, 255, 255, 22))
            grad.setColorAt(0.72, QColor(59, 69, 229, 86))
            grad.setColorAt(1.0, QColor(20, 28, 88, 128))
            rim = QColor(255, 255, 255, 125)
        else:
            grad.setColorAt(0.0, QColor(255, 255, 255, 245))
            grad.setColorAt(0.55, QColor(232, 238, 252, 215))
            grad.setColorAt(1.0, QColor(58, 70, 230, 68))
            rim = QColor(255, 255, 255, 235)

        painter.setBrush(QBrush(grad))
        painter.setPen(QPen(rim, 1.5))
        painter.drawEllipse(r)

        # Top & bottom liquid glass caustic sheen
        spec = QRadialGradient(r.center().x() - r.width() * 0.12, r.top() + r.height() * 0.18, r.width() * 0.45)
        spec.setColorAt(0.0, QColor(255, 255, 255, 118 if self._dark_mode else 185))
        spec.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(spec))
        painter.drawEllipse(r.adjusted(6, 4, -6, -r.height() * 0.40))

        # Inner highlight arc
        painter.setPen(QPen(QColor(255, 255, 255, 130 if self._dark_mode else 230), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(r.adjusted(3, 3, -3, -3), 35 * 16, 110 * 16)

        if self._mode == "wordmark":
            painter.setPen(QColor("#FFFFFF" if self._dark_mode else "#1B1E24"))
            font = QFont("Inter", max(24, int(self._size * 0.21)), QFont.Weight.DemiBold)
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -1.8)
            painter.setFont(font)
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, "nova")
        elif self._mode == "wave" or (self._mode == "mic" and self._listening):
            bar_count = 9
            bar_w = max(4, int(self._size * 0.032))
            gap = max(4, int(self._size * 0.025))
            total_w = bar_count * bar_w + (bar_count - 1) * gap
            start_x = (self.width() - total_w) / 2.0
            max_h = self._size * 0.40
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#FFFFFF" if self._dark_mode else "#1F6FEB"))
            for i in range(bar_count):
                amp = self._bars[i] if i < len(self._bars) else 0.2
                bh = max(8.0, min(max_h, max_h * (0.18 + 0.82 * amp)))
                bx = start_x + i * (bar_w + gap)
                by = (self.height() - bh) / 2.0
                painter.drawRoundedRect(QRectF(bx, by, bar_w, bh), bar_w / 2.0, bar_w / 2.0)
        else:
            icon_size = max(32, int(self._size * 0.34))
            pm = load_svg_pixmap("mic_orb", size=icon_size, dark_mode=self._dark_mode)
            x = int((self.width() - icon_size) / 2)
            y = int((self.height() - icon_size) / 2)
            painter.drawPixmap(x, y, pm)


class PillWaveformWidget(QWidget):
    """7-bar Nova Pill waveform rendering all 6 visual states from Figma Nova Pill · Keadaan."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._state = "idle"
        self._levels = [0.0] * 7
        self._phase = 0.0
        self.setFixedSize(44, 32)
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._tick_anim)

    def set_state(self, state: str) -> None:
        self._state = state
        if state == "thinking":
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            self._anim_timer.stop()
        if state in ("idle", "uac"):
            self._levels = [0.0] * 7
        self.update()

    def set_levels(self, levels: list[float]) -> None:
        if len(levels) >= 7:
            self._levels = [max(0.0, min(1.0, float(v))) for v in levels[:7]]
            self.update()

    def _tick_anim(self) -> None:
        self._phase = (self._phase + 0.14) % math.tau
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        bar_w = 3.0
        gap = 3.0
        total_w = 7 * bar_w + 6 * gap
        start_x = (self.width() - total_w) / 2.0
        cy = self.height() / 2.0

        if self._state == "waiting_approval":
            painter.setBrush(QColor(255, 255, 255, 90))
            for i in range(6):
                bx = start_x + i * (bar_w + gap)
                painter.drawRoundedRect(QRectF(bx, cy - 1.0, bar_w, 2.0), 1.0, 1.0)
            painter.setBrush(QColor("#F5B73D"))
            painter.drawEllipse(QRectF(start_x + 6 * (bar_w + gap) - 1.5, cy - 3.0, 6.0, 6.0))
            return

        if self._state == "error":
            for i in range(7):
                bx = start_x + i * (bar_w + gap)
                color = QColor("#FF6B6B") if i < 3 else QColor("#FFFFFF")
                painter.setBrush(color)
                painter.drawRoundedRect(QRectF(bx, cy - 1.0, bar_w, 2.0), 1.0, 1.0)
            return

        if self._state == "idle":
            painter.setBrush(QColor(255, 255, 255, 89))
            for i in range(7):
                bx = start_x + i * (bar_w + gap)
                painter.drawRoundedRect(QRectF(bx, cy - 1.0, bar_w, 2.0), 1.0, 1.0)
            return

        if self._state == "thinking":
            painter.setBrush(QColor(255, 255, 255, 185))
            for i in range(7):
                wave = 0.5 + 0.5 * math.sin(self._phase + i * 0.7)
                bh = 7.0 + wave * 6.0
                bx = start_x + i * (bar_w + gap)
                painter.drawRoundedRect(QRectF(bx, cy - bh / 2.0, bar_w, bh), 1.5, 1.5)
            return

        color = QColor("#FFFFFF") if self._state == "listening" else QColor("#D5E4FF")
        painter.setBrush(color)
        for i in range(7):
            amp = self._levels[i]
            bh = max(4.0, min(24.0, 4.0 + amp * 20.0))
            bx = start_x + i * (bar_w + gap)
            painter.drawRoundedRect(QRectF(bx, cy - bh / 2.0, bar_w, bh), 1.5, 1.5)


def make_divider() -> QFrame:
    """1px subtle horizontal separator line inside glass cards."""
    line = QFrame()
    line.setProperty("dividerLine", True)
    line.setFixedHeight(1)
    return line


class GlassIconBadge(QFrame):
    """Circular Liquid Glass icon badge matching Figma list rows, auto-updating on theme switches."""

    def __init__(
        self, icon_name: str, palette: ThemePalette, size: int = 40, icon_size: int = 18
    ) -> None:
        super().__init__()
        self._icon_name = icon_name
        self._size = size
        self._icon_size = icon_size
        self.setFixedSize(size, size)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._lbl = QLabel()
        self._lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl.setStyleSheet("background: transparent; border: none;")
        lay.addWidget(self._lbl)
        self.apply_palette(palette)

    def apply_palette(self, palette: ThemePalette) -> None:
        self.setStyleSheet(
            f"GlassIconBadge {{ background: {palette.card_subtle_bg}; border: 1px solid {palette.card_border}; border-radius: {self._size // 2}px; }}"
        )
        self._lbl.setStyleSheet("background: transparent; border: none;")
        self._lbl.setPixmap(load_svg_pixmap(self._icon_name, size=self._icon_size, dark_mode=(palette.mode == "dark")))


def make_icon_badge(icon_name: str, palette: ThemePalette, size: int = 40, icon_size: int = 18) -> GlassIconBadge:
    """Circular Liquid Glass icon badge matching Figma list rows."""
    return GlassIconBadge(icon_name, palette, size=size, icon_size=icon_size)


class LiquidSegmentedControl(GlassCard):
    """Horizontal segmented pill with slowly flowing, bouncy Liquid Glass sliding indicator."""

    changed = Signal(str)

    def __init__(
        self,
        options: list[str],
        initial: str,
        palette: ThemePalette,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__("inner", parent)
        self._options = list(options)
        self._palette = palette
        self._current = initial if initial in self._options else self._options[0]
        self._buttons: dict[str, QPushButton] = {}
        self._ind_x = 4.0
        self._ind_w = 0.0

        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        for opt in self._options:
            btn = QPushButton(opt)
            btn.setFixedHeight(32)
            btn.setMinimumWidth(0)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, v=opt: self._on_clicked(v))
            self._buttons[opt] = btn
            lay.addWidget(btn, 1)

        curve = QEasingCurve(QEasingCurve.Type.OutBack)
        curve.setOvershoot(1.55)
        self._anim_x = QPropertyAnimation(self, b"indicatorX", self)
        self._anim_x.setDuration(420)
        self._anim_x.setEasingCurve(curve)

        self._anim_w = QPropertyAnimation(self, b"indicatorW", self)
        self._anim_w.setDuration(420)
        self._anim_w.setEasingCurve(curve)

        self._group = QParallelAnimationGroup(self)
        self._group.addAnimation(self._anim_x)
        self._group.addAnimation(self._anim_w)
        self._sync_button_styles()

    def get_indicator_x(self) -> float:
        return self._ind_x

    def set_indicator_x(self, val: float) -> None:
        self._ind_x = val
        self.update()

    indicatorX = Property(float, get_indicator_x, set_indicator_x)

    def get_indicator_w(self) -> float:
        return self._ind_w

    def set_indicator_w(self, val: float) -> None:
        self._ind_w = val
        self.update()

    indicatorW = Property(float, get_indicator_w, set_indicator_w)

    def _on_clicked(self, val: str) -> None:
        if val != self._current:
            self.set_active(val, animate=True)
            self.changed.emit(val)
        else:
            self.changed.emit(val)

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        max_label = max((fm.horizontalAdvance(opt) for opt in self._options), default=48)
        seg_w = max(72, max_label + 28)
        n = len(self._options)
        return QSize(seg_w * n + 4 * max(0, n - 1) + 8, 40)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        max_label = max((fm.horizontalAdvance(opt) for opt in self._options), default=40)
        seg_w = max(56, max_label + 16)
        n = len(self._options)
        return QSize(seg_w * n + 4 * max(0, n - 1) + 8, 40)

    def set_active(self, val: str, animate: bool = True) -> None:
        """Select option and glide indicator with bouncy overshoot."""
        if val not in self._buttons:
            return
        g = self._buttons[val].geometry()
        if (
            val == self._current
            and self._ind_w > 0
            and g.width() > 0
            and abs(self._ind_x - float(g.x())) < 0.5
            and abs(self._ind_w - float(g.width())) < 0.5
            and self._group.state() != QParallelAnimationGroup.State.Running
        ):
            return
        self._current = val
        self._sync_button_styles()
        btn = self._buttons[val]
        g = btn.geometry()
        if g.width() <= 0:
            QTimer.singleShot(0, lambda v=val: self.set_active(v, animate=False))
            return
        if not animate or not self.isVisible() or self._ind_w <= 0.0:
            self._group.stop()
            self._ind_x = float(g.x())
            self._ind_w = float(g.width())
            self.update()
            return
        self._group.stop()
        self._anim_x.setStartValue(self._ind_x)
        self._anim_x.setEndValue(float(g.x()))
        self._anim_w.setStartValue(self._ind_w)
        self._anim_w.setEndValue(float(g.width()))
        self._group.start()

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._sync_button_styles()
        self.update()

    def _sync_button_styles(self) -> None:
        for opt, btn in self._buttons.items():
            active = opt == self._current
            col = "#FFFFFF" if active else self._palette.text_secondary
            fw = "600" if active else "500"
            btn.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; border-radius: 16px; "
                f"padding: 0px 4px; margin: 0px; font-size: 12px; font-weight: {fw}; color: {col}; "
                f"outline: none; text-align: center; }}"
                f"QPushButton:hover {{ color: {self._palette.text_primary if not active else '#FFFFFF'}; }}"
            )

    def _snap_to_current(self) -> None:
        if self._group.state() != QParallelAnimationGroup.State.Running:
            self.set_active(self._current, animate=False)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.layout() is not None:
            self.layout().activate()
        self.set_active(self._current, animate=False)
        QTimer.singleShot(0, self._snap_to_current)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.layout() is not None:
            self.layout().activate()
        self._group.stop()
        self.set_active(self._current, animate=False)
        QTimer.singleShot(0, self._snap_to_current)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._ind_w <= 0.0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = max(24.0, float(self.height() - 8))
        rect = QRectF(self._ind_x + 0.5, 4.5, max(8.0, self._ind_w - 1.0), h - 1.0)
        rad = rect.height() / 2.0
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(74, 92, 245, 232))
        grad.setColorAt(0.55, QColor(58, 70, 230, 215))
        grad.setColorAt(1.0, QColor(45, 58, 210, 228))
        painter.setBrush(QBrush(grad))
        painter.setPen(QPen(QColor(255, 255, 255, 118), 1.0))
        painter.drawRoundedRect(rect, rad, rad)
        # Specular liquid sheen at top edge of pill
        painter.setPen(QPen(QColor(255, 255, 255, 155), 1.0))
        painter.drawLine(
            int(rect.left() + rad),
            int(rect.top() + 1.0),
            int(rect.right() - rad),
            int(rect.top() + 1.0),
        )


def _exclude_from_capture(widget: QWidget) -> None:
    """Keep Nova's own overlay/Pill out of screen captures (WDA_EXCLUDEFROMCAPTURE)."""
    try:
        from PySide6.QtWidgets import QApplication

        if QApplication.platformName() != "windows":
            return
        from ..system.desktop_controller import exclude_hwnd_from_capture

        exclude_hwnd_from_capture(int(widget.winId()))
    except Exception:
        pass


class NovaCursorOverlay(QWidget):
    """Nova's own animated cursor: glowing pointer, click ripples, annotation boxes, and action label.

    Runs as a full-virtual-screen transparent click-through overlay so the cursor
    can glide smoothly across windows without moving a tiny window every frame.
    """

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._accent = QColor(58, 70, 230)
        self._origin_x = 0
        self._origin_y = 0
        self._sync_geometry()
        self._annotations: list[dict[str, Any]] = []
        self._annotation_label = ""
        _exclude_from_capture(self)

        self._cursor_visible = False
        self._pos = QPointF(0.0, 0.0)
        self._from = QPointF(0.0, 0.0)
        self._to = QPointF(0.0, 0.0)
        self._glide_start = 0.0
        self._glide_ms = 0
        self._gliding = False
        self._label = "Nova"
        self._pulses: list[tuple[float, float, float, str]] = []

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(16)
        self._tick_timer.timeout.connect(self._tick)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide_cursor)

    def _sync_geometry(self) -> None:
        from ..system.desktop_controller import virtual_screen_rect

        try:
            x, y, w, h = virtual_screen_rect()
        except Exception:
            x, y, w, h = 0, 0, 1920, 1080
        w = max(1, int(w))
        h = max(1, int(h))
        if (x, y, w, h) != (self._origin_x, self._origin_y, self.width(), self.height()):
            self._origin_x, self._origin_y = int(x), int(y)
            self.setGeometry(int(x), int(y), w, h)

    def set_accent_name(self, accent_name: str) -> None:
        from .pill import accent_rgb

        r, g, b = accent_rgb(accent_name)
        self._accent = QColor(r, g, b)
        self.update()

    def show_at(self, px: int, py: int, auto_hide_ms: int = 1600) -> None:
        """Legacy helper: jump the Nova cursor to (px, py)."""
        self.glide_to(px, py, label="Nova", duration_ms=0)
        self._hide_timer.start(auto_hide_ms)

    def glide_to(self, px: int, py: int, label: str = "", duration_ms: int = 220) -> None:
        """Animate the Nova cursor to global screen pixel (px, py)."""
        self._sync_geometry()
        now = time.monotonic()
        target = QPointF(float(px), float(py))
        if self._cursor_visible:
            start = self._current_pos(now)
        else:
            # Appear from the real pointer position for a natural first move.
            try:
                from ..system.desktop_controller import get_cursor_pos

                cx, cy = get_cursor_pos()
                if duration_ms <= 0:
                    start = target
                else:
                    start = QPointF(float(cx), float(cy))
                    if abs(start.x() - target.x()) + abs(start.y() - target.y()) > 900:
                        start = QPointF(target.x() - 24.0, target.y() - 16.0)
            except Exception:
                start = QPointF(target.x() - 24.0, target.y() - 16.0)
        self._from = QPointF(start)
        self._to = target
        self._pos = QPointF(start if duration_ms > 0 else target)
        self._glide_start = now
        self._glide_ms = max(0, int(duration_ms))
        dist = abs(target.x() - start.x()) + abs(target.y() - start.y())
        self._gliding = self._glide_ms > 0 and dist > 0.5
        self._label = (label or "Nova").strip()[:34] or "Nova"
        self._cursor_visible = True
        if not self.isVisible():
            self.show()
        self.raise_()
        if not self._tick_timer.isActive():
            self._tick_timer.start()
        self._hide_timer.start(max(3600, self._glide_ms + 3200))
        self.update()

    def pulse_click(self, px: int, py: int, button: str = "left") -> None:
        """Draw an expanding click ripple at global screen pixel (px, py)."""
        self._sync_geometry()
        self._pulses.append((float(px), float(py), time.monotonic(), str(button or "left")))
        if len(self._pulses) > 6:
            self._pulses = self._pulses[-6:]
        if not self._cursor_visible:
            self._cursor_visible = True
            self._pos = QPointF(float(px), float(py))
            self._from = QPointF(self._pos)
            self._to = QPointF(self._pos)
            self._gliding = False
        if not self.isVisible():
            self.show()
        self.raise_()
        if not self._tick_timer.isActive():
            self._tick_timer.start()
        self._hide_timer.start(2200)
        self.update()

    def set_action_label(self, label: str) -> None:
        self._label = (label or "Nova").strip()[:34] or "Nova"
        if self._cursor_visible:
            self.update()

    def set_annotations(self, boxes: list[dict[str, Any]], label: str = "", auto_hide_ms: int = 6500) -> None:
        """Draw highlight boxes ("tunjukkan saja") from [ymin, xmin, ymax, xmax] 0..1000 coordinates."""
        self._sync_geometry()
        self._annotations = [dict(b) for b in (boxes or []) if isinstance(b, dict)]
        self._annotation_label = (label or "").strip()[:56]
        if not self._annotations:
            self.update()
            return
        self._cursor_visible = False
        self._gliding = False
        self._pulses.clear()
        if not self.isVisible():
            self.show()
        self.raise_()
        self._hide_timer.start(max(1200, int(auto_hide_ms)))
        self.update()

    def clear_annotations(self) -> None:
        if self._annotations or self._annotation_label:
            self._annotations = []
            self._annotation_label = ""
            self.update()

    def hide_cursor(self) -> None:
        self._cursor_visible = False
        self._gliding = False
        self._pulses.clear()
        self._annotations = []
        self._annotation_label = ""
        self._tick_timer.stop()
        self._hide_timer.stop()
        self.hide()

    def _current_pos(self, now: float) -> QPointF:
        if self._gliding and self._glide_ms > 0:
            t = max(0.0, min(1.0, (now - self._glide_start) * 1000.0 / self._glide_ms))
            eased = 1.0 - (1.0 - t) ** 3
            return QPointF(
                self._from.x() + (self._to.x() - self._from.x()) * eased,
                self._from.y() + (self._to.y() - self._from.y()) * eased,
            )
        return self._pos

    def _tick(self) -> None:
        now = time.monotonic()
        if self._cursor_visible:
            self._pos = self._current_pos(now)
            if self._gliding and (now - self._glide_start) * 1000.0 >= self._glide_ms:
                self._gliding = False
                self._pos = QPointF(self._to)
        self._pulses = [p for p in self._pulses if (now - p[2]) < 0.42]
        if not self._gliding and not self._pulses:
            self._tick_timer.stop()
        self.update()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._tick_timer.stop()
        self._hide_timer.stop()
        super().closeEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self._cursor_visible and not self._pulses and not self._annotations:
            return
        now = time.monotonic()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ox, oy = float(self._origin_x), float(self._origin_y)
        r, g, b = self._accent.red(), self._accent.green(), self._accent.blue()

        # Annotation highlight boxes ("tunjukkan saja" mode)
        if self._annotations:
            try:
                from ..system.desktop_controller import primary_screen_size

                sw, sh = primary_screen_size()
            except Exception:
                sw, sh = 1920, 1080
            for box in self._annotations:
                coords = box.get("box_2d") or box.get("bbox") or []
                if not isinstance(coords, (list, tuple)) or len(coords) != 4:
                    continue
                try:
                    ymin, xmin, ymax, xmax = [float(v) for v in coords]
                except (TypeError, ValueError):
                    continue
                x1 = xmin / 1000.0 * sw - ox
                x2 = xmax / 1000.0 * sw - ox
                y1 = ymin / 1000.0 * sh - oy
                y2 = ymax / 1000.0 * sh - oy
                rect = QRectF(min(x1, x2), min(y1, y2), max(8.0, abs(x2 - x1)), max(8.0, abs(y2 - y1)))
                painter.setPen(QPen(QColor(r, g, b, 235), 2.4))
                painter.setBrush(QColor(r, g, b, 38))
                painter.drawRoundedRect(rect, 10.0, 10.0)
                blabel = str(box.get("label") or "").strip()
                if blabel:
                    painter.setFont(QFont("Inter", 9, QFont.Weight.DemiBold))
                    fm = painter.fontMetrics()
                    tw = float(fm.horizontalAdvance(blabel)) + 18.0
                    tag = QRectF(rect.left(), max(4.0, rect.top() - 26.0), tw, 22.0)
                    painter.setPen(QPen(QColor(r, g, b, 230), 1.0))
                    painter.setBrush(QColor(9, 11, 20, 238))
                    painter.drawRoundedRect(tag, 9.0, 9.0)
                    painter.setPen(QColor(255, 255, 255, 244))
                    painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, blabel)
            if self._annotation_label:
                painter.setFont(QFont("Inter", 10, QFont.Weight.DemiBold))
                fm = painter.fontMetrics()
                text = f"NOVA · {self._annotation_label}"
                tw = float(fm.horizontalAdvance(text)) + 30.0
                badge = QRectF(16.0, self.height() - 46.0, tw, 30.0)
                painter.setPen(QPen(QColor(r, g, b, 225), 1.0))
                painter.setBrush(QColor(9, 11, 20, 238))
                painter.drawRoundedRect(badge, 15.0, 15.0)
                painter.setPen(QColor(255, 255, 255, 244))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)

        # Expanding click ripples
        for px, py, t0, button in self._pulses:
            age = max(0.0, (now - t0) / 0.42)
            if age > 1.0:
                continue
            radius = 8.0 + 32.0 * age
            alpha = int(205 * (1.0 - age))
            col = QColor(self._accent)
            if button == "right":
                col = QColor("#F5B73D")
            elif button == "middle":
                col = QColor("#3DD68C")
            col.setAlpha(max(0, alpha))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(col, 2.4))
            painter.drawEllipse(QPointF(px - ox, py - oy), radius, radius)

        if not self._cursor_visible:
            return

        x = self._pos.x() - ox
        y = self._pos.y() - oy

        # Soft electric-blue glow halo
        glow = QRadialGradient(QPointF(x, y), 34.0)
        glow.setColorAt(0.0, QColor(r, g, b, 125))
        glow.setColorAt(0.55, QColor(r, g, b, 46))
        glow.setColorAt(1.0, QColor(r, g, b, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(QPointF(x, y), 34.0, 34.0)

        # Pointer arrow (tip at cursor position)
        pts = [
            (0.0, 0.0), (0.0, 23.0), (5.6, 17.6), (9.4, 26.4),
            (13.0, 24.8), (9.2, 16.2), (16.4, 15.8),
        ]
        poly = QPolygonF([QPointF(x + dx * 1.05, y + dy * 1.05) for dx, dy in pts])
        shadow_poly = QPolygonF([QPointF(x + dx * 1.05 + 1.6, y + dy * 1.05 + 2.6) for dx, dy in pts])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 95))
        painter.drawPolygon(shadow_poly)
        painter.setBrush(QColor(r, g, b, 245))
        painter.setPen(QPen(QColor(255, 255, 255, 238), 1.6))
        painter.drawPolygon(poly)

        # Action label badge beside the pointer
        label = self._label or "Nova"
        text = "NOVA" if label.lower() == "nova" else f"NOVA · {label}"
        painter.setFont(QFont("Inter", 9, QFont.Weight.DemiBold))
        fm = painter.fontMetrics()
        tw = float(fm.horizontalAdvance(text))
        bw = tw + 30.0
        bh = 25.0
        bx = x + 20.0
        by = y + 24.0
        if bx + bw > self.width() - 6.0:
            bx = max(6.0, x - bw - 12.0)
        if by + bh > self.height() - 6.0:
            by = max(6.0, y - bh - 12.0)
        badge = QRectF(bx, by, bw, bh)
        painter.setPen(QPen(QColor(r, g, b, 215), 1.0))
        painter.setBrush(QColor(9, 11, 20, 234))
        painter.drawRoundedRect(badge, 12.0, 12.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(r, g, b, 255))
        painter.drawEllipse(QPointF(bx + 11.0, by + bh / 2.0), 3.2, 3.2)
        painter.setPen(QColor(255, 255, 255, 242))
        painter.drawText(
            QRectF(bx + 18.0, by, bw - 20.0, bh),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            text,
        )


class NovaGlassDialog(QDialog):
    """Unified Liquid Glass modal shell matching Figma Nova cards, glows, typography, and pill buttons."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        icon_name: str = "settings",
        palette: Optional[ThemePalette] = None,
        width: int = 560,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        from .theme import build_palette

        self._palette = palette or build_palette("dark", GlassCard._GLOBAL_GLASS_EFFECT)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.setStyleSheet(build_app_stylesheet(self._palette))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(12)

        self.card = GlassCard("card")
        self.card_lay = QVBoxLayout(self.card)
        self.card_lay.setContentsMargins(24, 22, 24, 22)
        self.card_lay.setSpacing(14)

        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        hdr.addWidget(make_icon_badge(icon_name, self._palette, size=42, icon_size=19))
        hcol = QVBoxLayout()
        hcol.setSpacing(2)
        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 20px; font-weight: 600; letter-spacing: -0.4px;")
        hcol.addWidget(t_lbl)
        if subtitle:
            s_lbl = QLabel(subtitle)
            s_lbl.setWordWrap(True)
            s_lbl.setStyleSheet(f"font-size: 13px; color: {self._palette.text_secondary};")
            hcol.addWidget(s_lbl)
        hdr.addLayout(hcol, 1)
        self.card_lay.addLayout(hdr)
        self.card_lay.addWidget(make_divider())

        self.body_lay = QVBoxLayout()
        self.body_lay.setSpacing(12)
        self.card_lay.addLayout(self.body_lay, 1)

        self._notice_lbl = QLabel()
        self._notice_lbl.setWordWrap(True)
        self._notice_lbl.hide()
        self.card_lay.addWidget(self._notice_lbl)

        self.footer_lay = QHBoxLayout()
        self.footer_lay.setSpacing(10)
        self.card_lay.addLayout(self.footer_lay)
        outer.addWidget(self.card)

    def show_notice(self, message: str, ok: bool = True) -> None:
        """Display crisp status feedback directly inside the Liquid Glass dialog."""
        accent = self._palette.success if ok else self._palette.warning
        self._notice_lbl.setText(message)
        self._notice_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 500; color: {accent}; "
            f"background: {self._palette.card_subtle_bg}; border: 1px solid {accent}; "
            f"border-radius: 14px; padding: 10px 14px;"
        )
        self._notice_lbl.show()

    @staticmethod
    def make_pill_button(text: str, *, primary: bool = True, height: int = 44) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("primaryBtn" if primary else "secondaryBtn", True)
        if height <= 38:
            btn.setProperty("pillSm", True)
        btn.setFixedHeight(height)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(self._palette.bg))
        w = float(self.width())
        h = float(self.height())
        a1 = 105 if self._palette.mode == "dark" else 42
        g = QRadialGradient(w * 0.85, h * 0.12, max(w, h) * 0.55)
        g.setColorAt(0.0, QColor(58, 70, 230, a1))
        g.setColorAt(0.6, QColor(58, 70, 230, int(a1 * 0.25)))
        g.setColorAt(1.0, QColor(58, 70, 230, 0))
        painter.fillRect(self.rect(), QBrush(g))
