# Nova Security & Production Readiness Checklist

Status diperbarui setelah **security test mendalam 26 Desember 2026** dan pemindaian rahasia repositori.
Legenda: `[x]` selesai & terverifikasi · `[~]` sebagian / siap dasar · `[ ]` perlu tindakan pengguna / belum diaktifkan · `N/A` tidak berlaku untuk arsitektur saat ini.

## Temuan Security Test 26 Desember 2026 (Sudah Diperbaiki Lokal)
- **[HIGH — FIXED] Command Injection & Skema URI Berbahaya pada `open_target()` / `ScreenOpenTool`:** Sebelumnya `cmd /c start "" <target>` menerima metakarakter `%`, `^`, `!`, `;`, `&`, `|` serta skema `javascript:`/`vbscript:`/`data:`/`file:` (dan bypassed saat `require_approval = False`). Kini difilter ketat di `desktop/nova_desktop/system/desktop_controller.py` dan `desktop/nova_desktop/tools/screen_tool.py` (URL `http/https` tetap diizinkan via `urlparse`).
- **[HIGH — FIXED] Pembacaan/Pemindahan/Penghapusan Berkas Sensitif pada `files_tool.py`:** Sebelumnya `files_read` dapat membaca `desktop/.env` (53 B) dan `desktop/.nova_data/.fernet.key` (44 B). Kini `is_sensitive_path()` memblokir `.env*` (kecuali `.env.example`), `.fernet.key`, `*.key/*.pem/*.jks/*.keystore/*.enc`, `.nova_data`, `.ssh/.gnupg/.aws`, serta direktori sistem Windows pada operasi tulis.
- **[MEDIUM — FIXED] Validasi Path & Prompt Injection pada Tool Eksternal:** `discord_tool.py` membatasi `channel_id` hanya angka (mencegah path traversal API); `whatsapp_tool.py` membungkus hasil baca tugas dengan `wrap_untrusted_data` dan mewajibkan `https://` (atau loopback lokal) pada `custom_url`.
- **[MEDIUM — FIXED] Batas Upload & Memori Server FastAPI:** `/speech/transcribe` dibatasi `25 MB` (HTTP `413`), dan `rate_buckets` kini memangkas IP kedaluwarsa saat >256 entri (`desktop/nova_desktop/api/app.py`).
- **[MEDIUM — HARDENED LOKAL, BELUM DEPLOY] Edge Function `supabase/functions/ai-proxy/index.ts`:** Ditambahkan header `X-Content-Type-Options: nosniff` + `Cache-Control: no-store`, batas ukuran payload `chat`/`vision`/`tts` (HTTP `413`), serta allowlist model DeepSeek (`deepseek-chat`, `deepseek-reasoner`). *Perlu deploy ulang ke Supabase setelah disetujui.*
- **[LOW — FIXED] Inkonsistensi Docstring & `.gitignore`:** Docstring `permissions.py` disinkronkan dengan default aktif penuh; `release/nova-desktop-windows/` ditambahkan ke `.gitignore`.
- **[OPEN — DEFENSE-IN-DEPTH]:** CORS `*` di `ai-proxy` (termitigasi Bearer JWT), `ALLOWED_USER_ID` fail-open jika secret kosong (pastikan selalu terisi di Vault & `.env`), token WS lewat query param `?token=`, refleksi pesan error upstream (`detail=str(exc)`), fallback `.fernet.key` plaintext saat keyring gagal, serta `desktop/.venv` belum memiliki `pip-audit` untuk audit CVE otomatis.

## Prioritas Tinggi (Tindakan Segera Pemilik Repo)
1. **Rotasi API key yang pernah ditempel di percakapan:** Segera ganti/rotasi `GEMINI_API_KEY` dan `DEEPSEEK_API_KEY` di dashboard Google AI Studio / DeepSeek lalu perbarui nilainya di **Supabase Vault**. Hasil pemindaian kode lokal menunjukkan **`0` rahasia bocor (`SECRET_HITS: []`)**.
2. **Aktifkan Leaked Password Protection di Supabase Auth:** Temuan advisor Supabase (`auth_leaked_password_protection`, level `WARN`). Aktifkan di *Dashboard → Authentication → Providers / Attack Protection*.
3. **Keystore rilis Android:** Saat ini `mobile/android/app/build.gradle.kts` masih memakai `signingConfigs.getByName("debug")` dan `applicationId = "com.example.nova_mobile"`. Sebelum distribusi Play Store, buat keystore produksi (`key.properties` sudah masuk `.gitignore`) dan ganti `applicationId`.
4. **Opsional latensi terendah (Groq Free Tier):** Pengukuran benchmark menempatkan **Groq** (~100–150 ms TTFT, free tier `10 RPM / 100 RPD`, Whisper `30 mnt/jam`, `2 jam/hari`) sebagai opsi teks/STT cloud tercepat. Untuk pembacaan layar, Nova tetap memakai **Windows UI Automation lokal** (~32 ms) agar tangkapan layar tidak dikirim ke penyedia baru tanpa izin eksplisit.

