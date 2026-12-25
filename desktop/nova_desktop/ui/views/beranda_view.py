"""Desktop · 02 Beranda screen matching Figma node 3:181."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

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

from ..icons import load_svg_icon, load_svg_pixmap
from ..theme import ThemePalette
from ..widgets import GlassCard, NovaGlassOrb, make_divider, make_icon_badge


class BerandaView(QWidget):
    """Home overview: voice hero card, 3 summary cards, attention & briefing cards."""

    voice_toggle_requested = Signal()
    prompt_submitted = Signal(str)
    open_tasks_requested = Signal()
    open_modes_requested = Signal()

    def __init__(self, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._listening = False
        self._stat_icons: list[tuple[QLabel, str]] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 28)
        outer.setSpacing(22)

        # Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self._greeting_lbl = QLabel("Pagi, Alvin.")
        self._greeting_lbl.setStyleSheet("font-size: 34px; font-weight: 600; letter-spacing: -1px;")
        self._date_lbl = QLabel(self._format_date_subtitle())
        self._date_lbl.setStyleSheet(f"font-size: 15px; color: {palette.text_secondary};")
        title_col.addWidget(self._greeting_lbl)
        title_col.addWidget(self._date_lbl)
        header.addLayout(title_col, 1)

        self._status_pill = QPushButton("Desktop online")
        self._status_pill.setProperty("primaryBtn", True)
        self._status_pill.setProperty("pillSm", True)
        self._status_pill.setFixedHeight(36)
        header.addWidget(self._status_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header)

        # Main 2 columns
        cols = QHBoxLayout()
        cols.setSpacing(22)

        # Left column (Hero + 3 summary cards)
        left_col = QVBoxLayout()
        left_col.setSpacing(22)

        hero = GlassCard("hero")
        hero_lay = QHBoxLayout(hero)
        hero_lay.setContentsMargins(32, 28, 32, 28)
        hero_lay.setSpacing(24)

        hero_text = QVBoxLayout()
        hero_text.setSpacing(14)

        kanal = QLabel("Kanal suara")
        kanal.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {palette.text_secondary};")
        hero_title = QLabel("Bicara ke Nova")
        hero_title.setStyleSheet("font-size: 38px; font-weight: 600; letter-spacing: -1.2px;")
        hero_sub = QLabel(
            "Beri perintah dengan suara atau teks, dari desktop maupun ponsel."
        )
        hero_sub.setWordWrap(True)
        hero_sub.setStyleSheet(f"font-size: 15px; color: {palette.text_secondary};")

        chips = QHBoxLayout()
        chips.setSpacing(10)
        for label, cmd in (
            ("Ringkas email", "Ringkas email penting hari ini"),
            ("Mode fokus", "Aktifkan mode Fokus belajar"),
            ("Riset topik", "Riset perkembangan AI minggu ini"),
        ):
            chip = QPushButton(label)
            chip.setProperty("chipBtn", True)
            chip.setFixedHeight(36)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, c=cmd: self.prompt_submitted.emit(c))
            chips.addWidget(chip)
        chips.addStretch(1)

        last_box = GlassCard("inner")
        last_lay = QVBoxLayout(last_box)
        last_lay.setContentsMargins(16, 14, 16, 14)
        last_lay.setSpacing(4)
        self._last_cmd_meta = QLabel("Perintah terakhir · Siap")
        self._last_cmd_meta.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        self._last_cmd_text = QLabel("“Nova, ringkas pesan penting hari ini.”")
        self._last_cmd_text.setWordWrap(True)
        self._last_cmd_text.setStyleSheet("font-size: 16px; font-weight: 500;")
        last_lay.addWidget(self._last_cmd_meta)
        last_lay.addWidget(self._last_cmd_text)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        self._speak_btn = QPushButton("  Mulai bicara")
        self._speak_btn.setProperty("primaryBtn", True)
        self._speak_btn.setFixedHeight(48)
        self._speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._speak_btn.setIcon(load_svg_icon("mic_btn", size=18, dark_mode=True))
        self._speak_btn.clicked.connect(self.voice_toggle_requested.emit)

        self._type_btn = QPushButton("  Ketik perintah")
        self._type_btn.setProperty("secondaryBtn", True)
        self._type_btn.setFixedHeight(48)
        self._type_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._type_btn.setIcon(load_svg_icon("keyboard", size=18, dark_mode=(palette.mode == "dark")))
        self._type_btn.clicked.connect(self._toggle_type_input)

        btn_row.addWidget(self._speak_btn)
        btn_row.addWidget(self._type_btn)
        btn_row.addStretch(1)

        self._inline_input_row = QWidget()
        in_lay = QHBoxLayout(self._inline_input_row)
        in_lay.setContentsMargins(0, 4, 0, 0)
        in_lay.setSpacing(8)
        self._prompt_input = QLineEdit()
        self._prompt_input.setPlaceholderText("Tulis perintah untuk Nova...")
        self._prompt_input.returnPressed.connect(self._submit_inline_prompt)
        send_btn = QPushButton("Kirim")
        send_btn.setProperty("primaryBtn", True)
        send_btn.setFixedHeight(44)
        send_btn.clicked.connect(self._submit_inline_prompt)
        in_lay.addWidget(self._prompt_input, 1)
        in_lay.addWidget(send_btn)
        self._inline_input_row.hide()

        hero_text.addWidget(kanal)
        hero_text.addWidget(hero_title)
        hero_text.addWidget(hero_sub)
        hero_text.addLayout(chips)
        hero_text.addWidget(last_box)
        hero_text.addLayout(btn_row)
        hero_text.addWidget(self._inline_input_row)

        self.orb = NovaGlassOrb(size=220, mode="mic", dark_mode=(palette.mode == "dark"))
        self.orb.clicked.connect(self.voice_toggle_requested.emit)

        hero_lay.addLayout(hero_text, 1)
        hero_lay.addWidget(self.orb, alignment=Qt.AlignmentFlag.AlignCenter)
        left_col.addWidget(hero, 1)

        # 3 Summary cards
        stats_row = QHBoxLayout()
        stats_row.setSpacing(20)
        self._mode_card, self._mode_val, self._mode_sub = self._make_stat_card(
            "moon", "Mode aktif", "Fokus belajar", "Jangan ganggu aktif"
        )
        self._desk_card, self._desk_val, self._desk_sub = self._make_stat_card(
            "monitor_card", "Desktop", "Online", "Layar tidak akan tidur"
        )
        self._queue_card, self._queue_val, self._queue_sub = self._make_stat_card(
            "tasks", "Antrean tugas", "0 berjalan", "0 menunggu persetujuan"
        )
        stats_row.addWidget(self._mode_card, 1)
        stats_row.addWidget(self._desk_card, 1)
        stats_row.addWidget(self._queue_card, 1)
        left_col.addLayout(stats_row)

        cols.addLayout(left_col, 1)

        # Right column (Perlu perhatian + Briefing harian)
        right_col = QVBoxLayout()
        right_col.setSpacing(22)

        self._attn_card = GlassCard("card")
        self._attn_card.setFixedWidth(360)
        attn_lay = QVBoxLayout(self._attn_card)
        attn_lay.setContentsMargins(22, 18, 22, 18)
        attn_lay.setSpacing(8)
        ah = QHBoxLayout()
        at = QLabel("Perlu perhatian")
        at.setStyleSheet("font-size: 18px; font-weight: 600;")
        self._attn_count = QLabel("00")
        self._attn_count.setStyleSheet(f"font-size: 12px; font-weight: 500; color: {palette.text_secondary};")
        ah.addWidget(at)
        ah.addStretch(1)
        ah.addWidget(self._attn_count)
        attn_lay.addLayout(ah)
        attn_lay.addWidget(make_divider())

        self._attn_list_widget = QWidget()
        self._attn_list_widget.setStyleSheet("background: transparent;")
        self._attn_list_lay = QVBoxLayout(self._attn_list_widget)
        self._attn_list_lay.setContentsMargins(0, 4, 0, 0)
        self._attn_list_lay.setSpacing(6)
        attn_scroll = QScrollArea()
        attn_scroll.setFrameShape(QFrame.Shape.NoFrame)
        attn_scroll.viewport().setStyleSheet("background: transparent;")
        attn_scroll.setWidgetResizable(True)
        attn_scroll.setWidget(self._attn_list_widget)
        attn_lay.addWidget(attn_scroll, 1)
        right_col.addWidget(self._attn_card, 1)

        self._brief_card = GlassCard("card")
        self._brief_card.setFixedWidth(360)
        brief_lay = QVBoxLayout(self._brief_card)
        brief_lay.setContentsMargins(22, 18, 22, 18)
        brief_lay.setSpacing(8)
        bh = QHBoxLayout()
        bt = QLabel("Briefing harian")
        bt.setStyleSheet("font-size: 18px; font-weight: 600;")
        self._brief_time = QLabel("07.00 WIB")
        self._brief_time.setStyleSheet(f"font-size: 12px; font-weight: 500; color: {palette.text_secondary};")
        bh.addWidget(bt)
        bh.addStretch(1)
        bh.addWidget(self._brief_time)
        brief_lay.addLayout(bh)
        brief_lay.addWidget(make_divider())

        self._brief_list_widget = QWidget()
        self._brief_list_widget.setStyleSheet("background: transparent;")
        self._brief_list_lay = QVBoxLayout(self._brief_list_widget)
        self._brief_list_lay.setContentsMargins(0, 4, 0, 0)
        self._brief_list_lay.setSpacing(6)
        brief_scroll = QScrollArea()
        brief_scroll.setFrameShape(QFrame.Shape.NoFrame)
        brief_scroll.viewport().setStyleSheet("background: transparent;")
        brief_scroll.setWidgetResizable(True)
        brief_scroll.setWidget(self._brief_list_widget)
        brief_lay.addWidget(brief_scroll, 1)
        right_col.addWidget(self._brief_card, 1)

        cols.addLayout(right_col)
        outer.addLayout(cols, 1)

    @staticmethod
    def _format_date_subtitle() -> str:
        days = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
        months = [
            "Januari", "Februari", "Maret", "April", "Mei", "Juni",
            "Juli", "Agustus", "September", "Oktober", "November", "Desember",
        ]
        now = datetime.now()
        return f"{days[now.weekday()]}, {now.day} {months[now.month - 1]} · Surabaya. Ini yang perlu kamu perhatikan hari ini."

    def _make_stat_card(
        self, icon_name: str, label: str, val: str, sub: str
    ) -> tuple[GlassCard, QLabel, QLabel]:
        card = GlassCard("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        ico = QLabel()
        ico.setPixmap(load_svg_pixmap(icon_name, size=18, dark_mode=(self._palette.mode == "dark")))
        self._stat_icons.append((ico, icon_name))
        lbl = QLabel(label)
        lbl.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {self._palette.text_secondary};")
        top.addWidget(ico)
        top.addWidget(lbl, 1)
        val_lbl = QLabel(val)
        val_lbl.setStyleSheet("font-size: 22px; font-weight: 600;")
        sub_lbl = QLabel(sub)
        sub_lbl.setStyleSheet(f"font-size: 13px; color: {self._palette.text_muted};")
        lay.addLayout(top)
        lay.addWidget(val_lbl)
        lay.addWidget(sub_lbl)
        return card, val_lbl, sub_lbl

    def _toggle_type_input(self) -> None:
        visible = not self._inline_input_row.isVisible()
        self._inline_input_row.setVisible(visible)
        if visible:
            self._prompt_input.setFocus()

    def _submit_inline_prompt(self) -> None:
        text = self._prompt_input.text().strip()
        if not text:
            return
        self._prompt_input.clear()
        self.prompt_submitted.emit(text)

    def set_voice_listening(self, listening: bool, levels: Optional[list[float]] = None) -> None:
        self._listening = listening
        self.orb.set_listening(listening)
        if levels:
            self.orb.set_levels(levels)
        self._speak_btn.setText("  Selesai bicara" if listening else "  Mulai bicara")

    def refresh_data(
        self,
        *,
        active_mode: Optional[dict[str, Any]],
        tasks: list[dict[str, Any]],
        approvals: list[dict[str, Any]],
        jobs: list[dict[str, Any]],
        summaries: list[dict[str, Any]],
        last_command: str = "",
        awake_active: bool = True,
    ) -> None:
        if active_mode:
            self._mode_val.setText(active_mode.get("name", "Default"))
            self._mode_sub.setText(active_mode.get("notif_label") or ("Jangan ganggu aktif" if active_mode.get("dnd") else "Semua notifikasi"))

        self._desk_val.setText("Online")
        self._desk_sub.setText("Layar tidak akan tidur" if awake_active else "Mode hemat daya")

        running = sum(1 for j in jobs if j.get("status") in ("queued", "running"))
        pending_count = len(approvals)
        self._queue_val.setText(f"{running} berjalan")
        self._queue_sub.setText(f"{pending_count} menunggu persetujuan")

        if last_command:
            self._last_cmd_text.setText(f"“{last_command}”")

        # Populate Perlu perhatian
        while self._attn_list_lay.count():
            item = self._attn_list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        attention_items: list[tuple[str, str, str]] = []
        for ap in approvals[:4]:
            attention_items.append(
                ("calendar_card", (ap.get("payload") or {}).get("summary", ap["action_type"]), "Menunggu persetujuan")
            )
        for t in tasks:
            if len(attention_items) >= 4:
                break
            if t.get("status") != "selesai":
                icon_map = {"gmail": "mail_card", "whatsapp": "chat", "discord": "chat", "manual": "calendar_card"}
                attention_items.append(
                    (icon_map.get(t.get("origin", "manual"), "tasks"), t["title"], f"{t.get('origin', 'manual').capitalize()} · {t.get('category', 'project')}")
                )

        self._attn_count.setText(f"{len(attention_items):02d}")
        if not attention_items:
            empty = QLabel("Belum ada hal mendesak. Santai dulu atau tanya Nova.")
            empty.setWordWrap(True)
            empty.setStyleSheet(f"font-size: 13px; color: {self._palette.text_muted}; padding: 12px 0;")
            self._attn_list_lay.addWidget(empty)
        else:
            for ico, title, sub in attention_items:
                row = self._make_list_row(ico, title, sub, self.open_tasks_requested.emit)
                self._attn_list_lay.addWidget(row)
        self._attn_list_lay.addStretch(1)

        # Populate Briefing harian
        while self._brief_list_lay.count():
            item = self._brief_list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not summaries:
            empty_b = QLabel("Belum ada briefing hari ini. Klik ‘Riset topik’ atau tanya berita terbaru.")
            empty_b.setWordWrap(True)
            empty_b.setStyleSheet(f"font-size: 13px; color: {self._palette.text_muted}; padding: 12px 0;")
            self._brief_list_lay.addWidget(empty_b)
        else:
            for s in summaries[:3]:
                title = s["short_text"].splitlines()[0][:44]
                sub = f"{s.get('origin', 'manual').capitalize()} · {s.get('summary_date', '')}"
                self._brief_list_lay.addWidget(
                    self._make_list_row("globe", title, sub, lambda txt=s["short_text"]: self.prompt_submitted.emit(f"Jelaskan ringkasan ini: {txt[:180]}"))
                )
        self._brief_list_lay.addStretch(1)

    def _make_list_row(self, icon_name: str, title: str, subtitle: str, on_click) -> QPushButton:
        btn = QPushButton()
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet("QPushButton { background: transparent; border: none; text-align: left; border-radius: 14px; padding: 4px; } QPushButton:hover { background: rgba(255,255,255,0.06); }")
        btn.clicked.connect(on_click)
        lay = QHBoxLayout(btn)
        lay.setContentsMargins(4, 6, 4, 6)
        lay.setSpacing(12)
        lay.addWidget(make_icon_badge(icon_name, self._palette, size=38, icon_size=17))
        txt_col = QVBoxLayout()
        txt_col.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet("font-size: 14px; font-weight: 600;")
        s = QLabel(subtitle)
        s.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        txt_col.addWidget(t)
        txt_col.addWidget(s)
        lay.addLayout(txt_col, 1)
        chev = QLabel()
        chev.setPixmap(load_svg_pixmap("chev", size=14, dark_mode=(self._palette.mode == "dark")))
        lay.addWidget(chev)
        btn.setMinimumHeight(56)
        return btn

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        is_dark = palette.mode == "dark"
        self.orb.set_dark_mode(is_dark)
        self._type_btn.setIcon(load_svg_icon("keyboard", size=18, dark_mode=is_dark))
        for ico_lbl, icon_name in self._stat_icons:
            ico_lbl.setPixmap(load_svg_pixmap(icon_name, size=18, dark_mode=is_dark))
        self._date_lbl.setStyleSheet(f"font-size: 15px; color: {palette.text_secondary};")
