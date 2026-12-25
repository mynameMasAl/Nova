"""Desktop · 04 Mode screen matching Figma node 3:576."""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QComboBox,
)

from ..icons import load_svg_icon, load_svg_pixmap
from ..theme import ThemePalette
from ..widgets import GlassCard, NovaGlassDialog, NovaSwitch, make_divider, make_icon_badge


class NewModeDialog(NovaGlassDialog):
    """Liquid Glass modal dialog for creating a new custom mode."""

    def __init__(self, parent: Optional[QWidget] = None, palette: Optional[ThemePalette] = None) -> None:
        super().__init__(
            "Buat mode baru",
            "Gabungkan tema, jangan ganggu, dan musik favorit dalam satu klik.",
            icon_name="modes",
            palette=palette,
            width=450,
            parent=parent,
        )
        form = QFormLayout()
        form.setSpacing(12)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Contoh: Koding malam")
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["dark", "light"])
        self.playlist_input = QLineEdit()
        self.playlist_input.setPlaceholderText("https://music.youtube.com/...")
        form.addRow("Nama mode:", self.name_input)
        form.addRow("Tema:", self.theme_combo)
        form.addRow("Playlist URL:", self.playlist_input)
        self.body_lay.addLayout(form)

        cancel = self.make_pill_button("Batal", primary=False, height=44)
        cancel.clicked.connect(self.reject)
        save = self.make_pill_button("Simpan mode", primary=True, height=44)
        save.clicked.connect(self.accept)
        self.footer_lay.addWidget(cancel, 1)
        self.footer_lay.addWidget(save, 1)


