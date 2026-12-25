"""Desktop · 01 Masuk screen matching Figma node 3:135."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..icons import load_svg_icon, load_svg_pixmap
from ..theme import ThemePalette
from ..widgets import GlassCard, NovaGlassOrb


class MasukView(QWidget):
    """Split-panel sign-in view matching Desktop · 01 Masuk."""

    google_login_clicked = Signal()
    local_mode_clicked = Signal()

    def __init__(self, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._status_msg = ""

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left Brand Panel
        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(64, 48, 48, 48)
        left_lay.setSpacing(24)

        brand = QLabel("NOVA")
        brand.setStyleSheet("font-size: 22px; font-weight: 600; letter-spacing: 4px;")
        left_lay.addWidget(brand)
        left_lay.addStretch(1)

        hero_row = QHBoxLayout()
        hero_row.setSpacing(44)
        text_col = QVBoxLayout()
        text_col.setSpacing(14)

        self._headline = QLabel("Hari lebih\ntertata.")
        self._headline.setStyleSheet("font-size: 62px; font-weight: 600; letter-spacing: -2px;")
        self._subtitle = QLabel(
            "Pantau tugas, atur rutinitas, dan kendalikan desktop dari ponsel."
        )
        self._subtitle.setWordWrap(True)
        self._subtitle.setStyleSheet(f"font-size: 17px; color: {palette.text_secondary};")
        text_col.addWidget(self._headline)
        text_col.addWidget(self._subtitle)
        hero_row.addLayout(text_col, 1)

        self.orb = NovaGlassOrb(size=270, mode="wordmark", dark_mode=(palette.mode == "dark"))
        hero_row.addWidget(self.orb, alignment=Qt.AlignmentFlag.AlignCenter)
        left_lay.addLayout(hero_row)
        left_lay.addStretch(1)

        cap_row = QHBoxLayout()
        cap_row.setSpacing(16)
        self._themed_pixmaps: list[tuple[QLabel, str, int]] = []
        for icon_name, title, desc in (
            ("mail_lg", "Gmail", "Ringkas email penting"),
            ("chat_lg", "WhatsApp", "Tangkap tugas dari chat"),
            ("calendar_lg", "Kalender", "Selalu minta izin dulu"),
        ):
            card = GlassCard("subtle")
            clay = QVBoxLayout(card)
            clay.setContentsMargins(20, 18, 20, 18)
            clay.setSpacing(8)
            ico = QLabel()
            ico.setPixmap(load_svg_pixmap(icon_name, size=24, dark_mode=(palette.mode == "dark")))
            self._themed_pixmaps.append((ico, icon_name, 24))
            t_lbl = QLabel(title)
            t_lbl.setStyleSheet("font-size: 16px; font-weight: 600;")
            d_lbl = QLabel(desc)
            d_lbl.setStyleSheet(f"font-size: 13px; color: {palette.text_secondary};")
            clay.addWidget(ico)
            clay.addWidget(t_lbl)
            clay.addWidget(d_lbl)
            cap_row.addWidget(card, 1)
        left_lay.addLayout(cap_row)
        root.addWidget(left, 1)

        # Right Auth Panel
        right = QFrame()
        right.setObjectName("AuthRightPanel")
        right.setFixedWidth(500)
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(52, 52, 52, 52)
        right_lay.setSpacing(16)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        m_ico = QLabel()
        m_ico.setPixmap(load_svg_pixmap("monitor", size=18, dark_mode=(palette.mode == "dark")))
        self._themed_pixmaps.append((m_ico, "monitor", 18))
        m_txt = QLabel("Desktop Alvin siap menerima perintah")
        m_txt.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {palette.text_secondary};")
        status_row.addWidget(m_ico)
        status_row.addWidget(m_txt, 1)
        right_lay.addLayout(status_row)
        right_lay.addStretch(1)

        login_title = QLabel("Masuk ke Nova")
        login_title.setStyleSheet("font-size: 36px; font-weight: 600; letter-spacing: -1px;")
        login_desc = QLabel(
            "Gunakan akun Google untuk melanjutkan. Data tersimpan privat di Supabase milikmu."
        )
        login_desc.setWordWrap(True)
        login_desc.setStyleSheet(f"font-size: 15px; color: {palette.text_secondary};")

        self.google_btn = QPushButton("  Lanjutkan dengan Google")
        self.google_btn.setProperty("googleBtn", True)
        self.google_btn.setFixedHeight(56)
        self.google_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.google_btn.setIcon(
            load_svg_icon("google", size=20, dark_mode=True)  # keep Google brand colors
        )
        self.google_btn.clicked.connect(self.google_login_clicked.emit)

        self._status_lbl = QLabel()
        self._status_lbl.setWordWrap(True)
        self._status_lbl.setStyleSheet(f"font-size: 13px; color: {palette.warning};")
        self._status_lbl.hide()

        self.local_btn = QPushButton("Masuk mode desktop lokal (offline)")
        self.local_btn.setProperty("secondaryBtn", True)
        self.local_btn.setProperty("pillLg", True)
        self.local_btn.setFixedHeight(52)
        self.local_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.local_btn.clicked.connect(self.local_mode_clicked.emit)

        right_lay.addWidget(login_title)
        right_lay.addWidget(login_desc)
        right_lay.addSpacing(8)
        right_lay.addWidget(self.google_btn)
        right_lay.addWidget(self._status_lbl)
        right_lay.addWidget(self.local_btn)
        right_lay.addStretch(1)

        sec_card = GlassCard("inner")
        sec_lay = QHBoxLayout(sec_card)
        sec_lay.setContentsMargins(18, 16, 18, 16)
        sec_lay.setSpacing(12)
        s_ico = QLabel()
        s_ico.setPixmap(load_svg_pixmap("shield_lg", size=22, dark_mode=(palette.mode == "dark")))
        self._themed_pixmaps.append((s_ico, "shield_lg", 22))
        s_txt = QLabel(
            "Nova selalu menunggu persetujuanmu sebelum mengubah kalender atau berkas."
        )
        s_txt.setWordWrap(True)
        s_txt.setStyleSheet(f"font-size: 13px; color: {palette.text_secondary};")
        sec_lay.addWidget(s_ico)
        sec_lay.addWidget(s_txt, 1)
        right_lay.addWidget(sec_card)

        root.addWidget(right)

    def set_status_message(self, message: str) -> None:
        if message:
            self._status_lbl.setText(message)
            self._status_lbl.show()
        else:
            self._status_lbl.hide()

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        is_dark = palette.mode == "dark"
        self.orb.set_dark_mode(is_dark)
        for lbl, icon_name, sz in self._themed_pixmaps:
            lbl.setPixmap(load_svg_pixmap(icon_name, size=sz, dark_mode=is_dark))
        self._subtitle.setStyleSheet(f"font-size: 17px; color: {palette.text_secondary};")
