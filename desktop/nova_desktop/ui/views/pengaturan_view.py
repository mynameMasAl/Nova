"""Desktop · 05 Pengaturan screen & Liquid Glass service connection dialogs."""

from __future__ import annotations

from typing import Any, Callable, Optional

import httpx
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ...agent.llm import probe_gemini_key
from ...agent.quota import get_usage_snapshot, reset_usage_state
from ...config import NovaSettings
from ...tools.gmail_tool import authorize_google_workspace, load_google_credentials
from ..icons import load_svg_icon, load_svg_pixmap
from ..pill import ACCENT_OPTIONS, PILL_STYLES, SIZE_PRESETS
from ..theme import ThemePalette
from ..widgets import (
    GlassCard,
    LiquidSegmentedControl,
    NovaGlassDialog,
    NovaSwitch,
    PillWaveformWidget,
    make_divider,
    make_icon_badge,
)


class GoogleWorkspaceDialog(NovaGlassDialog):
    """Interactive Liquid Glass setup dialog for Gmail & Google Calendar OAuth."""

    def __init__(
        self,
        settings: NovaSettings,
        palette: ThemePalette,
        on_connected: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(
            "Gmail & Google Kalender",
            "Hubungkan akun Gmail dan kalendermu secara aman. Nova selalu meminta izin sebelum mengubah acara.",
            icon_name="calendar_card",
            palette=palette,
            width=580,
            parent=parent,
        )
        self._settings = settings
        self._on_connected = on_connected
        self._connected = load_google_credentials(settings) is not None

        status_card = GlassCard("inner")
        st_lay = QHBoxLayout(status_card)
        st_lay.setContentsMargins(16, 12, 16, 12)
        st_lay.setSpacing(10)
        st_title = QLabel("Status koneksi")
        st_title.setStyleSheet("font-size: 13px; font-weight: 600;")
        self._st_val = QLabel("Aktif · Token terenkripsi tersimpan di desktop" if self._connected else "Belum terhubung")
        self._st_val.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {palette.success if self._connected else palette.warning};"
        )
        st_lay.addWidget(st_title)
        st_lay.addStretch(1)
        st_lay.addWidget(self._st_val)
        self.body_lay.addWidget(status_card)

        guide = GlassCard("subtle")
        g_lay = QVBoxLayout(guide)
        g_lay.setContentsMargins(16, 14, 16, 14)
        g_lay.setSpacing(6)
        g_hdr = QLabel("Apa yang diperlukan:")
        g_hdr.setStyleSheet("font-size: 13px; font-weight: 600;")
        g_steps = QLabel(
            "1. Aktifkan Gmail API dan Google Calendar API di Google Cloud Console.\n"
            "2. Buat OAuth Client ID bertipe Desktop App, lalu unduh berkas JSON-nya.\n"
            "3. Pilih berkas client_secret.json di bawah ini, lalu tekan Hubungkan Google."
        )
        g_steps.setWordWrap(True)
        g_steps.setStyleSheet(f"font-size: 12px; color: {palette.text_secondary}; line-height: 1.4;")
        g_lay.addWidget(g_hdr)
        g_lay.addWidget(g_steps)
        self.body_lay.addWidget(guide)

        path_lbl = QLabel("Berkas kredensial Google (client_secret.json)")
        path_lbl.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.body_lay.addWidget(path_lbl)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.secrets_input = QLineEdit(settings.google_client_secrets_path)
        self.secrets_input.setPlaceholderText("Contoh: C:\\Users\\alvin\\.nova\\client_secret.json")
        browse_btn = self.make_pill_button("Pilih file...", primary=False, height=38)
        browse_btn.clicked.connect(self._browse_json)
        row.addWidget(self.secrets_input, 1)
        row.addWidget(browse_btn)
        self.body_lay.addLayout(row)

        cancel = self.make_pill_button("Tutup", primary=False, height=44)
        cancel.clicked.connect(self.reject)
        save_only = self.make_pill_button("Simpan Path", primary=False, height=44)
        save_only.clicked.connect(self._save_path_only)
        connect_btn = self.make_pill_button("Hubungkan via Google", primary=True, height=44)
        connect_btn.clicked.connect(self._connect_now)
        self.footer_lay.addWidget(cancel)
        self.footer_lay.addWidget(save_only)
        self.footer_lay.addWidget(connect_btn, 1)

    def _browse_json(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Pilih client_secret.json Google", "", "JSON Files (*.json);;All Files (*)"
        )
        if chosen:
            self.secrets_input.setText(chosen)

    def _save_path_only(self) -> None:
        self._settings.google_client_secrets_path = self.secrets_input.text().strip()
        if self._on_connected:
            self._on_connected()
        self.show_notice("Lokasi berkas kredensial Google disimpan.", ok=True)

    def _connect_now(self) -> None:
        path = self.secrets_input.text().strip()
        self._settings.google_client_secrets_path = path
        if not path:
            self.show_notice("Pilih file client_secret.json terlebih dahulu sebelum menghubungkan.", ok=False)
            return
        try:
            authorize_google_workspace(self._settings)
            self._connected = True
            self._st_val.setText("Aktif · Token terenkripsi tersimpan di desktop")
            self._st_val.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {self._palette.success};")
            if self._on_connected:
                self._on_connected()
            self.show_notice("Gmail dan Google Kalender berhasil dihubungkan!", ok=True)
        except Exception as exc:
            self.show_notice(f"Belum berhasil menghubungkan: {exc}", ok=False)