## Audit 40 Item Kesiapan Produksi & Keamanan

| # | Item | Status | Keterangan / Lokasi |
| --- | --- | :---: | --- |
| 1 | Add CI/CD | `[x]` | `.github/workflows/ci.yml` (secret scan, desktop pytest, mobile analyze & test) |
| 2 | Add unit tests | `[x]` | `desktop/tests/` (pytest) & `mobile/test/` (flutter test) |
| 3 | Add smoke tests | `[x]` | `/health`, `test_nova_desktop.py`, `test_mobile_live.py`, `agenda_test.dart` |
| 4 | Add regression tests | `[x]` | `desktop/tests/test_bugfixes.py` (pill, mic, CapCut, UIA, rate limit, context cap) |
| 5 | Validate SEO and AEO | `N/A` | Aplikasi native Windows Desktop & Android Mobile (bukan situs web publik) |
| 6 | Add alerting | `[ ]` | Belum ada integrasi PagerDuty/Slack/Telegram uptime alert |
| 7 | Include performance monitoring | `[~]` | Benchmark latensi tercatat di `README.md`; belum ada APM/OpenTelemetry |
| 8 | Create analytics | `[ ]` | Sengaja minimal demi privasi; tidak ada SDK pelacak pihak ketiga |
| 9 | Check auth on every endpoint | `[x]` | Semua route FastAPI kecuali `/health` memakai `Depends(require_auth)`; `/chat` WS memakai `verify_websocket_auth`; `ai-proxy` verifikasi Bearer JWT + `ALLOWED_USER_ID` |
| 10 | Run a dependency audit | `[~]` | `requirements.txt` & `pubspec.yaml` dipin; `pip-audit`/`osv-scanner` belum terinstal di mesin lokal (`desktop/.venv` tanpa modul `pip`) — disarankan tambah job `pip-audit` di CI |
| 11 | Test it on multiple devices | `[~]` | Teruji di desktop Windows + emulator/APK Android pengguna; perlu uji lintas OEM/layar kecil tambahan |
| 12 | Test it on slow networks | `[~]` | Fallback offline STT/TTS + `Live Gratis` + polling `mobile_live_v1`; perlu uji throttling jaringan nyata |
| 13 | Set spend caps and billing alerts | `[~]` | Desktop `deepseek_monthly_limit_usd` aktif di `config.py`; set batas tagihan keras di dashboard DeepSeek/Google |
| 14 | Back up your database | `[ ]` | Aktifkan backup terjadwal Supabase (Pro) atau `pg_dump` berkala terenkripsi |
| 15 | Actually test a restore | `[ ]` | Jadwalkan latihan restore `pg_dump` ke proyek staging |
| 16 | Have a rollback plan for bad deploys | `[~]` | Riwayat Git + APK rilis terpisah + Edge Function versioning di Supabase; dokumentasikan SOP rollback |
| 17 | Keep secrets out of the repo | `[x]` | `.gitignore` diperketat (`.nova_data/`, `.env`, `*.key`, `*.jks`, APK, export chat); regex scan CI + lokal = 0 temuan |
| 18 | Rotate any keys that leaked | `[ ]` | **Wajib dilakukan pemilik akun** untuk Gemini & DeepSeek key yang pernah dibagikan di chat |
| 19 | Add rate limiting | `[x]` | Middleware sliding-window `120 req/menit` per IP di `desktop/nova_desktop/api/app.py` (HTTP `429`) |
| 20 | Add error tracking | `[ ]` | Belum terhubung Sentry/GlitchTip |
| 21 | Add logging | `[x]` | Logging desktop ke `desktop/.nova_data/logs/nova_desktop.log` + audit `command_log` di Supabase |
| 22 | Set up uptime monitoring | `[ ]` | Belum ada ping eksternal (karena server desktop berjalan lokal di `127.0.0.1:8787`) |
| 23 | Create a staging environment | `[ ]` | Belum ada proyek Supabase staging terpisah |
| 24 | Set up custom domain and SSL | `N/A` | Server desktop lokal loopback `127.0.0.1`; cloud memakai HTTPS Supabase |
| 25 | Configure email auth (SPF/DKIM/DMARC) | `N/A` | Login memakai Google OAuth (Supabase Auth) |
| 26 | Real 404, 500, empty, and loading states | `[~]` | Mobile punya state kosong/loading/offline/error di layar utama & `MasukScreen`; API return JSON `401/403/404/409/429/500/503` |
| 27 | Write evals | `[~]` | Uji intents, `edge_tts`, `live_laptop`, dan STT sintetis sudah ada; perlu dataset evaluasi suara Indonesia asli |
| 28 | Test for prompt injection | `[x]` | `wrap_untrusted_data` di `prompts.py` (Gmail, Discord, dan kini WhatsApp tasks) + aturan sistem anti-eksekusi + uji regresi `test_security_hardening_regression` |
| 29 | Add fallback when model API goes down | `[x]` | DeepSeek → Gemini Flash → Ollama lokal; Gemini Live `429` → `Live Gratis` (Android STT + Edge TTS) |
| 30 | Handle token limits and context overflow | `[x]` | `NovaAgentLoop` membatasi 20 pesan & maks `24.000` karakter (maks `6.000` char/pesan) |
| 31 | Make it accessible | `[~]` | Label/kontras tinggi, dark & light mode, *waveform* & TTS; perlu audit TalkBack/screen reader menyeluruh |
| 32 | Add a privacy policy and terms | `[ ]` | Tambahkan URL kebijakan privasi & syarat layanan sebelum rilis publik Play Store |
| 33 | Add cookie consent | `N/A` | Tidak memakai web tracker / cookie periklanan |
| 34 | Let users delete their account and data | `[ ]` | Tambahkan tombol/endpoint hapus akun & data Supabase sebelum rilis publik |
| 35 | Make sure password reset works | `N/A` | Autentikasi menggunakan Google OAuth |
| 36 | Make sure email verification works | `N/A` | Google OAuth menangani verifikasi email |
| 37 | Add OG images and a favicon | `[x]` | Ikon custom Nova Liquid Glass di desktop (`nova_icon.ico`) & Android adaptive/round icon (`ic_launcher*`) |
| 38 | Optimize images | `[x]` | Ikon vektor SVG garis dipakai lintas desktop & mobile (font Material icon di-*tree-shake* 99,9%) |
| 39 | Set up caching | `[x]` | Cache daftar aplikasi Windows (`Get-StartApps`), klip audio ack, LRU cache MP3 Edge TTS, & `jwks` cache |
| 40 | Write a README | `[x]` | `README.md` root lengkap dengan arsitektur, cara jalan, pengujian, benchmark, dan tautan keamanan |

