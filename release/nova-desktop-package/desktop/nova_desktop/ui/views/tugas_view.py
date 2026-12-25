"""Desktop · 03 Tugas screen matching Figma node 3:379."""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..icons import load_svg_icon
from ..theme import ThemePalette
from ..widgets import GlassCard, LiquidSegmentedControl, NovaGlassDialog, make_icon_badge


class NewTaskDialog(NovaGlassDialog):
    """Liquid Glass modal to add a manual task or trigger a background desktop job."""

    def __init__(self, parent: Optional[QWidget] = None, palette: Optional[ThemePalette] = None) -> None:
        super().__init__(
            "Tugas baru untuk Nova",
            "Tambahkan tugas manual, riset web, atau aksi berkas berizin.",
            icon_name="tasks",
            palette=palette,
            width=460,
            parent=parent,
        )
        form = QFormLayout()
        form.setSpacing(12)
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Contoh: Riset perbandingan Cascade R-CNN")
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(["Tugas biasa", "Riset web (job)", "Rapikan berkas (minta izin)"])
        self.cat_combo = QComboBox()
        self.cat_combo.addItems(["kampus", "komunitas", "project"])
        form.addRow("Judul / Topik:", self.title_input)
        form.addRow("Jenis:", self.kind_combo)
        form.addRow("Kategori:", self.cat_combo)
        self.body_lay.addLayout(form)

        cancel = self.make_pill_button("Batal", primary=False, height=44)
        cancel.clicked.connect(self.reject)
        save = self.make_pill_button("Buat tugas", primary=True, height=44)
        save.clicked.connect(self.accept)
        self.footer_lay.addWidget(cancel, 1)
        self.footer_lay.addWidget(save, 1)