class WhatsAppIntegrationDialog(NovaGlassDialog):
    """Interactive Liquid Glass setup dialog for WhatsApp (Android Notification Webhook + Cloud API)."""

    def __init__(
        self,
        settings: NovaSettings,
        prefs: dict[str, Any],
        palette: ThemePalette,
        on_test_webhook: Optional[Callable[[], str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(
            "Integrasi WhatsApp",
            "Hubungkan WhatsApp lewat notifikasi ponsel Android (gratis) atau API resmi / gateway.",
            icon_name="chat",
            palette=palette,
            width=640,
            parent=parent,
        )
        self._on_test_webhook = on_test_webhook

        # Method 1: Android Notification Listener (Free)
        card1 = GlassCard("inner")
        c1 = QVBoxLayout(card1)
        c1.setContentsMargins(18, 16, 18, 16)
        c1.setSpacing(12)
        h1 = QHBoxLayout()
        t1 = QLabel("Metode 1 · Notifikasi HP Android (Gratis)")
        t1.setStyleSheet("font-size: 14px; font-weight: 600;")
        self.webhook_switch = NovaSwitch(bool(prefs.get("whatsapp_webhook_enabled", True)))
        h1.addWidget(t1, 1)
        h1.addWidget(self.webhook_switch)
        c1.addLayout(h1)

        desc1 = QLabel(
            "Menangkap ringkasan pesan & deteksi tenggat tugas otomatis dari notifikasi WhatsApp di HP "
            "tanpa perlu WhatsApp Business API."
        )
        desc1.setWordWrap(True)
        desc1.setStyleSheet(f"font-size: 12px; color: {palette.text_secondary};")
        c1.addWidget(desc1)

        f1 = QGridLayout()
        f1.setHorizontalSpacing(14)
        f1.setVerticalSpacing(12)
        f1.setColumnMinimumWidth(0, 195)
        f1.setColumnStretch(1, 1)
        self.keywords_input = QLineEdit(
            str(prefs.get("whatsapp_priority_keywords", settings.whatsapp_priority_keywords))
        )
        self.keywords_input.setFixedHeight(38)
        self.keywords_input.setPlaceholderText("Contoh: Kampus, IF-A, Dosen, Proyek")
        self.webhook_secret_input = QLineEdit(settings.get_secret("whatsapp_webhook_secret"))
        self.webhook_secret_input.setFixedHeight(38)
        self.webhook_secret_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.webhook_secret_input.setPlaceholderText("Opsional: PIN keamanan header HP")
        f1.addWidget(QLabel("Grup / Kata Kunci Penting:"), 0, 0, Qt.AlignmentFlag.AlignVCenter)
        f1.addWidget(self.keywords_input, 0, 1)
        f1.addWidget(QLabel("PIN Keamanan HP (opsional):"), 1, 0, Qt.AlignmentFlag.AlignVCenter)
        f1.addWidget(self.webhook_secret_input, 1, 1)
        c1.addLayout(f1)

        endpoint_url = f"http://127.0.0.1:{settings.nova_server_port}/integrations/whatsapp"
        ep_row = QHBoxLayout()
        ep_row.setSpacing(10)
        copy_btn = self.make_pill_button("Salin Alamat Server HP", primary=False, height=36)
        copy_btn.clicked.connect(lambda: self._copy_endpoint(endpoint_url))
        test_btn = self.make_pill_button("Uji Terima Pesan", primary=False, height=36)
        test_btn.clicked.connect(self._run_test)
        ep_row.addWidget(copy_btn)
        ep_row.addWidget(test_btn)
        ep_row.addStretch(1)
        c1.addLayout(ep_row)
        self.body_lay.addWidget(card1)

        # Method 2: WhatsApp Cloud API / Gateway (Optional)
        card2 = GlassCard("inner")
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(18, 16, 18, 16)
        c2.setSpacing(12)
        t2 = QLabel("Metode 2 · WhatsApp Cloud API / Gateway (Opsional)")
        t2.setStyleSheet("font-size: 14px; font-weight: 600;")
        desc2 = QLabel(
            "Isi bagian ini jika ingin Nova bisa mengirim/balas pesan lewat WhatsApp Cloud API resmi atau gateway "
            "(tetap meminta persetujuanmu sebelum mengirim)."
        )
        desc2.setWordWrap(True)
        desc2.setStyleSheet(f"font-size: 12px; color: {palette.text_secondary};")
        c2.addWidget(t2)
        c2.addWidget(desc2)

        f2 = QGridLayout()
        f2.setHorizontalSpacing(14)
        f2.setVerticalSpacing(12)
        f2.setColumnMinimumWidth(0, 195)
        f2.setColumnStretch(1, 1)
        self.api_token_input = QLineEdit(settings.get_secret("whatsapp_api_token"))
        self.api_token_input.setFixedHeight(38)
        self.api_token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_token_input.setPlaceholderText("Tempel Token Cloud API / Gateway")
        self.phone_id_input = QLineEdit(settings.whatsapp_phone_number_id)
        self.phone_id_input.setFixedHeight(38)
        self.phone_id_input.setPlaceholderText("Contoh: 123456789012345")
        self.api_url_input = QLineEdit(settings.whatsapp_api_url)
        self.api_url_input.setFixedHeight(38)
        self.api_url_input.setPlaceholderText("Opsional: URL gateway WhatsApp")
        f2.addWidget(QLabel("API Token WhatsApp:"), 0, 0, Qt.AlignmentFlag.AlignVCenter)
        f2.addWidget(self.api_token_input, 0, 1)
        f2.addWidget(QLabel("Phone Number ID:"), 1, 0, Qt.AlignmentFlag.AlignVCenter)
        f2.addWidget(self.phone_id_input, 1, 1)
        f2.addWidget(QLabel("Gateway URL (opsional):"), 2, 0, Qt.AlignmentFlag.AlignVCenter)
        f2.addWidget(self.api_url_input, 2, 1)
        c2.addLayout(f2)
        self.body_lay.addWidget(card2)
        self.setMinimumHeight(735)

        cancel = self.make_pill_button("Batal", primary=False, height=44)
        cancel.clicked.connect(self.reject)
        save = self.make_pill_button("Simpan Pengaturan", primary=True, height=44)
        save.clicked.connect(self.accept)
        self.footer_lay.addWidget(cancel, 1)
        self.footer_lay.addWidget(save, 1)

    def _copy_endpoint(self, url: str) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(url)
        self.show_notice(f"Alamat server HP disalin: {url}", ok=True)

    def _run_test(self) -> None:
        if not self._on_test_webhook:
            return
        try:
            summary = self._on_test_webhook()
            self.show_notice(f"Berhasil! Contoh notifikasi WhatsApp diproses: {summary}", ok=True)
        except Exception as exc:
            self.show_notice(f"Uji gagal: {exc}", ok=False)


class DiscordIntegrationDialog(NovaGlassDialog):
    """Interactive Liquid Glass setup dialog for Discord Bot integration."""

    def __init__(
        self,
        settings: NovaSettings,
        palette: ThemePalette,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(
            "Integrasi Discord",
            "Hubungkan bot Discord milikmu agar Nova bisa membaca dan meringkas info channel penting.",
            icon_name="chat",
            palette=palette,
            width=560,
            parent=parent,
        )
        guide = GlassCard("subtle")
        g_lay = QVBoxLayout(guide)
        g_lay.setContentsMargins(16, 14, 16, 14)
        g_lay.setSpacing(6)
        gh = QLabel("Apa yang diperlukan:")
        gh.setStyleSheet("font-size: 13px; font-weight: 600;")
        gs = QLabel(
            "1. Buka Discord Developer Portal -> pilih / buat aplikasi -> buka menu Bot.\n"
            "2. Aktifkan Message Content Intent agar bot dapat membaca pesan channel.\n"
            "3. Undang bot ke servermu, lalu tempel Bot Token di bawah."
        )
        gs.setWordWrap(True)
        gs.setStyleSheet(f"font-size: 12px; color: {palette.text_secondary};")
        g_lay.addWidget(gh)
        g_lay.addWidget(gs)
        self.body_lay.addWidget(guide)

        form = QGridLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)
        form.setColumnMinimumWidth(0, 140)
        form.setColumnStretch(1, 1)
        tok_row = QHBoxLayout()
        tok_row.setSpacing(8)
        self.bot_token_input = QLineEdit(settings.get_secret("discord_bot_token"))
        self.bot_token_input.setFixedHeight(38)
        self.bot_token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.bot_token_input.setPlaceholderText("Tempel Bot Token Discord")
        toggle_btn = self.make_pill_button("Lihat", primary=False, height=38)
        toggle_btn.clicked.connect(lambda: self._toggle_vis(toggle_btn))
        tok_row.addWidget(self.bot_token_input, 1)
        tok_row.addWidget(toggle_btn)

        self.guild_ids_input = QLineEdit(settings.discord_guild_ids)
        self.guild_ids_input.setFixedHeight(38)
        self.guild_ids_input.setPlaceholderText("Opsional: Server ID (pisah koma)")
        self.channel_ids_input = QLineEdit(settings.discord_channel_ids)
        self.channel_ids_input.setFixedHeight(38)
        self.channel_ids_input.setPlaceholderText("Opsional: Channel ID (pisah koma)")

        form.addWidget(QLabel("Discord Bot Token:"), 0, 0, Qt.AlignmentFlag.AlignVCenter)
        form.addLayout(tok_row, 0, 1)
        form.addWidget(QLabel("Server / Guild IDs:"), 1, 0, Qt.AlignmentFlag.AlignVCenter)
        form.addWidget(self.guild_ids_input, 1, 1)
        form.addWidget(QLabel("Channel IDs Default:"), 2, 0, Qt.AlignmentFlag.AlignVCenter)
        form.addWidget(self.channel_ids_input, 2, 1)
        self.body_lay.addLayout(form)

        cancel = self.make_pill_button("Batal", primary=False, height=44)
        cancel.clicked.connect(self.reject)
        test_btn = self.make_pill_button("Uji Koneksi Bot", primary=False, height=44)
        test_btn.clicked.connect(self._test_bot)
        save = self.make_pill_button("Simpan", primary=True, height=44)
        save.clicked.connect(self.accept)
        self.footer_lay.addWidget(cancel)
        self.footer_lay.addWidget(test_btn)
        self.footer_lay.addWidget(save, 1)

    def _toggle_vis(self, btn: QPushButton) -> None:
        hidden = self.bot_token_input.echoMode() == QLineEdit.EchoMode.Password
        self.bot_token_input.setEchoMode(
            QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password
        )
        btn.setText("Tutup" if hidden else "Lihat")

    def _test_bot(self) -> None:
        tok = self.bot_token_input.text().strip()
        if not tok:
            self.show_notice("Masukkan Discord Bot Token terlebih dahulu untuk menguji.", ok=False)
            return
        try:
            resp = httpx.get(
                "https://discord.com/api/v10/users/@me",
                headers={"Authorization": f"Bot {tok}"},
                timeout=8.0,
            )
            if resp.status_code == 200:
                name = resp.json().get("username", "Bot")
                self.show_notice(f"Terhubung ke Discord sebagai bot '{name}'. Jangan lupa klik Simpan.", ok=True)
            else:
                self.show_notice(f"Token ditolak Discord (HTTP {resp.status_code}). Periksa kembali token bot.", ok=False)
        except Exception as exc:
            self.show_notice(f"Gagal menghubungi Discord API: {exc}", ok=False)


class AIKeysDialog(NovaGlassDialog):
    """Server AI Proxy (Supabase), local Ollama model, and DeepSeek budget settings."""

    def __init__(
        self,
        settings: NovaSettings,
        prefs: dict[str, Any],
        palette: ThemePalette,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(
            "Layanan AI & Ollama",
            "Pilih otak AI Nova. Mode Gemini API cocok untuk laptop tanpa GPU diskret (Ryzen/iGPU) karena semua proses berjalan di cloud. API key Gemini disimpan aman di Windows Credential Manager.",
            icon_name="monitor",
            palette=palette,
            width=550,
            parent=parent,
        )
        self._settings = settings

        srv_card = GlassCard("inner")
        sl = QHBoxLayout(srv_card)
        sl.setContentsMargins(16, 12, 16, 12)
        s_t = QLabel("Kunci Server Cloud")
        s_t.setStyleSheet("font-size: 13px; font-weight: 600;")
        s_v = QLabel("Aktif · Vault (DeepSeek & Gemini)")
        s_v.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {palette.success};")
        sl.addWidget(s_t)
        sl.addStretch(1)
        sl.addWidget(s_v)
        self.body_lay.addWidget(srv_card)

        form = QFormLayout()
        form.setSpacing(10)
        self.brain_mode = QComboBox()
        self.brain_mode.addItem("Otomatis (Cloud -> Ollama Lokal)", "auto")
        self.brain_mode.addItem("Server Cloud (DeepSeek & Gemini)", "cloud")
        self.brain_mode.addItem("Gemini API (Online • disarankan tanpa GPU)", "gemini")
        self.brain_mode.addItem("Lokal Penuh di Laptop (Ollama)", "local")
        cur_mode = str(prefs.get("ai_brain_mode", "auto"))
        self.brain_mode.setCurrentIndex(max(0, self.brain_mode.findData(cur_mode)))

        self._gemini_key_stored = bool(settings.get_secret("gemini_api_key"))
        self.gemini_key = QLineEdit()
        self.gemini_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key.setPlaceholderText(
            "Tersimpan aman • ketik API key baru untuk mengganti"
            if self._gemini_key_stored
            else "Tempel API key Gemini (AQ.... atau AIza...)"
        )

        self.ollama_model = QLineEdit(str(prefs.get("ai_ollama_model", settings.ollama_model)))
        self.deepseek_limit = QLineEdit(str(prefs.get("ai_monthly_limit_usd", 5.0)))
        self.spent_lbl = QLabel(f"${float(prefs.get('ai_spent_usd', 0.0)):.4f}")

        form.addRow("Mode Otak AI:", self.brain_mode)
        form.addRow("Gemini API Key:", self.gemini_key)
        form.addRow("Model Gemini:", QLabel(settings.gemini_model))
        form.addRow("Model Ollama Lokal:", self.ollama_model)
        form.addRow("Batas Bulanan DeepSeek (USD):", self.deepseek_limit)
        form.addRow("Pemakaian Terestimasi:", self.spent_lbl)
        self.body_lay.addLayout(form)

        cancel = self.make_pill_button("Batal", primary=False, height=44)
        cancel.clicked.connect(self.reject)
        test_gem = self.make_pill_button("Uji Gemini", primary=False, height=44)
        test_gem.clicked.connect(self._test_gemini)
        test_oll = self.make_pill_button("Uji Ollama", primary=False, height=44)
        test_oll.clicked.connect(self._test_ollama)
        save = self.make_pill_button("Simpan Pengaturan", primary=True, height=44)
        save.clicked.connect(self.accept)
        self.footer_lay.addWidget(cancel)
        self.footer_lay.addWidget(test_gem)
        self.footer_lay.addWidget(test_oll)
        self.footer_lay.addWidget(save, 1)

    def _test_gemini(self) -> None:
        key = self.gemini_key.text().strip() or self._settings.get_secret("gemini_api_key")
        self.show_notice("Menguji Gemini API...", ok=True)
        QApplication.processEvents()
        ok, detail = probe_gemini_key(key, self._settings.gemini_model)
        if ok:
            self.show_notice(f"Gemini API aktif! Model '{self._settings.gemini_model}' merespons: {detail[:60]}", ok=True)
        else:
            self.show_notice(f"Gemini API gagal: {detail}", ok=False)

    def _test_ollama(self) -> None:
        base = self._settings.ollama_base_url.replace("/v1", "").rstrip("/")
        try:
            resp = httpx.get(f"{base}/api/tags", timeout=5.0)
            resp.raise_for_status()
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            target = self.ollama_model.text().strip()
            if target and target in models:
                self.show_notice(f"Ollama aktif! Model '{target}' siap dipakai lokal.", ok=True)
            else:
                self.show_notice(f"Ollama aktif. Model tersedia: {', '.join(models) or 'belum ada'}.", ok=bool(models))
        except Exception as exc:
            self.show_notice(f"Ollama lokal belum aktif ({exc}). Jalankan 'ollama serve' di terminal.", ok=False)


class ActivityLogDialog(NovaGlassDialog):
    """Liquid Glass modal viewer for command_log audit trail."""

    def __init__(
        self,
        logs: list[dict[str, Any]],
        palette: ThemePalette,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(
            "Riwayat aktivitas Nova",
            "Catatan perintah, persetujuan, dan hasil tindakan terbaru.",
            icon_name="clock_sm",
            palette=palette,
            width=640,
            parent=parent,
        )
        lst = QListWidget()
        lst.setMinimumHeight(320)
        if not logs:
            lst.addItem("Belum ada catatan perintah.")
        for row in logs:
            lst.addItem(f"[{row.get('created_at', '')[:19]}] {row.get('command', '')} -> {row.get('result', '')}")
        self.body_lay.addWidget(lst)

        close_btn = self.make_pill_button("Tutup", primary=True, height=44)
        close_btn.clicked.connect(self.accept)
        self.footer_lay.addStretch(1)
        self.footer_lay.addWidget(close_btn)


class UsageQuotaDialog(NovaGlassDialog):
    """Liquid Glass dialog displaying local provider usage, remaining quota, and reset intervals."""

    def __init__(
        self,
        palette: ThemePalette,
        local_store: Any = None,
        on_reset: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(
            "Batas penggunaan",
            "Ringkasan pemakaian saat ini, estimasi sisa kuota, dan jadwal reset per provider.",
            icon_name="clock_sm",
            palette=palette,
            width=600,
            parent=parent,
        )
        self._local_store = local_store
        self._on_reset = on_reset
        self._rows_container = QVBoxLayout()
        self._rows_container.setSpacing(10)
        self.body_lay.addLayout(self._rows_container)

        note = QLabel(
            "Angka dihitung dari log lokal perangkat ini dan estimasi batas referensi gratis. "
            "Sisa kuota resmi tetap mengikuti server Google AI Studio & DeepSeek."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        self.body_lay.addWidget(note)

        reset_btn = self.make_pill_button("Reset penghitung lokal", primary=False, height=42)
        reset_btn.clicked.connect(self._reset_counters)
        close_btn = self.make_pill_button("Tutup", primary=True, height=42)
        close_btn.clicked.connect(self.accept)
        self.footer_lay.addWidget(reset_btn)
        self.footer_lay.addStretch(1)
        self.footer_lay.addWidget(close_btn)
        self._render_rows()

    def _clear_rows(self) -> None:
        while self._rows_container.count():
            item = self._rows_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _render_rows(self) -> None:
        self._clear_rows()
        rows = get_usage_snapshot(self._local_store)
        p = self._palette
        for row in rows:
            card = GlassCard("inner")
            lay = QVBoxLayout(card)
            lay.setContentsMargins(16, 12, 16, 12)
            lay.setSpacing(6)
            top = QHBoxLayout()
            name = QLabel(row["label"])
            name.setStyleSheet("font-size: 13px; font-weight: 600;")
            rem_color = p.warning if row["rate_limited"] else (p.success if row["ratio"] < 0.7 else p.warning)
            rem = QLabel(row["remaining_display"])
            rem.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {rem_color};")
            top.addWidget(name, 1)
            top.addWidget(rem)
            lay.addLayout(top)

            mid = QLabel(f"Dipakai: {row['used_display']}  ·  Reset: {row['reset_every']} (berikutnya {row['reset_in']})")
            mid.setWordWrap(True)
            mid.setStyleSheet(f"font-size: 12px; color: {p.text_secondary};")
            lay.addWidget(mid)

            sub = QLabel(row["note"])
            sub.setWordWrap(True)
            sub.setStyleSheet(f"font-size: 11px; color: {p.text_muted};")
            lay.addWidget(sub)
            self._rows_container.addWidget(card)

    def _reset_counters(self) -> None:
        reset_usage_state(self._local_store)
        if self._on_reset:
            self._on_reset()
        self._render_rows()
        self.show_notice("Penghitung kuota lokal sudah direset.", ok=True)


class _ActionRowButton(QPushButton):
    """QPushButton whose sizing delegates to its internal wrapped layout."""

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        lay = self.layout()
        return lay.hasHeightForWidth() if lay is not None else super().hasHeightForWidth()

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        lay = self.layout()
        return max(50, lay.heightForWidth(width)) if lay is not None else super().heightForWidth(width)

    def sizeHint(self) -> QSize:  # noqa: N802
        lay = self.layout()
        if lay is None:
            return super().sizeHint()
        sh = lay.sizeHint()
        return QSize(sh.width(), max(50, sh.height()))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        lay = self.layout()
        if lay is None:
            return super().minimumSizeHint()
        sh = lay.minimumSize()
        return QSize(sh.width(), max(50, sh.height()))


class PengaturanView(QWidget):
    """3-column Liquid Glass settings layout matching Desktop · 05 Pengaturan."""

    pref_changed = Signal(str, object)
    google_workspace_updated = Signal()
    ai_keys_updated = Signal(dict)
    whatsapp_updated = Signal(dict)
    discord_updated = Signal(dict)
    request_activity_logs = Signal()
    sign_out_requested = Signal()

    def __init__(
        self,
        palette: ThemePalette,
        settings: NovaSettings,
        on_test_whatsapp: Optional[Callable[[], str]] = None,
        local_store: Any = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette
        self._settings = settings
        self._prefs: dict[str, Any] = {}
        self._on_test_whatsapp = on_test_whatsapp
        self._local_store = local_store

        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 24, 32, 24)
        outer.setSpacing(14)

        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(4)
        t_lbl = QLabel("Pengaturan")
        t_lbl.setStyleSheet("font-size: 34px; font-weight: 600; letter-spacing: -1px;")
        s_lbl = QLabel("Kelola akun, integrasi layanan, tampilan kaca, dan cara Nova menghubungimu.")
        s_lbl.setStyleSheet(f"font-size: 15px; color: {palette.text_secondary};")
        t_col.addWidget(t_lbl)
        t_col.addWidget(s_lbl)
        hdr.addLayout(t_col, 1)

        self._banner = QLabel()
        self._banner.setWordWrap(True)
        self._banner.hide()
        hdr.addWidget(self._banner)
        outer.addLayout(hdr)

        self._banner_timer = QTimer(self)
        self._banner_timer.setSingleShot(True)
        self._banner_timer.setInterval(4500)
        self._banner_timer.timeout.connect(self._banner.hide)

        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidgetResizable(True)
        grid_host = QWidget()
        grid_host.setStyleSheet("background: transparent;")
        cols = QHBoxLayout(grid_host)
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(16)

        # --- Column 1: Layanan terhubung + Akun & koneksi ---
        col1 = QVBoxLayout()
        col1.setSpacing(20)

        svc_card = GlassCard("card")
        svc_lay = QVBoxLayout(svc_card)
        svc_lay.setContentsMargins(22, 18, 22, 18)
        svc_lay.setSpacing(8)
        svc_lay.addWidget(self._card_header("Layanan terhubung"))
        svc_lay.addWidget(make_divider())
        self._gmail_status = QLabel("Belum diatur")
        self._cal_status = QLabel("Belum diatur")
        self._wa_status = QLabel("Webhook aktif")
        self._discord_status = QLabel("Belum diatur")
        svc_lay.addWidget(self._action_row("mail_card", "Gmail", "Baca dan ringkas email", self._gmail_status, self._open_google_dialog))
        svc_lay.addWidget(self._action_row("calendar_card", "Google Kalender", "Selalu minta izin dulu", self._cal_status, self._open_google_dialog))
        svc_lay.addWidget(self._action_row("chat", "WhatsApp", "Notifikasi HP atau Cloud API", self._wa_status, self._open_wa_dialog))
        svc_lay.addWidget(self._action_row("chat", "Discord", "Ringkasan channel & bot token", self._discord_status, self._open_discord_dialog))
        col1.addWidget(svc_card)

        acc_card = GlassCard("card")
        acc_lay = QVBoxLayout(acc_card)
        acc_lay.setContentsMargins(22, 18, 22, 18)
        acc_lay.setSpacing(8)
        acc_lay.addWidget(self._card_header("Akun & koneksi"))
        acc_lay.addWidget(make_divider())
        self._google_user_sub = QLabel("Masuk sebagai Alvin")
        self._db_status_lbl = QLabel("Terhubung")
        acc_lay.addWidget(self._action_row("shield", "Akun Google", "Klik untuk keluar sesi", QLabel("Aktif"), self.sign_out_requested.emit, sub_label_widget=self._google_user_sub))
        acc_lay.addWidget(self._action_row("monitor", "Layanan AI", "Server Supabase · Cadangan Ollama", QLabel("Atur"), self._open_ai_dialog))
        acc_lay.addWidget(self._action_row("clock_sm", "Batas penggunaan", "Sisa kuota & jadwal reset provider", QLabel("Lihat"), self._open_quota_dialog))
        acc_lay.addWidget(self._action_row("research_card", "Basis data", "Supabase · PostgreSQL", self._db_status_lbl, lambda: None))
        col1.addWidget(acc_card)
        col1.addStretch(1)
        cols.addLayout(col1, 1)

        # --- Column 2: Preferensi + Keamanan ---
        col2 = QVBoxLayout()
        col2.setSpacing(20)

        pref_card = GlassCard("card")
        pref_lay = QVBoxLayout(pref_card)
        pref_lay.setContentsMargins(22, 18, 22, 18)
        pref_lay.setSpacing(10)
        pref_lay.addWidget(self._card_header("Preferensi"))
        pref_lay.addWidget(make_divider())

        self._theme_sub = QLabel("Gelap · Bisa beralih ke terang")
        pref_lay.addWidget(
            self._action_row("moon", "Tampilan", "", QLabel("Ubah"), self._toggle_theme, sub_label_widget=self._theme_sub)
        )

        glass_hdr = QLabel("Efek kaca")
        glass_hdr.setStyleSheet("font-size: 14px; font-weight: 600;")
        glass_sub = QLabel("Intensitas blur dan kilau permukaan Liquid Glass")
        glass_sub.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        pref_lay.addWidget(glass_hdr)
        pref_lay.addWidget(glass_sub)

        self._glass_seg = LiquidSegmentedControl(["Light", "Medium", "Bold", "Off"], "Medium", palette)
        self._glass_seg.changed.connect(lambda v: self.pref_changed.emit("glass_effect", v))
        pref_lay.addWidget(self._glass_seg)

        pref_lay.addWidget(self._action_row("bell_sm", "Notifikasi", "Hanya yang penting", QLabel(""), lambda: None))
        pref_lay.addWidget(self._action_row("mic_btn", "Suara & bahasa", "Otomatis · Indonesia / Inggris", QLabel("Lokal"), lambda: None))
        col2.addWidget(pref_card)

        sec_card = GlassCard("card")
        sec_lay = QVBoxLayout(sec_card)
        sec_lay.setContentsMargins(22, 18, 22, 18)
        sec_lay.setSpacing(10)
        sec_lay.addWidget(self._card_header("Keamanan"))
        sec_lay.addWidget(make_divider())
        self._approval_switch = NovaSwitch(False)
        self._approval_switch.toggled_value.connect(lambda v: self.pref_changed.emit("require_approval", v))
        sec_lay.addWidget(self._toggle_row("shield", "Minta persetujuan dulu", "Matikan agar Nova bebas mengeksekusi semua perintah desktop", self._approval_switch))
        grant_all_btn = QPushButton("Aktifkan Akses Penuh")
        grant_all_btn.setProperty("secondaryBtn", True)
        grant_all_btn.setFixedHeight(32)
        grant_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        grant_all_btn.clicked.connect(self._grant_full_desktop_access)
        sec_lay.addWidget(self._action_row("move", "Akses penuh desktop", "Izinkan modifikasi file, layar, dan kontrol mouse/keyboard tanpa prompt", grant_all_btn, self._grant_full_desktop_access))
        sec_lay.addWidget(self._action_row("clock_sm", "Riwayat aktivitas", "Lihat semua tindakan Nova", QLabel(""), self.request_activity_logs.emit))
        self._awake_switch = NovaSwitch(True)
        self._awake_switch.toggled_value.connect(lambda v: self.pref_changed.emit("prevent_sleep", v))
        sec_lay.addWidget(self._toggle_row("monitor", "Cegah layar tidur", "Selama Nova berjalan", self._awake_switch))
        # Hidden switch kept only for compatibility with headless tests (Live View window removed).
        self._live_view_switch = NovaSwitch(False)
        self._live_view_switch.toggled_value.connect(lambda v: self.pref_changed.emit("ai_live_view_enabled", v))
        self._live_view_switch.hide()
        self._perm_mic_switch = NovaSwitch(True)
        self._perm_mic_switch.toggled_value.connect(lambda v: self.pref_changed.emit("perm_microphone", v))
        sec_lay.addWidget(
            self._toggle_row(
                "mic_btn",
                "Izin mikrofon",
                "Dengar perintah suara (saklar privasi Windows tetap diatur Alvin)",
                self._perm_mic_switch,
            )
        )
        self._perm_screen_switch = NovaSwitch(True)
        self._perm_screen_switch.toggled_value.connect(lambda v: self.pref_changed.emit("perm_screen_capture", v))
        sec_lay.addWidget(
            self._toggle_row(
                "eye",
                "Izin tangkapan layar",
                "Baca layar & verifikasi aksi (berlaku sampai dicabut)",
                self._perm_screen_switch,
            )
        )
        self._perm_input_switch = NovaSwitch(True)
        self._perm_input_switch.toggled_value.connect(lambda v: self.pref_changed.emit("perm_input_control", v))
        sec_lay.addWidget(
            self._toggle_row(
                "move",
                "Izin kontrol mouse & keyboard",
                "Jalankan tugas & modifikasi aplikasi di desktop",
                self._perm_input_switch,
            )
        )
        col2.addWidget(sec_card)
        col2.addStretch(1)
        cols.addLayout(col2, 1)

        # --- Column 3: Nova Pill ---
        pill_card = GlassCard("card")
        pill_lay = QVBoxLayout(pill_card)
        pill_lay.setContentsMargins(22, 18, 22, 18)
        pill_lay.setSpacing(10)

        p_hdr = QHBoxLayout()
        p_hdr.addWidget(self._card_header("Nova Pill"))
        p_hdr.addStretch(1)
        p_st = QLabel("Bisa disesuaikan")
        p_st.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        p_hdr.addWidget(p_st)
        pill_lay.addLayout(p_hdr)
        pill_lay.addWidget(make_divider())

        preview_box = GlassCard("inner")
        pv_lay = QVBoxLayout(preview_box)
        pv_lay.setContentsMargins(16, 16, 16, 14)
        pv_lay.setSpacing(8)
        self._mini_pill = QFrame()
        self._mini_pill.setObjectName("MiniPillPreview")
        self._mini_pill.setFixedSize(166, 44)
        self._mini_layout = QHBoxLayout(self._mini_pill)
        self._mini_layout.setContentsMargins(12, 6, 8, 6)
        self._mini_layout.setSpacing(14)
        self._mini_wave = PillWaveformWidget()
        self._mini_layout.addWidget(self._mini_wave)
        self._mini_mic = QPushButton()
        self._mini_mic.setFixedSize(30, 30)
        self._mini_mic.setIcon(load_svg_icon("mic_pill", size=15, dark_mode=True))
        self._mini_stop = QPushButton()
        self._mini_stop.setFixedSize(30, 30)
        self._mini_stop.setIcon(load_svg_icon("stop", size=15, dark_mode=True))
        self._mini_layout.addWidget(self._mini_mic)
        self._mini_layout.addWidget(self._mini_stop)
        self._mini_opacity = QGraphicsOpacityEffect(self._mini_pill)
        self._mini_pill.setGraphicsEffect(self._mini_opacity)
        pv_lay.addWidget(self._mini_pill, alignment=Qt.AlignmentFlag.AlignCenter)
        self._pv_cap = QLabel("Pratinjau · keadaan diam")
        self._pv_cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pv_cap.setWordWrap(True)
        self._pv_cap.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        pv_lay.addWidget(self._pv_cap)
        pill_lay.addWidget(preview_box)

        self._pill_visible_switch = NovaSwitch(True)
        self._pill_visible_switch.toggled_value.connect(lambda v: self._emit_pill_pref("pill_visible", v))
        pill_lay.addWidget(self._toggle_row("eye", "Tampilkan Nova Pill", "Melayang di atas jendela lain", self._pill_visible_switch))
        pill_lay.addWidget(self._action_row("keyboard", "Pintasan", "Panggil dari aplikasi mana pun", QLabel("Shift+Ctrl+Alt"), lambda: None))

        sz_lbl = QLabel("Ukuran")
        sz_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        sz_sub = QLabel("Tinggi kapsul dan tombol")
        sz_sub.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        pill_lay.addWidget(sz_lbl)
        pill_lay.addWidget(sz_sub)

        self._size_seg = LiquidSegmentedControl(["Kecil", "Sedang", "Besar"], "Sedang", palette)
        self._size_seg.changed.connect(lambda v: self._emit_pill_pref("pill_size", v))
        pill_lay.addWidget(self._size_seg)

        st_lbl = QLabel("Isi kapsul")
        st_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        st_sub = QLabel("Pilih kontrol yang tampil di Nova Pill")
        st_sub.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        pill_lay.addWidget(st_lbl)
        pill_lay.addWidget(st_sub)
        self._pill_style_seg = LiquidSegmentedControl(["Lengkap", "Ringkas", "Minimal"], "Lengkap", palette)
        self._pill_style_seg.changed.connect(lambda v: self._emit_pill_pref("pill_style", v))
        pill_lay.addWidget(self._pill_style_seg)

        ac_lbl = QLabel("Warna aksen")
        ac_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        ac_sub = QLabel("Pendar dan tombol aktif Nova Pill")
        ac_sub.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        pill_lay.addWidget(ac_lbl)
        pill_lay.addWidget(ac_sub)
        self._pill_accent_seg = LiquidSegmentedControl(["Elektrik", "Langit", "Sian"], "Elektrik", palette)
        self._pill_accent_seg.changed.connect(lambda v: self._emit_pill_pref("pill_accent", v))
        pill_lay.addWidget(self._pill_accent_seg)

        op_head = QHBoxLayout()
        op_lbl = QLabel("Opasitas")
        op_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        self._pill_opacity_val = QLabel("100%")
        self._pill_opacity_val.setStyleSheet(f"font-size: 12px; color: {palette.text_muted};")
        op_head.addWidget(op_lbl)
        op_head.addStretch(1)
        op_head.addWidget(self._pill_opacity_val)
        pill_lay.addLayout(op_head)
        self._pill_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._pill_opacity_slider.setRange(50, 100)
        self._pill_opacity_slider.setSingleStep(5)
        self._pill_opacity_slider.setPageStep(10)
        self._pill_opacity_slider.setValue(100)
        self._pill_opacity_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pill_opacity_slider.valueChanged.connect(self._on_pill_opacity_changed)
        pill_lay.addWidget(self._pill_opacity_slider)
        self._style_pill_slider()

        pill_lay.addWidget(self._action_row("move", "Posisi", "Tengah atas · bisa diseret", QLabel("Reset"), lambda: self.pref_changed.emit("pill_reset_pos", True)))

        self._shrink_switch = NovaSwitch(False)
        self._shrink_switch.toggled_value.connect(lambda v: self._emit_pill_pref("pill_auto_shrink", v))
        pill_lay.addWidget(self._toggle_row("clock_sm", "Tetap tampil penuh", "Nova Pill tidak pernah menutup otomatis saat memproses", self._shrink_switch))

        self._always_top_switch = NovaSwitch(True)
        self._always_top_switch.toggled_value.connect(lambda v: self._emit_pill_pref("pill_always_on_top", v))
        pill_lay.addWidget(self._toggle_row("layers", "Selalu di atas jendela lain", "Tidak tertutup saat membuka aplikasi lain", self._always_top_switch))

        self._fullscreen_switch = NovaSwitch(False)
        self._fullscreen_switch.toggled_value.connect(lambda v: self.pref_changed.emit("pill_over_fullscreen", v))
        self._fullscreen_switch.hide()

        self._autostart_switch = NovaSwitch(False)
        self._autostart_switch.toggled_value.connect(lambda v: self.pref_changed.emit("auto_start_windows", v))
        pill_lay.addWidget(self._toggle_row("power", "Mulai otomatis", "Aktif saat Windows menyala", self._autostart_switch))

        pill_lay.addStretch(1)
        cols.addWidget(pill_card, 1)

        scroll.setWidget(grid_host)
        outer.addWidget(scroll, 1)

    def show_feedback(self, message: str, ok: bool = True) -> None:
        """Display clean inline Liquid Glass feedback pill instead of system message boxes."""
        color = self._palette.success if ok else self._palette.warning
        self._banner.setText(message)
        self._banner.setStyleSheet(
            f"font-size: 13px; font-weight: 500; color: {color}; "
            f"background: {self._palette.card_subtle_bg}; border: 1px solid {color}; "
            f"border-radius: 16px; padding: 8px 16px;"
        )
        self._banner.show()
        self._banner_timer.start()

    def _card_header(self, title: str) -> QLabel:
        lbl = QLabel(title)
        lbl.setStyleSheet("font-size: 18px; font-weight: 600;")
        return lbl

    def _toggle_row(self, icon_name: str, title: str, sub: str, switch: NovaSwitch) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        lay.addWidget(make_icon_badge(icon_name, self._palette, size=38, icon_size=17))
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(title)
        t.setStyleSheet("font-size: 14px; font-weight: 600;")
        s = QLabel(sub)
        s.setWordWrap(True)
        s.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        col.addWidget(t)
        col.addWidget(s)
        lay.addLayout(col, 1)
        lay.addWidget(switch)
        return row

    def _action_row(
        self,
        icon_name: str,
        title: str,
        sub: str,
        status_lbl: QLabel,
        on_click,
        *,
        sub_label_widget: Optional[QLabel] = None,
    ) -> QPushButton:
        btn = _ActionRowButton()
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; text-align: left; border-radius: 14px; padding: 4px; }"
            " QPushButton:hover { background: rgba(255,255,255,0.06); }"
        )
        btn.clicked.connect(on_click)
        lay = QHBoxLayout(btn)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        lay.addWidget(make_icon_badge(icon_name, self._palette, size=38, icon_size=17))
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(title)
        t.setStyleSheet("font-size: 14px; font-weight: 600;")
        s = sub_label_widget or QLabel(sub)
        s.setWordWrap(True)
        s.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        col.addWidget(t)
        col.addWidget(s)
        lay.addLayout(col, 1)
        status_lbl.setStyleSheet(f"font-size: 12px; color: {self._palette.text_muted};")
        lay.addWidget(status_lbl)
        chev = QLabel()
        chev.setPixmap(load_svg_pixmap("chev", size=14, dark_mode=(self._palette.mode == "dark")))
        if not hasattr(self, "_chev_labels"):
            self._chev_labels: list[QLabel] = []
        self._chev_labels.append(chev)
        lay.addWidget(chev)
        btn.setMinimumHeight(52)
        return btn

    def _toggle_theme(self) -> None:
        current = self._prefs.get("theme", "dark")
        nxt = "light" if current == "dark" else "dark"
        self.pref_changed.emit("theme", nxt)

    def _open_google_dialog(self) -> None:
        dlg = GoogleWorkspaceDialog(
            self._settings,
            self._palette,
            on_connected=self.google_workspace_updated.emit,
            parent=self,
        )
        dlg.exec()
        self.google_workspace_updated.emit()

    def _open_wa_dialog(self) -> None:
        dlg = WhatsAppIntegrationDialog(
            self._settings,
            self._prefs,
            self._palette,
            on_test_webhook=self._on_test_whatsapp,
            parent=self,
        )
        if dlg.exec() == NovaGlassDialog.DialogCode.Accepted:
            self.whatsapp_updated.emit(
                {
                    "whatsapp_webhook_enabled": dlg.webhook_switch.isChecked(),
                    "whatsapp_priority_keywords": dlg.keywords_input.text().strip(),
                    "whatsapp_webhook_secret": dlg.webhook_secret_input.text().strip(),
                    "whatsapp_api_token": dlg.api_token_input.text().strip(),
                    "whatsapp_phone_number_id": dlg.phone_id_input.text().strip(),
                    "whatsapp_api_url": dlg.api_url_input.text().strip(),
                }
            )

    def _open_discord_dialog(self) -> None:
        dlg = DiscordIntegrationDialog(self._settings, self._palette, parent=self)
        if dlg.exec() == NovaGlassDialog.DialogCode.Accepted:
            self.discord_updated.emit(
                {
                    "discord_bot_token": dlg.bot_token_input.text().strip(),
                    "discord_guild_ids": dlg.guild_ids_input.text().strip(),
                    "discord_channel_ids": dlg.channel_ids_input.text().strip(),
                }
            )

    def _open_quota_dialog(self) -> None:
        dlg = UsageQuotaDialog(self._palette, local_store=self._local_store, parent=self)
        dlg.exec()

    def _open_ai_dialog(self) -> None:
        dlg = AIKeysDialog(self._settings, self._prefs, self._palette, parent=self)
        if dlg.exec() == NovaGlassDialog.DialogCode.Accepted:
            self.ai_keys_updated.emit(
                {
                    "ai_brain_mode": str(dlg.brain_mode.currentData() or "auto"),
                    "ai_ollama_model": dlg.ollama_model.text().strip() or self._settings.ollama_model,
                    "ai_monthly_limit_usd": dlg.deepseek_limit.text().strip() or "5.0",
                    "gemini_api_key": dlg.gemini_key.text().strip(),
                }
            )

    def _emit_pill_pref(self, key: str, value: Any) -> None:
        self._prefs = dict(self._prefs or {})
        self._prefs[key] = value
        self.pref_changed.emit(key, value)
        self._refresh_pill_preview()

    def _on_pill_opacity_changed(self, value: int) -> None:
        if getattr(self, "_syncing_pill_prefs", False):
            return
        self._pill_opacity_val.setText(f"{int(value)}%")
        self._emit_pill_pref("pill_opacity", round(float(value) / 100.0, 2))

    def _style_pill_slider(self) -> None:
        acc = self._palette.accent
        self._pill_opacity_slider.setStyleSheet(
            "QSlider { background: transparent; min-height: 22px; }"
            "QSlider::groove:horizontal { height: 6px; background: rgba(255,255,255,0.14); border-radius: 3px; }"
            f"QSlider::sub-page:horizontal {{ background: {acc}; border-radius: 3px; }}"
            "QSlider::handle:horizontal { width: 16px; height: 16px; margin: -5px 0; border-radius: 8px;"
            " background: #FFFFFF; border: 2px solid rgba(58,70,230,0.85); }"
        )

    def _refresh_pill_preview(self) -> None:
        """Update the settings preview capsule from current Nova Pill prefs."""
        prefs = self._prefs or {}
        size_name = str(prefs.get("pill_size", "Sedang"))
        style_name = str(prefs.get("pill_style", "Lengkap"))
        accent_name = str(prefs.get("pill_accent", "Elektrik"))
        try:
            opacity = float(prefs.get("pill_opacity", 1.0))
        except (TypeError, ValueError):
            opacity = 1.0
        opacity = max(0.5, min(1.0, opacity))
        auto_dim = bool(prefs.get("pill_auto_shrink", False))

        if size_name not in SIZE_PRESETS:
            size_name = "Sedang"
        if style_name not in PILL_STYLES:
            style_name = "Lengkap"
        if accent_name not in ACCENT_OPTIONS:
            accent_name = "Elektrik"
        _h, btn_sz, icon_sz = SIZE_PRESETS[size_name]
        scale = btn_sz / 30.0
        w = int(round(166 * scale))
        h = int(round(44 * scale))
        self._mini_pill.setFixedSize(w, h)
        self._mini_layout.setContentsMargins(int(round(12 * scale)), 6, 8, 6)
        self._mini_layout.setSpacing(int(round(14 * scale)))
        radius = btn_sz // 2
        self._mini_mic.setFixedSize(btn_sz, btn_sz)
        self._mini_stop.setFixedSize(btn_sz, btn_sz)
        self._mini_mic.setIcon(load_svg_icon("mic_pill", size=icon_sz, dark_mode=True))
        self._mini_stop.setIcon(load_svg_icon("stop", size=icon_sz, dark_mode=True))

        show_wave, show_stop = PILL_STYLES[style_name]
        self._mini_wave.setVisible(show_wave)
        self._mini_stop.setVisible(show_stop)

        r, g, b = ACCENT_OPTIONS[accent_name]
        self._mini_pill.setStyleSheet(
            f"#MiniPillPreview {{ background: rgba(10,12,18,0.90); border: 1px solid rgba({r},{g},{b},0.62);"
            f" border-radius: {radius}px; }}"
        )
        self._mini_mic.setStyleSheet(
            f"background: rgba({r},{g},{b},0.88); border: 1px solid rgba(255,255,255,0.45);"
            f" border-radius: {radius}px;"
        )
        self._mini_stop.setStyleSheet(
            f"background: rgba(255,255,255,0.10); border: 1px solid rgba(255,255,255,0.24);"
            f" border-radius: {radius}px;"
        )
        self._mini_opacity.setOpacity(max(0.3, opacity * (0.72 if auto_dim else 1.0)))
        self._pv_cap.setText(f"Pratinjau · {style_name} · {accent_name} · {int(round(opacity * 100))}%")

    def refresh_prefs(
        self,
        prefs: dict[str, Any],
        *,
        user_name: str,
        google_workspace_connected: bool,
        db_status: str,
        whatsapp_api_connected: bool = False,
        whatsapp_webhook_enabled: bool = True,
        discord_connected: bool = False,
    ) -> None:
        self._prefs = prefs
        self._google_user_sub.setText(f"Masuk sebagai {user_name}")
        self._gmail_status.setText("Aktif" if google_workspace_connected else "Perlu izin")
        self._cal_status.setText("Aktif" if google_workspace_connected else "Perlu izin")
        if whatsapp_api_connected:
            self._wa_status.setText("Cloud API aktif")
        elif whatsapp_webhook_enabled:
            self._wa_status.setText("Webhook aktif")
        else:
            self._wa_status.setText("Nonaktif")
        self._discord_status.setText("Bot aktif" if discord_connected else "Perlu token")
        self._db_status_lbl.setText(db_status)

        theme = prefs.get("theme", "dark")
        self._theme_sub.setText(
            "Gelap · Bisa beralih ke terang" if theme == "dark" else "Terang · Bisa beralih ke gelap"
        )
        glass = prefs.get("glass_effect", "Medium")
        self._glass_seg.set_active(str(glass), animate=True)

        sz = prefs.get("pill_size", "Sedang")
        self._size_seg.set_active(str(sz), animate=True)
        self._pill_style_seg.set_active(str(prefs.get("pill_style", "Lengkap")), animate=True)
        accent = str(prefs.get("pill_accent", "Elektrik"))
        if accent not in ("Elektrik", "Langit", "Sian"):
            accent = "Elektrik"
        self._pill_accent_seg.set_active(accent, animate=True)

        try:
            pct = int(round(float(prefs.get("pill_opacity", 1.0)) * 100))
        except (TypeError, ValueError):
            pct = 100
        pct = max(50, min(100, pct))
        self._syncing_pill_prefs = True
        self._pill_opacity_slider.setValue(pct)
        self._syncing_pill_prefs = False
        self._pill_opacity_val.setText(f"{pct}%")

        self._approval_switch.set_state_silent(bool(prefs.get("require_approval", False)))
        self._awake_switch.set_state_silent(bool(prefs.get("prevent_sleep", True)))
        self._live_view_switch.set_state_silent(bool(prefs.get("ai_live_view_enabled", False)))
        self._perm_mic_switch.set_state_silent(bool(prefs.get("perm_microphone", True)))
        self._perm_screen_switch.set_state_silent(bool(prefs.get("perm_screen_capture", True)))
        self._perm_input_switch.set_state_silent(bool(prefs.get("perm_input_control", True)))
        self._pill_visible_switch.set_state_silent(bool(prefs.get("pill_visible", True)))
        self._shrink_switch.set_state_silent(bool(prefs.get("pill_auto_shrink", False)))
        self._always_top_switch.set_state_silent(bool(prefs.get("pill_always_on_top", True)))
        self._fullscreen_switch.set_state_silent(bool(prefs.get("pill_over_fullscreen", False)))
        self._autostart_switch.set_state_silent(bool(prefs.get("auto_start_windows", False)))
        self._refresh_pill_preview()

    def _grant_full_desktop_access(self) -> None:
        self._approval_switch.set_state_silent(False)
        self._perm_mic_switch.set_state_silent(True)
        self._perm_screen_switch.set_state_silent(True)
        self._perm_input_switch.set_state_silent(True)
        self.pref_changed.emit("require_approval", False)
        self.pref_changed.emit("perm_microphone", True)
        self.pref_changed.emit("perm_screen_capture", True)
        self.pref_changed.emit("perm_input_control", True)
        self.show_feedback("Akses penuh desktop aktif (modifikasi & kontrol tanpa persetujuan per aksi).", ok=True)

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        is_dark = palette.mode == "dark"
        for chev in getattr(self, "_chev_labels", []):
            chev.setPixmap(load_svg_pixmap("chev", size=14, dark_mode=is_dark))
        self._style_pill_slider()
        self._refresh_pill_preview()
