# Nova — Asisten Pribadi Desktop & Mobile

Nova adalah asisten pribadi lintas perangkat (Windows Desktop + Android Mobile + Supabase Cloud Relay) dengan antarmuka **Liquid Glass**, kontrol suara dua bahasa (Indonesia & Inggris), dan gerbang persetujuan keamanan (*Approval Gate* 1 jam) untuk aksi berisiko.

## Arsitektur Singkat

```text
[Nova Mobile (Flutter / Android)]
       │  (Supabase Auth Google + RLS + Realtime)
       ▼
[Supabase Cloud (Postgres, Vault, Edge Function `ai-proxy`)]
       │  (jobs `mobile_live_v1`, approvals, modes, tasks)
       ▼
[Nova Desktop (Python / PySide6 + FastAPI 127.0.0.1:8787)]
   ├── STT lokal: `faster-whisper` (`base` multibahasa, int8 di CPU, dimuat saat Nova dibuka)
   ├── TTS gratis: Microsoft Edge Neural TTS (`id-ID-ArdiNeural`, dll.) + Piper offline
   ├── Screen Reader lokal: in-process Windows UI Automation (`uiautomation`, ~32 ms warm)
   └── AI Router: `ai-proxy` (DeepSeek -> Gemini Flash) + fallback Ollama lokal
```

## Fitur Utama
- **Desktop (`desktop/`):**
  - Nova Pill mengambang Liquid Glass (selalu di tengah saat melebar, mikrofon *hands-free* terus aktif sampai dimatikan).
  - Pembuka aplikasi Windows dinamis (`Get-StartApps`) + *fast-intent* deterministik tanpa jeda LLM (`buka CapCut`, `buka WhatsApp`, `lihat layar`, dll.).
  - Pembaca elemen layar lokal via **Windows UI Automation** (`window_labels.py`) — melewati password, input `Edit`, dan elemen *offscreen*.
  - Akses penuh desktop aktif secara bawaan (`require_approval = False`, izin layar & kontrol mouse/keyboard aktif) agar perintah langsung dieksekusi; gerbang persetujuan 1 jam dapat diaktifkan kembali kapan saja di `Pengaturan → Keamanan`. Jendela preview screen-record *Nova Live View* dihapus sesuai permintaan.
  - Prompt UAC Windows dan jendela sensitif (bank/OTP/password) tetap dijaga sistem.
- **Mobile (`mobile/`):**
  - Desain Liquid Glass *frosted* (mode Gelap & Terang), navigasi *bouncy*, pengaturan suara dwibahasa **Edge Neural TTS** (8 profil suara ID/EN).
  - **Nova Pill system-wide native Android** (`NovaPillOverlayService.kt` via `SYSTEM_ALERT_WINDOW`) melayang di atas aplikasi lain saat Nova di latar belakang, serta tetap tampil di dalam aplikasi saat aktif.
  - Prompt & menu **Izin & overlay sistem** (`Tampil di atas aplikasi lain`, `Akses penyimpanan`, `Mikrofon & notifikasi`).
  - Mode **`Live Gratis (Tanpa Kuota)`** otomatis saat kuota Gemini Live (`429`) tercapai: Android `SpeechRecognizer` → kontrol PC `jobs (mobile_live_v1)` / `ai-proxy` DeepSeek → Edge Neural TTS.
  - Wajib login akun Google (`AccountGate`) dan membersihkan konfirmasi akun saat *sign out*.
- **Backend (`supabase/` & `backend/`):**
  - Edge Function `ai-proxy` menyimpan `DEEPSEEK_API_KEY` dan `GEMINI_API_KEY` di **Supabase Vault** (tidak pernah disimpan di repo atau APK).
  - RLS berbasis `user_id` di tabel utama + audit `command_log`.

## Menjalankan Secara Lokal

### 1. Desktop (Windows)
```powershell
cd desktop
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\pythonw.exe run_nova.py
```
Atau jalankan pintasan `Nova Desktop.lnk` / `release\Jalankan Nova Desktop.bat`. Endpoint kesehatan lokal: `http://127.0.0.1:8787/health`.

### 2. Mobile (Flutter Android)
```powershell
cd mobile
flutter pub get
flutter build apk --release `
  --dart-define=SUPABASE_URL=https://<project>.supabase.co `
  --dart-define=SUPABASE_PUBLISHABLE_KEY=sb_publishable_<key>
```

## Pengujian
```powershell
# Desktop
cd desktop && .\.venv\Scripts\python.exe -m pytest -q --disable-warnings --tb=short

# Mobile
cd mobile && flutter analyze --no-pub && flutter test --no-pub
```

## Benchmark Latensi Terukur (AMD Ryzen 5 5600H, 12 threads, CPU-only)
| Komponen | Sebelum | Sesudah | Catatan |
| --- | --- | --- | --- |
| Pembaca elemen layar lokal (`window_labels`) | 645 ms (PowerShell UIA) | **32 ms** warm / 309 ms cold | In-process `uiautomation` COM |
| STT `faster-whisper small` (`int8`) | 2,07 s load + 2,32 s transkripsi (`threads=4`) | **0 s** saat perintah (warm startup) + **1,82 s** transkripsi (`threads=8`) | 22% lebih cepat di CPU |
| Cloud LLM `ai-proxy` (`deepseek-chat`) | — | **1,84 s** (warm) / 6,67 s health cold | Opsi tercepat berikutnya: **Groq** (~100–150 ms TTFT free tier) |

## Keamanan
Lihat [SECURITY_CHECKLIST.md](./SECURITY_CHECKLIST.md) untuk daftar lengkap audit keamanan, status 40 item kesiapan produksi, dan langkah tindak lanjut (rotasi API key, keystore rilis Android, backup database, dll.).
