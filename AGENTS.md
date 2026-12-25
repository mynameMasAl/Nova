# Aturan Desain & Arsitektur Nova (WAJIB DIBACA SEBELUM MEMBUAT / MENGUBAH UI)

Referensi utama:
- Desain Figma Nova (`Desktop · 01 Masuk` .. `Desktop · 07 Nova Pill`, `Nova Pill · Keadaan`, `09 · Beranda terang`, `03 · Asisten suara`)
- `Rancangan Nova.md` (PRD, SRS, Design System, Panduan Desain, Pembaruan Teknis v3)

## Token Visual & Tema (Mengikuti Desain Figma Nova)
- **Aksen tunggal (Biru Elektrik / Jarvis):** `#3A46E6` / `#3B45E5` / `#3D8BFF` (dark), `#1F6FEB` (light). Tidak ada gradasi ungu atau pelangi di latar maupun tombol.
- **Latar Mode Gelap:** `#05060A` dengan dua pendar biru lembut (`Cahaya biru 1` dan `Cahaya biru 2`) di latar, sidebar `rgba(255, 255, 255, 0.06)` + border `rgba(255, 255, 255, 0.18)`.
- **Latar Mode Terang:** `#F5F6FB` dengan teks utama `#1B1E24`, kartu `rgba(255, 255, 255, 0.65)`, border `#FFFFFF`.
- **Permukaan Kartu Kaca:** `rgba(255, 255, 255, 0.10)` – `0.14`, border `rgba(255, 255, 255, 0.28)`, radius konsisten (`16`, `20`, `22`, `24`, `28`, `32` px sesuai komponen Figma).
- **Status Warna (hanya untuk status):** sukses `#3DD68C`, peringatan `#F5B73D`, bahaya/error `#FF5C6C` / `#FF6B6B`.
- **Tipografi:** `Inter`, ketebalan Regular (`400`), Medium (`500`), SemiBold (`600`), ukuran skala konsisten.
- **Ikon:** Menggunakan aset SVG garis dari `desktop/nova_server/assets/icons/` (tidak menggunakan emoji sebagai ikon).
- **Glow:** Efek pendar hanya untuk orb suara, status aktif aksen biru, dan Nova Pill saat mendengarkan.
- **Keamanan & Persetujuan:** Aksi berisiko/destruktif (tambah/ubah Google Calendar, pindah/hapus banyak berkas, jalankan skrip, kirim pesan/email) wajib lewat gerbang persetujuan (`approvals`) dan kedaluwarsa 1 jam.
- **Kerahasiaan:** Kunci API AI (Gemini, DeepSeek) disimpan terenkripsi **di server Supabase** (Vault / Edge Function Secrets melalui fungsi `ai-proxy` terotentikasi JWT), tidak disimpan di berkas lokal laptop, Git, maupun aplikasi mobile. Token OAuth lokal (Google Workspace refresh token, `NOVA_TOKEN_ENCRYPTION_KEY`) dienkripsi Fernet di desktop, sedangkan model lokal (`Ollama`, `faster-whisper`, `Piper TTS`) berjalan offline di laptop.