class ModeView(QWidget):
    """2x2 Liquid Glass mode grid + right Edit mode inspector matching Desktop · 04 Mode."""

    mode_activated = Signal(str)
    mode_saved = Signal(dict)

    def __init__(self, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._modes: list[dict[str, Any]] = []
        self._selected_mode: Optional[dict[str, Any]] = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 28)
        outer.setSpacing(22)

        header = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(4)
        t_lbl = QLabel("Mode saya")
        t_lbl.setStyleSheet("font-size: 34px; font-weight: 600; letter-spacing: -1px;")
        s_lbl = QLabel("Satu perintah mengganti tema, notifikasi, dan musik sekaligus.")
        s_lbl.setStyleSheet(f"font-size: 15px; color: {palette.text_secondary};")
        t_col.addWidget(t_lbl)
        t_col.addWidget(s_lbl)
        header.addLayout(t_col, 1)

        new_btn = QPushButton("  Buat mode baru")
        new_btn.setProperty("primaryBtn", True)
        new_btn.setFixedHeight(44)
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.setIcon(load_svg_icon("plus", size=18, dark_mode=True))
        new_btn.clicked.connect(self._create_mode)
        header.addWidget(new_btn)
        outer.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(22)

        # Left 2x2 grid
        self._grid_wrap = QWidget()
        self._grid = QGridLayout(self._grid_wrap)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(20)
        body.addWidget(self._grid_wrap, 1)

        # Right Editor panel
        self._editor = GlassCard("card")
        self._editor.setFixedWidth(390)
        ed = QVBoxLayout(self._editor)
        ed.setContentsMargins(24, 22, 24, 22)
        ed.setSpacing(12)

        ed_title = QLabel("Edit mode")
        ed_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        self._ed_sub = QLabel("Fokus belajar")
        self._ed_sub.setStyleSheet(f"font-size: 13px; color: {palette.text_muted};")
        ed.addWidget(ed_title)
        ed.addWidget(self._ed_sub)
        ed.addWidget(make_divider())

        nm_lbl = QLabel("Nama mode")
        nm_lbl.setStyleSheet(f"font-size: 12px; font-weight: 500; color: {palette.text_secondary};")
        self._name_edit = QLineEdit()
        ed.addWidget(nm_lbl)
        ed.addWidget(self._name_edit)

        self._theme_combo = QComboBox()
        self._theme_combo.addItems(["dark", "light"])
        ed.addWidget(self._make_field_row("moon_sm", "Tema desktop", self._theme_combo))

        self._dnd_switch = NovaSwitch(True)
        ed.addWidget(self._make_toggle_row("bell_sm", "Jangan ganggu", "Hanya peringatan penting", self._dnd_switch))

        pl_lbl = QLabel("Playlist YouTube Music")
        pl_lbl.setStyleSheet(f"font-size: 12px; font-weight: 500; color: {palette.text_secondary};")
        self._playlist_edit = QLineEdit()
        self._playlist_edit.setPlaceholderText("https://music.youtube.com/...")
        ed.addWidget(pl_lbl)
        ed.addWidget(self._playlist_edit)

        self._voice_switch = NovaSwitch(False)
        ed.addWidget(self._make_toggle_row("mic_btn", "Bacakan respons Nova", "Suara Nova", self._voice_switch))

        ed.addStretch(1)

        save_btn = QPushButton("  Simpan perubahan")
        save_btn.setProperty("primaryBtn", True)
        save_btn.setFixedHeight(44)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setIcon(load_svg_icon("check", size=17, dark_mode=True))
        save_btn.clicked.connect(self._save_selected)

        cancel_btn = QPushButton("Batal")
        cancel_btn.setProperty("secondaryBtn", True)
        cancel_btn.setFixedHeight(44)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self._reset_editor)

        ed.addWidget(save_btn)
        ed.addWidget(cancel_btn)
        body.addWidget(self._editor)

        outer.addLayout(body, 1)

    def _make_field_row(self, icon_name: str, title: str, control: QWidget) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 6, 0, 6)
        lay.setSpacing(12)
        lay.addWidget(make_icon_badge(icon_name, self._palette, size=38, icon_size=17))
        lbl = QLabel(title)
        lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        lay.addWidget(lbl, 1)
        lay.addWidget(control)
        return row

    def _make_toggle_row(self, icon_name: str, title: str, sub: str, switch: NovaSwitch) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 6, 0, 6)
        lay.setSpacing(12)
        lay.addWidget(make_icon_badge(icon_name, self._palette, size=38, icon_size=17))
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(title)
        t.setStyleSheet("font-size: 14px; font-weight: 600;")
        s = QLabel(sub)
        s.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        col.addWidget(t)
        col.addWidget(s)
        lay.addLayout(col, 1)
        lay.addWidget(switch)
        return row

    def refresh_modes(self, modes: list[dict[str, Any]]) -> None:
        self._modes = modes
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        for idx, m in enumerate(modes):
            card = self._build_mode_card(m)
            self._grid.addWidget(card, idx // 2, idx % 2)

        if self._selected_mode is None and modes:
            self._select_mode(next((m for m in modes if m.get("is_active")), modes[0]))
        elif self._selected_mode is not None:
            fresh = next((m for m in modes if m["id"] == self._selected_mode["id"]), None)
            if fresh:
                self._select_mode(fresh)

    def _build_mode_card(self, m: dict[str, Any]) -> GlassCard:
        is_active = bool(m.get("is_active"))
        card = GlassCard("card")
        card.set_highlighted(is_active)
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(12)
        ico_name = m.get("icon", "moon" if m.get("theme") == "dark" else "sun")
        top.addWidget(make_icon_badge(ico_name, self._palette, size=44, icon_size=20))
        name_lbl = QLabel(m["name"])
        name_lbl.setStyleSheet("font-size: 22px; font-weight: 600;")
        top.addWidget(name_lbl, 1)
        if is_active:
            badge = QPushButton("Aktif")
            badge.setProperty("primaryBtn", True)
            badge.setFixedHeight(26)
            badge.setStyleSheet("background: rgba(58,70,230,0.92); border: 1px solid rgba(255,255,255,0.45); border-radius: 13px; padding: 2px 10px; font-size: 12px; font-weight: 600; color: #FFFFFF;")
            top.addWidget(badge)
        lay.addLayout(top)

        rules_col = QVBoxLayout()
        rules_col.setSpacing(7)
        for ico, txt in (
            ("moon_sm", "Tema gelap" if m.get("theme") == "dark" else "Tema terang"),
            ("bell_sm", m.get("notif_label") or ("Jangan ganggu aktif" if m.get("dnd") else "Semua notifikasi")),
            ("music", m.get("playlist_label") or m.get("playlist_url") or "Tanpa playlist"),
        ):
            r = QHBoxLayout()
            r.setSpacing(10)
            i_lbl = QLabel()
            i_lbl.setPixmap(load_svg_pixmap(ico, size=15, dark_mode=(self._palette.mode == "dark")))
            t_lbl = QLabel(txt)
            t_lbl.setStyleSheet(f"font-size: 13px; color: {self._palette.text_secondary};")
            r.addWidget(i_lbl)
            r.addWidget(t_lbl, 1)
            rules_col.addLayout(r)
        lay.addLayout(rules_col)
        lay.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        act_btn = QPushButton("  Sedang aktif" if is_active else "Aktifkan")
        act_btn.setProperty("secondaryBtn" if is_active else "primaryBtn", True)
        act_btn.setFixedHeight(44)
        act_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if is_active:
            act_btn.setIcon(load_svg_icon("check", size=16, dark_mode=(self._palette.mode == "dark")))
        act_btn.clicked.connect(lambda _c=False, mid=m["id"]: self.mode_activated.emit(mid))

        edit_btn = QPushButton("Edit")
        edit_btn.setProperty("secondaryBtn", True)
        edit_btn.setFixedHeight(44)
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.clicked.connect(lambda _c=False, mode=m: self._select_mode(mode))

        btn_row.addWidget(act_btn, 1)
        btn_row.addWidget(edit_btn)
        lay.addLayout(btn_row)
        return card

    def _select_mode(self, mode: dict[str, Any]) -> None:
        self._selected_mode = mode
        self._ed_sub.setText(mode["name"])
        self._name_edit.setText(mode["name"])
        self._theme_combo.setCurrentText(mode.get("theme", "dark"))
        self._dnd_switch.set_state_silent(bool(mode.get("dnd")))
        self._playlist_edit.setText(mode.get("playlist_url") or "")
        self._voice_switch.set_state_silent(bool(mode.get("read_responses", True)))

    def _reset_editor(self) -> None:
        if self._selected_mode:
            self._select_mode(self._selected_mode)

    def _save_selected(self) -> None:
        if not self._selected_mode:
            return
        updated = dict(self._selected_mode)
        updated["name"] = self._name_edit.text().strip() or updated["name"]
        updated["theme"] = self._theme_combo.currentText()
        updated["dnd"] = self._dnd_switch.isChecked()
        updated["playlist_url"] = self._playlist_edit.text().strip()
        updated["playlist_label"] = updated["playlist_url"] or "Tanpa playlist"
        updated["read_responses"] = self._voice_switch.isChecked()
        updated["notif_label"] = "Jangan ganggu aktif" if updated["dnd"] else "Semua notifikasi"
        self.mode_saved.emit(updated)

    def _create_mode(self) -> None:
        dlg = NewModeDialog(self, palette=self._palette)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            name = dlg.name_input.text().strip()
            if name:
                self.mode_saved.emit(
                    {
                        "name": name,
                        "theme": dlg.theme_combo.currentText(),
                        "dnd": False,
                        "playlist_url": dlg.playlist_input.text().strip(),
                        "read_responses": True,
                        "is_active": False,
                    }
                )

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        if self._modes:
            self.refresh_modes(self._modes)