## Catatan Mode Akses Penuh Desktop & Izin Android
- **Desktop (`require_approval = False` secara bawaan):** Sesuai permintaan pemilik, semua perintah desktop langsung dieksekusi tanpa menunggu persetujuan per aksi (termasuk izin `screen_capture` & `input_control`). Toggle **"Minta persetujuan dulu"** tetap tersedia di `Pengaturan → Keamanan` untuk mengaktifkan kembali *Approval Gate* 1 jam. Guard UAC Windows dan jendela sensitif (bank/OTP/password) tetap aktif.
- **Android (`SYSTEM_ALERT_WINDOW` + *scoped storage*):** Dipakai khusus agar **Nova Pill** dapat melayang di atas aplikasi lain (`NovaPillOverlayService`) dan Nova dapat membaca media dengan izin terukur (`READ_MEDIA_IMAGES`, `READ_MEDIA_VIDEO`, `READ_MEDIA_AUDIO` di Android 13+; `READ_EXTERNAL_STORAGE` / `WRITE_EXTERNAL_STORAGE` di versi lebih lama). `MANAGE_EXTERNAL_STORAGE` dan `BIND_ACCESSIBILITY_SERVICE` sudah dihapus dari manifest agar tidak diblokir Google Play Protect.

## Header Keamanan HTTP (FastAPI Desktop)
Semua respons server lokal `desktop/nova_desktop/api/app.py` menyertakan:
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: no-referrer`
- `Cache-Control: no-store`