class TugasView(QWidget):
    """3-column task & approval board matching Desktop · 03 Tugas."""

    approval_decided = Signal(str, str)  # id, "approved"|"rejected"
    task_completed = Signal(str)
    new_task_submitted = Signal(str, str, str)  # title, kind, category

    def __init__(self, palette: ThemePalette, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._filter = "Semua"
        self._last_args: dict[str, Any] = {"approvals": [], "jobs": [], "tasks": []}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 28)
        outer.setSpacing(22)

        # Header
        header = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(4)
        t_lbl = QLabel("Tugas Nova")
        t_lbl.setStyleSheet("font-size: 34px; font-weight: 600; letter-spacing: -1px;")
        s_lbl = QLabel("Tinjau dan setujui tindakan sebelum Nova menjalankannya di desktop.")
        s_lbl.setStyleSheet(f"font-size: 15px; color: {palette.text_secondary};")
        t_col.addWidget(t_lbl)
        t_col.addWidget(s_lbl)
        header.addLayout(t_col, 1)

        self._filter_seg = LiquidSegmentedControl(["Semua", "Hari ini", "Minggu ini"], "Semua", palette)
        self._filter_seg.changed.connect(self._set_filter)
        header.addWidget(self._filter_seg)

        new_btn = QPushButton("  Tugas baru")
        new_btn.setProperty("primaryBtn", True)
        new_btn.setFixedHeight(44)
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.setIcon(load_svg_icon("plus", size=18, dark_mode=True))
        new_btn.clicked.connect(self._open_new_dialog)
        header.addWidget(new_btn)
        outer.addLayout(header)

        # 3 Columns
        cols = QHBoxLayout()
        cols.setSpacing(20)
        self._col_approval, self._approval_count, self._approval_lay = self._make_column("Menunggu persetujuan")
        self._col_running, self._running_count, self._running_lay = self._make_column("Sedang berjalan")
        self._col_done, self._done_count, self._done_lay = self._make_column("Selesai")
        cols.addWidget(self._col_approval, 1)
        cols.addWidget(self._col_running, 1)
        cols.addWidget(self._col_done, 1)
        outer.addLayout(cols, 1)

    def _make_column(self, title: str) -> tuple[GlassCard, QLabel, QVBoxLayout]:
        card = GlassCard("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)
        h = QHBoxLayout()
        t = QLabel(title)
        t.setStyleSheet("font-size: 18px; font-weight: 600;")
        cnt = QLabel("00")
        cnt.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        h.addWidget(t)
        h.addStretch(1)
        h.addWidget(cnt)
        lay.addLayout(h)

        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        inner_lay = QVBoxLayout(inner)
        inner_lay.setContentsMargins(0, 0, 0, 0)
        inner_lay.setSpacing(12)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        return card, cnt, inner_lay

    def _set_filter(self, f: str) -> None:
        self._filter = f
        self._filter_seg.set_active(f, animate=True)
        self.refresh_data(**self._last_args)

    def _open_new_dialog(self) -> None:
        dlg = NewTaskDialog(self, palette=self._palette)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            title = dlg.title_input.text().strip()
            if title:
                self.new_task_submitted.emit(title, dlg.kind_combo.currentText(), dlg.cat_combo.currentText())

    @staticmethod
    def _clear_layout(lay: QVBoxLayout) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def refresh_data(
        self,
        *,
        approvals: list[dict[str, Any]],
        jobs: list[dict[str, Any]],
        tasks: list[dict[str, Any]],
    ) -> None:
        self._last_args = {"approvals": approvals, "jobs": jobs, "tasks": tasks}
        self._clear_layout(self._approval_lay)
        self._clear_layout(self._running_lay)
        self._clear_layout(self._done_lay)

        # Column 1: Pending approvals
        pending = [a for a in approvals if a.get("status") == "pending"]
        self._approval_count.setText(f"{len(pending):02d}")
        if not pending:
            self._add_empty(self._approval_lay, "Belum ada tindakan yang menunggu persetujuan.")
        else:
            for ap in pending:
                self._approval_lay.addWidget(self._make_approval_card(ap))
        self._approval_lay.addStretch(1)

        # Column 2: Active jobs + open tasks
        active_jobs = [j for j in jobs if j.get("status") in ("queued", "running")]
        open_tasks = [t for t in tasks if t.get("status") in ("baru", "dikerjakan")]
        running_total = len(active_jobs) + len(open_tasks)
        self._running_count.setText(f"{running_total:02d}")
        if running_total == 0:
            self._add_empty(self._running_lay, "Antrean kosong. Semua tugas beres.")
        else:
            for job in active_jobs:
                self._running_lay.addWidget(self._make_job_card(job))
            for task in open_tasks:
                self._running_lay.addWidget(self._make_task_card(task, done=False))
        self._running_lay.addStretch(1)

        # Column 3: Finished jobs & tasks
        done_jobs = [j for j in jobs if j.get("status") == "done"]
        done_tasks = [t for t in tasks if t.get("status") == "selesai"]
        done_total = len(done_jobs) + len(done_tasks)
        self._done_count.setText(f"{done_total:02d}")
        if done_total == 0:
            self._add_empty(self._done_lay, "Belum ada tugas yang selesai hari ini.")
        else:
            for task in done_tasks:
                self._done_lay.addWidget(self._make_task_card(task, done=True))
            for job in done_jobs[:6]:
                self._done_lay.addWidget(self._make_done_job_card(job))
        self._done_lay.addStretch(1)

    def _add_empty(self, lay: QVBoxLayout, text: str) -> None:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"font-size: 13px; color: {self._palette.text_muted}; padding: 12px 4px;")
        lay.addWidget(lbl)

    def _make_approval_card(self, ap: dict[str, Any]) -> GlassCard:
        card = GlassCard("subtle")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(make_icon_badge("calendar_card", self._palette, size=38, icon_size=17))
        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        summary = (ap.get("payload") or {}).get("summary", ap["action_type"])
        t_lbl = QLabel(summary)
        t_lbl.setWordWrap(True)
        t_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        s_lbl = QLabel(f"{ap['action_type']} · Kedaluwarsa 1 jam")
        s_lbl.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        t_col.addWidget(t_lbl)
        t_col.addWidget(s_lbl)
        top.addLayout(t_col, 1)
        lay.addLayout(top)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        yes_btn = QPushButton("  Setujui")
        yes_btn.setProperty("primaryBtn", True)
        yes_btn.setProperty("pillSm", True)
        yes_btn.setFixedHeight(36)
        yes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        yes_btn.setIcon(load_svg_icon("check", size=16, dark_mode=True))
        yes_btn.clicked.connect(lambda _c=False, aid=ap["id"]: self.approval_decided.emit(aid, "approved"))

        no_btn = QPushButton("Tolak")
        no_btn.setProperty("secondaryBtn", True)
        no_btn.setProperty("pillSm", True)
        no_btn.setFixedHeight(36)
        no_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        no_btn.clicked.connect(lambda _c=False, aid=ap["id"]: self.approval_decided.emit(aid, "rejected"))

        btns.addWidget(yes_btn, 1)
        btns.addWidget(no_btn, 1)
        lay.addLayout(btns)
        return card

    def _make_job_card(self, job: dict[str, Any]) -> GlassCard:
        card = GlassCard("subtle")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(make_icon_badge("research_card", self._palette, size=38, icon_size=17))
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        title = (job.get("input") or {}).get("topic") or (job.get("input") or {}).get("text") or job["kind"]
        t_lbl = QLabel(str(title))
        t_lbl.setWordWrap(True)
        t_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        s_lbl = QLabel(f"Job {job['kind']}")
        s_lbl.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        t_col.addWidget(t_lbl)
        t_col.addWidget(s_lbl)
        top.addLayout(t_col, 1)
        lay.addLayout(top)

        pct = int(job.get("progress") or 0)
        p_lbl_row = QHBoxLayout()
        p_txt = QLabel(job.get("progress_label") or "Menunggu")
        p_txt.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        p_num = QLabel(f"{pct}%")
        p_num.setStyleSheet("font-size: 12px; font-weight: 600;")
        p_lbl_row.addWidget(p_txt)
        p_lbl_row.addStretch(1)
        p_lbl_row.addWidget(p_num)
        lay.addLayout(p_lbl_row)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(pct)
        lay.addWidget(bar)
        return card

    def _make_task_card(self, task: dict[str, Any], *, done: bool) -> GlassCard:
        card = GlassCard("subtle")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)
        icon = "check_sm" if done else ("mail_card" if task.get("origin") == "gmail" else "tasks")
        top.addWidget(make_icon_badge(icon, self._palette, size=38, icon_size=17))
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        t_lbl = QLabel(task["title"])
        t_lbl.setWordWrap(True)
        t_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        sub = f"{task.get('origin', 'manual').capitalize()} · {task.get('category', 'project')} · P{task.get('priority', 2)}"
        s_lbl = QLabel(sub)
        s_lbl.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        t_col.addWidget(t_lbl)
        t_col.addWidget(s_lbl)
        top.addLayout(t_col, 1)
        lay.addLayout(top)

        if not done:
            done_btn = QPushButton("  Tandai selesai")
            done_btn.setProperty("secondaryBtn", True)
            done_btn.setProperty("pillSm", True)
            done_btn.setFixedHeight(36)
            done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            done_btn.setIcon(load_svg_icon("check", size=15, dark_mode=(self._palette.mode == "dark")))
            done_btn.clicked.connect(lambda _c=False, tid=task["id"]: self.task_completed.emit(tid))
            lay.addWidget(done_btn)
        return card

    def _make_done_job_card(self, job: dict[str, Any]) -> GlassCard:
        card = GlassCard("subtle")
        lay = QHBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)
        lay.addWidget(make_icon_badge("check_sm", self._palette, size=38, icon_size=17))
        t_col = QVBoxLayout()
        title = (job.get("input") or {}).get("topic") or job["kind"]
        t_lbl = QLabel(str(title))
        t_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        s_lbl = QLabel("Selesai")
        s_lbl.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        t_col.addWidget(t_lbl)
        t_col.addWidget(s_lbl)
        lay.addLayout(t_col, 1)
        return card

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.refresh_data(**self._last_args)
