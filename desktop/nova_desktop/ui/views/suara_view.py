"""Asisten suara desktop screen matching Figma 03 · Asisten suara aesthetics."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..icons import load_svg_icon
from ..theme import ThemePalette
from ..widgets import GlassCard, NovaGlassOrb


class SuaraView(QWidget):
    """Voice & chat assistant panel with Liquid Glass Orb, live transcript, and conversation bubbles."""

    voice_toggle_requested = Signal()
    stop_requested = Signal()
    message_submitted = Signal(str)
    live_view_requested = Signal()
    duplex_requested = Signal()

    def __init__(self, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._listening = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 28)
        outer.setSpacing(22)

        header = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(4)
        t_lbl = QLabel("Asisten suara")
        t_lbl.setStyleSheet("font-size: 34px; font-weight: 600; letter-spacing: -1px;")
        s_lbl = QLabel("Ucapkan perintah dalam bahasa Indonesia atau Inggris, atau ketik langsung.")
        s_lbl.setStyleSheet(f"font-size: 15px; color: {palette.text_secondary};")
        t_col.addWidget(t_lbl)
        t_col.addWidget(s_lbl)
        header.addLayout(t_col, 1)

        self._state_badge = QPushButton("Siap mendengarkan")
        self._state_badge.setProperty("chipBtn", True)
        self._state_badge.setFixedHeight(36)
        header.addWidget(self._state_badge)
        self._live_btn = QPushButton("  Live View")
        self._live_btn.setProperty("secondaryBtn", True)
        self._live_btn.setFixedHeight(36)
        self._live_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._live_btn.setToolTip("Lihat aliran layar desktop dan kendali kursor Nova secara langsung")
        self._live_btn.setIcon(load_svg_icon("monitor", size=16, dark_mode=(palette.mode == "dark")))
        self._live_btn.clicked.connect(self.live_view_requested.emit)
        self._live_btn.hide()
        header.addWidget(self._live_btn)
        outer.addLayout(header)

        cols = QHBoxLayout()
        cols.setSpacing(24)

        # Left Voice Stage Card
        stage = GlassCard("hero")
        stage.setFixedWidth(430)
        s_lay = QVBoxLayout(stage)
        s_lay.setContentsMargins(28, 28, 28, 28)
        s_lay.setSpacing(18)
        s_lay.addStretch(1)

        self.orb = NovaGlassOrb(size=220, mode="wave", dark_mode=(palette.mode == "dark"))
        self.orb.clicked.connect(self.voice_toggle_requested.emit)
        s_lay.addWidget(self.orb, alignment=Qt.AlignmentFlag.AlignCenter)

        self._status_title = QLabel("Nova siap")
        self._status_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status_title.setStyleSheet("font-size: 26px; font-weight: 600;")
        s_lay.addWidget(self._status_title)

        self._transcript_box = GlassCard("inner")
        t_box_lay = QVBoxLayout(self._transcript_box)
        t_box_lay.setContentsMargins(16, 14, 16, 14)
        t_box_lay.setSpacing(6)
        t_head = QLabel("TRANSKRIP LANGSUNG")
        t_head.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {palette.text_muted}; letter-spacing: 0.8px;")
        self._transcript_lbl = QLabel("Tekan Mulai bicara atau Shift+Ctrl+Alt untuk berbicara.")
        self._transcript_lbl.setWordWrap(True)
        self._transcript_lbl.setStyleSheet("font-size: 15px;")
        t_box_lay.addWidget(t_head)
        t_box_lay.addWidget(self._transcript_lbl)
        s_lay.addWidget(self._transcript_box)

        self._controller_lbl = QLabel("Kursor & Live View Nova siap saat Nova mengendalikan layar.")
        self._controller_lbl.setWordWrap(True)
        self._controller_lbl.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        s_lay.addWidget(self._controller_lbl)

        self._talk_btn = QPushButton("  Mulai bicara")
        self._talk_btn.setProperty("primaryBtn", True)
        self._talk_btn.setFixedHeight(48)
        self._talk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._talk_btn.setIcon(load_svg_icon("mic_btn", size=18, dark_mode=True))
        self._talk_btn.clicked.connect(self.voice_toggle_requested.emit)

        self._stop_btn = QPushButton("  Hentikan suara / tugas")
        self._stop_btn.setProperty("secondaryBtn", True)
        self._stop_btn.setFixedHeight(46)
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setIcon(load_svg_icon("stop", size=16, dark_mode=(palette.mode == "dark")))
        self._stop_btn.clicked.connect(self.stop_requested.emit)

        row = QHBoxLayout()
        row.addWidget(self._talk_btn)
        self.duplex_btn = QPushButton("Percakapan Live")
        self.duplex_btn.setProperty("secondaryBtn", True)
        self.duplex_btn.setFixedHeight(48)
        self.duplex_btn.setToolTip("Percakapan suara dua arah dengan Gemini Live")
        self.duplex_btn.clicked.connect(self.duplex_requested.emit)
        row.addWidget(self.duplex_btn)
        s_lay.addLayout(row)
        s_lay.addWidget(self._stop_btn)
        s_lay.addStretch(1)
        cols.addWidget(stage)

        # Right Chat Thread Card
        chat_card = GlassCard("card")
        c_lay = QVBoxLayout(chat_card)
        c_lay.setContentsMargins(24, 22, 24, 22)
        c_lay.setSpacing(14)

        c_title = QLabel("Percakapan")
        c_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        c_lay.addWidget(c_title)

        self._msg_container = QWidget()
        self._msg_container.setStyleSheet("background: transparent;")
        self._msg_lay = QVBoxLayout(self._msg_container)
        self._msg_lay.setContentsMargins(0, 0, 6, 0)
        self._msg_lay.setSpacing(10)
        self._msg_lay.addStretch(1)

        self._scroll = QScrollArea()
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._scroll.setWidgetResizable(True)
        self._scroll.setWidget(self._msg_container)
        c_lay.addWidget(self._scroll, 1)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self._input = QLineEdit()
        self._input.setPlaceholderText("Ketik pesan untuk Nova...")
        self._input.returnPressed.connect(self._send_text)
        send_btn = QPushButton("Kirim")
        send_btn.setProperty("primaryBtn", True)
        send_btn.setFixedHeight(44)
        send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        send_btn.clicked.connect(self._send_text)
        input_row.addWidget(self._input, 1)
        input_row.addWidget(send_btn)
        c_lay.addLayout(input_row)

        cols.addWidget(chat_card, 1)
        outer.addLayout(cols, 1)

    def _send_text(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self.message_submitted.emit(text)

    def set_voice_state(self, state: str, transcript: str = "", levels: Optional[list[float]] = None) -> None:
        labels = {
            "idle": ("Nova siap", "Siap mendengarkan"),
            "listening": ("Nova mendengarkan", "● Mendengarkan"),
            "thinking": ("Nova berpikir...", "Memproses perintah"),
            "speaking": ("Nova berbicara", "Memutar suara"),
            "waiting_approval": ("Menunggu persetujuan", "Setujui / Tolak"),
            "uac": ("Windows minta izin", "Cek laptop"),
            "error": ("Suara belum jelas", "Coba ulangi"),
        }
        title, badge = labels.get(state, ("Nova siap", "Siap"))
        self._status_title.setText(title)
        self._state_badge.setText(badge)
        self.orb.set_listening(state in ("listening", "speaking"))
        if levels:
            self.orb.set_levels(levels)
        if transcript:
            self._transcript_lbl.setText(f"“{transcript}”")
        self._talk_btn.setText("  Selesai bicara" if state == "listening" else "  Mulai bicara")

    def refresh_messages(self, messages: list[dict]) -> None:
        while self._msg_lay.count():
            item = self._msg_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not messages:
            empty = QLabel("Belum ada percakapan. Mulai dengan suara atau ketik di bawah.")
            empty.setStyleSheet(f"font-size: 13px; color: {self._palette.text_muted}; padding: 14px 0;")
            self._msg_lay.addWidget(empty)
        else:
            for msg in messages:
                is_user = msg.get("role") == "user"
                bubble = GlassCard("inner" if is_user else "subtle")
                bubble.set_highlighted(is_user)
                b_lay = QVBoxLayout(bubble)
                b_lay.setContentsMargins(16, 12, 16, 12)
                who = QLabel("Alvin" if is_user else "Nova")
                who.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {self._palette.text_muted};")
                body = QLabel(msg.get("content", ""))
                body.setWordWrap(True)
                body.setStyleSheet("font-size: 14px;")
                b_lay.addWidget(who)
                b_lay.addWidget(body)
                self._msg_lay.addWidget(bubble)
        self._msg_lay.addStretch(1)
        sb = self._scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def set_controller_status(self, text: str) -> None:
        """Show what Nova's cursor/controller is doing (empty restores idle hint)."""
        clean = (text or "").strip()
        if clean:
            self._controller_lbl.setText(f"Kursor Nova: {clean}")
        else:
            self._controller_lbl.setText("Kursor & Live View Nova siap saat Nova mengendalikan layar.")

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        is_dark = palette.mode == "dark"
        self.orb.set_dark_mode(is_dark)
        self._stop_btn.setIcon(load_svg_icon("stop", size=16, dark_mode=is_dark))
        self._live_btn.setIcon(load_svg_icon("monitor", size=16, dark_mode=is_dark))
        self._controller_lbl.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
