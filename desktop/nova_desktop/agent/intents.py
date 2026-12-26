"""Deterministic fast-intent router for simple, high-frequency Nova desktop commands.

Small local LLMs (and vision-less fallbacks) often fail to call tools reliably for
plain commands like "buka file explorer". This router recognizes a handful of
unambiguous Indonesian/English commands before the LLM turn so they always work,
while still honoring the approval gate for sensitive actions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

_PREFIX_RE = re.compile(
    r"^(?:(?:tolong|mohon|please|nova|coba|bisa|bisakah|mau|aku\s+mau|saya\s+mau|"
    r"ingin|aku\s+ingin|saya\s+ingin|hey|hai|halo|oy|eh|oke|ok|okay|nah|ya|yah|"
    r"sip|baik|sekarang|kamu|langsung|gas|ayo|yuk|bantu|bantuin|ee+|emm+|gue\s+mau|saya\s+minta)[,\s]+)+",
    re.IGNORECASE,
)
_SUFFIX_RE = re.compile(r"(?:\s+(?:dong|ya|yah|deh|sih|kak|min|bro|gan|please|tolong))+$", re.IGNORECASE)
_EDGE_PUNCT_RE = re.compile(r"^[\s,.!?;:\"'“”]+|[\s,.!?;:\"'“”]+$")

_SCREEN_VIEW_RE = re.compile(
    r"\b(?:lihat(?:kan)?|liat|lihatlah|cek|cekkan|periksa|baca|analisis|analisa|intip|scan|"
    r"pantau|amati|awasi|tampilkan|kasih\s+lihat|kasi\s+lihat)\b[^.!?]{0,36}"
    r"\b(?:layar|screen|tampilan|desktop)\b"
    r"|\bapa\s+(?:yang\s+)?(?:sedang\s+|lagi\s+)?(?:tampil|ada|terlihat|terpampang)\s+(?:di|pada)\s+layar\b"
    r"|\b(?:isi|kondisi)\s+layar\b",
    re.IGNORECASE,
)

_SCREEN_CONTROL_RE = re.compile(
    r"^(?:kontrol\s+layar|kerjakan\s+di\s+layar|kerjakan\s+di\s+desktop|operasikan\s+layar|"
    r"jalankan\s+di\s+layar|bantu\s+kerjakan\s+di\s+layar)\s*[:\-]?\s*(.+)$",
    re.IGNORECASE,
)
_CHAIN_RE = re.compile(
    r"\b(?:lalu|kemudian|terus|trus|setelah\s+itu|abis\s+itu|habis\s+itu|lanjut|"
    r"dan\s+ketik|dan\s+klik|dan\s+buka|dan\s+tekan|dan\s+cari)\b",
    re.IGNORECASE,
)
_SHOW_RE = re.compile(
    r"\b(?:tunjukkan|tunjukin|tunjukan|perlihatkan|show\s+me|di\s+mana)\b",
    re.IGNORECASE,
)
_SHOW_HINT_WORDS = ("layar", "screen", "tombol", "menu", "letak", "lokasi", "posisi", "di mana", "ikon", "kolom")

_VERB_OPEN_RE = re.compile(
    r"^(buka(?:kan|in)?|open|tampilkan|show|jalankan|jalanin|launch|start|nyalakan)\s+(.+)$",
    re.IGNORECASE,
)
_VERB_CLOSE_RE = re.compile(
    r"^(?:tutup(?:kan|in)?|close|matikan|matin|keluar(?:kan)?\s+dari|keluarkan|hentikan|quit|exit|kill)\s+(.+)$",
    re.IGNORECASE,
)
_FLEX_CLOSE_RE = re.compile(
    r"\b(?:tutup(?:kan|in)?|di\s*tutup(?:kan|in)?|nutup(?:in)?|close(?:d)?|"
    r"matikan|matiin|matin|di\s*mati(?:kan|in)|keluar(?:kan)?\s+dari|keluarkan|"
    r"hentikan|di\s*hentikan|quit|exit|kill)\b",
    re.IGNORECASE,
)
_FLEX_OPEN_RE = re.compile(
    r"\b(?:buka(?:kan|in)?|di\s*buka(?:kan|in)?|bukain|open|"
    r"jalankan|jalanin|di\s*jalankan|launch|start|nyalakan|di\s*nyalakan)\b",
    re.IGNORECASE,
)
_NEG_OR_QUESTION_RE = re.compile(
    r"(?:\?|\b(?:jangan|gak\s+usah|ga\s+usah|nggak\s+usah|tidak\s+usah|gak\s+jadi|ga\s+jadi|"
    r"batal(?:kan)?|apakah|bagaimana|gimana|kenapa|mengapa|kapan|cara\s+)\b)",
    re.IGNORECASE,
)
_FLEX_FILLER_RE = re.compile(
    r"\b(?:saya|aku|gue|gw|kamu|nova|tolong(?:in)?|bantu(?:in)?|mohon|coba|bisa|bisakah|mau|pengen|ingin|"
    r"perlu|harus|langsung|aja|saja|dong|ya|yah|deh|sih|nih|tuh|itu|ini|nya|"
    r"nggak|gak|ga|tidak|dulu|bentar|sebentar|kali|minta|harap|agar|biar|buat|"
    r"yuk|ayo|gas|yaudah|udah|sudah|oke|ok|okay|sekarang|nanti|terus|kan|kok|"
    r"kak|min|bro|gan|please|now|aplikasi(?:nya)?|apps?|program|software|"
    r"jendela(?:nya)?|windows?|yang|sedang|lagi|terbuka|aktif|jalan|berjalan|"
    r"di\s+(?:desktop|laptop|pc|komputer|layar|windows(?:\s+pc)?))\b",
    re.IGNORECASE,
)
_SCROLL_RE = re.compile(r"(?:g[uo]lir(?:kan)?|goli|scroll)\s+(?:k[ea]\s*)?(atas|bawah|up|down)", re.IGNORECASE)
_SCREEN_PLAIN_RE = re.compile(
    r"(?:lihat|liat|cek|periksa|baca|pantau)(?:kan)?\s+(?:layar|screen|desktop)(?:\s+(?:saya|laptop|ini))?",
    re.IGNORECASE,
)
_BROWSER_RE = re.compile(r"\b(?:brave|chrome|google\s+chrome|browser|edge|firefox)\b", re.IGNORECASE)
_UI_ACTION_RE = re.compile(r"\b(?:ketik|klik|tulis|cari|tekan|scroll|geser|pilih|hapus|simpan|masuk)\b", re.IGNORECASE)
_CHAIN_SPLIT_RE = re.compile(r"\b(?:dan|lalu|kemudian|terus)\b", re.IGNORECASE)
_TRAILING_NYA_RE = re.compile(r"(?:-?\s*nya)$", re.IGNORECASE)

_STT_COMBINED_RE = re.compile(
    r"\b(?:"
    r"(?P<buka>bura|bukak|bukaa|buka\s+in)"
    r"|(?P<jendela>cendela)"
    r"|(?P<chatgpt>ccpt|ccpd|cat\s*gpt|cet\s*gpt|chat\s*gbt|chat\s*g\s*pt|chagpt|cgpt)"
    r"|(?P<capcut>cct|c\s+c\s+t|cat\s*cut|cap\s*cut|cap\s*cat|cap\s*card|kep\s*cut|kep\s*kat|kap\s*cut|kap\s*kat|cup\s*cut|cepcut|ceptut)"
    r"|(?P<blender>blander|blendar)"
    r"|(?P<chrome>gugel\s*krome?|google\s*krome?|gugle\s*chrome)"
    r"|(?P<whatsapp>whatapp|watsap|watsapp|wa\s+app)"
    r")\b",
    re.IGNORECASE,
)

_STT_REPLACEMENTS: dict[str, str] = {
    "buka": "buka",
    "jendela": "jendela",
    "chatgpt": "ChatGPT",
    "capcut": "CapCut",
    "blender": "Blender",
    "chrome": "Google Chrome",
    "whatsapp": "WhatsApp",
}


def _stt_replacer(match: re.Match[str]) -> str:
    group = match.lastgroup
    return _STT_REPLACEMENTS.get(group, match.group(0)) if group else match.group(0)


def fix_stt_typos(text: str) -> str:
    """Single-pass compiled normalizer for frequent Indonesian/English STT typos."""
    if not text:
        return text
    return _STT_COMBINED_RE.sub(_stt_replacer, text)


def _fix_stt_typos(text: str) -> str:
    return fix_stt_typos(text)

_EXPLORER_NAMES = {
    "file explorer",
    "file eksplorer",
    "explorer",
    "eksplorer",
    "windows explorer",
    "windows eksplorer",
    "explorer.exe",
    "file manager",
    "filemanager",
    "berkas penjelajah",
    "penjelajah berkas",
    "folder explorer",
    "my computer",
    "this pc",
}

_EXPLORER_AT_RE = re.compile(
    r"^(?:file\s+explorer|file\s+eksplorer|windows\s+explorer|windows\s+eksplorer|explorer|eksplorer|"
    r"file\s+manager)\s+(?:di\s+folder|ke\s+folder|di|ke|menuju|at|in)\s+(.+)$",
    re.IGNORECASE,
)

_FOLDER_OPEN_RE = re.compile(
    r"^(?:folder|direktori|directory|dir|berkas|file)\s+(.+)$",
    re.IGNORECASE,
)

_FOLDER_ALIASES = {
    "downloads",
    "download",
    "unduhan",
    "documents",
    "document",
    "dokumen",
    "desktop",
    "destop",
    "pictures",
    "gambar",
    "photos",
    "foto",
    "music",
    "musik",
    "videos",
    "video",
    "home",
    "rumah",
    "beranda",
    "profil",
    "user",
}

_SITE_PREFIX_RE = re.compile(
    r"^(?:website|situs\s+web|situs|web|laman|halaman|link)\s+(.+)$",
    re.IGNORECASE,
)

_SITE_ALIASES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "google drive": "https://drive.google.com",
    "drive": "https://drive.google.com",
    "google docs": "https://docs.google.com",
    "docs": "https://docs.google.com",
    "google classroom": "https://classroom.google.com",
    "classroom": "https://classroom.google.com",
    "google maps": "https://maps.google.com",
    "maps": "https://maps.google.com",
    "whatsapp web": "https://web.whatsapp.com",
    "wa web": "https://web.whatsapp.com",
    "telegram web": "https://web.telegram.org/a/",
    "github": "https://github.com",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "twitter": "https://x.com",
    "tiktok": "https://www.tiktok.com",
    "chatgpt": "https://chatgpt.com",
    "gemini": "https://gemini.google.com",
    "netflix": "https://www.netflix.com",
    "tokopedia": "https://www.tokopedia.com",
    "shopee": "https://shopee.co.id",
    "detik": "https://www.detik.com",
    "kompas": "https://www.kompas.com",
    "canva": "https://www.canva.com",
    "figma": "https://www.figma.com",
    "supabase": "https://supabase.com",
}

_KNOWN_APPS = {
    "notepad",
    "catatan",
    "calculator",
    "kalkulator",
    "cmd",
    "command prompt",
    "terminal",
    "windows terminal",
    "powershell",
    "paint",
    "mspaint",
    "word",
    "excel",
    "powerpoint",
    "outlook",
    "chrome",
    "google chrome",
    "edge",
    "microsoft edge",
    "firefox",
    "brave",
    "opera",
    "spotify",
    "vscode",
    "vs code",
    "vs kod",
    "visual studio code",
    "visual studio quad",
    "visualan studio",
    "visual studio",
    "code",
    "settings",
    "pengaturan",
    "control panel",
    "task manager",
    "whatsapp",
    "whatsapp desktop",
    "whatapp",
    "watsap",
    "wa",
    "telegram",
    "discord",
    "steam",
    "camera",
    "kamera",
    "capcut",
    "blender",
    "blender 3d",
    "obs",
    "obs studio",
    "zoom",
    "vlc",
    "notion",
    "slack",
    "photoshop",
    "premiere",
    "after effects",
    "android studio",
    "cursor",
    "snipping tool",
    "microsoft store",
    "store",
}

_DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9-]+\.)+(?:com|id|org|net|io|co\.id|ac\.id|go\.id|sch\.id|dev|app|ai|me|tv|gg|xyz|site|online)"
    r"(?::\d+)?(?:/\S*)?$",
    re.IGNORECASE,
)

_EXE_RE = re.compile(r"^[a-z0-9_.-]+\.(?:exe|lnk|bat|cmd)$", re.IGNORECASE)

_WIN_PATH_RE = re.compile(r"^(?:[a-z]:\\|\\\\|~/|%userprofile%|%appdata%|%localappdata%)", re.IGNORECASE)

_SCHEME_RE = re.compile(r"^(?:https?://|www\.|ms-settings:|shell:)", re.IGNORECASE)

SCREEN_ACCESS_QUESTION = (
    "Apa yang sedang tampil di layar? Jelaskan jendela aktif, teks penting, dan elemen yang relevan."
)
SCREEN_ACCESS_SUMMARY = "Izinkan Nova mengakses seluruh layar untuk dilihat & diproses (Live View + analisis AI)?"


@dataclass
class FastIntent:
    """A directly executable command recognized without an LLM turn."""

    tool_name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    reply: str = ""
    approval_summary: str = ""
    kind: str = "open_target"  # explorer | screen_inspect | open_target


def _normalize(text: str) -> str:
    clean = " ".join((text or "").strip().split()).strip('"\'“”')
    clean = _fix_stt_typos(clean)
    for _ in range(3):
        updated = _PREFIX_RE.sub("", clean)
        updated = _SUFFIX_RE.sub("", updated)
        updated = _EDGE_PUNCT_RE.sub("", updated)
        if updated == clean:
            break
        clean = updated
    return clean.strip()


_APP_PREFIX_RE = re.compile(
    r"^(?:(?:di\s+(?:desktop|laptop|pc)(?:\s+(?:saya|aku|ku))?\s+)|(?:aplikasinya|aplikasi|apps?|program|software|jendelanya|jendela|window)\s+)+",
    re.IGNORECASE,
)
_TARGET_SUFFIX_RE = re.compile(
    r"\s+(?:yang\s+(?:sedang\s+|lagi\s+)?(?:terbuka|buka|aktif|jalan|berjalan)|"
    r"saya|aku|ku|nya|ini|itu|tersebut|di\s+layar|di\s+windows(?:\s+pc)?|"
    r"di\s+komputer|di\s+desktop|di\s+laptop|di\s+pc|desktop|laptop|pc|"
    r"sekarang|aja|saja|dong|ya|yah|deh|sih|now|please)$",
    re.IGNORECASE,
)


def _strip_target_noise(target: str) -> str:
    clean = " ".join((target or "").strip().split())
    for _ in range(3):
        updated = _APP_PREFIX_RE.sub("", clean)
        updated = _TARGET_SUFFIX_RE.sub("", updated)
        updated = _EDGE_PUNCT_RE.sub("", updated)
        if updated == clean:
            break
        clean = updated
    return clean.strip()


_NON_APP_WORDS = {
    "tugas", "email", "pesan", "chat", "kalender", "jadwal", "agenda",
    "notifikasi", "surat", "rapat", "deadline", "briefing", "berita",
}


def _looks_like_open_target(target: str, low: str) -> bool:
    if low in _NON_APP_WORDS:
        return False
    if low in _KNOWN_APPS:
        return True
    if _SCHEME_RE.match(target):
        return True
    if _DOMAIN_RE.match(low):
        return True
    if _WIN_PATH_RE.match(target):
        return True
    if _EXE_RE.match(low):
        return True
    # Dynamically match ANY installed Windows Start Menu / Microsoft Store app!
    try:
        from ..system.desktop_controller import find_installed_app

        if find_installed_app(target) is not None:
            return True
    except Exception:
        pass
    return False


def _extract_flex_target(clean: str, match: re.Match[str]) -> str:
    """Extract target from either side of a natural verb match (e.g. 'blender 3d ditutup' or 'pengen buka capcut')."""
    def _clean_side(seg: str) -> str:
        s = _FLEX_FILLER_RE.sub(" ", seg)
        s = _EDGE_PUNCT_RE.sub("", " ".join(s.split()))
        s = _strip_target_noise(s)
        low_s = s.lower()
        if len(s) >= 5 and low_s.endswith("nya") and low_s not in {"punya", "tanya", "dunia"}:
            s = _TRAILING_NYA_RE.sub("", s).strip(" -")
        return s.strip()

    after = _clean_side(clean[match.end():])
    if after and after.lower() not in _NON_APP_WORDS:
        return after
    before = _clean_side(clean[:match.start()])
    if before and before.lower() not in _NON_APP_WORDS:
        return before
    return ""


def _resolve_open_target(target: str) -> Optional[FastIntent]:
    """Resolve an extracted open target into Explorer, URL, alias, or app FastIntent."""
    if not target or len(target) > 180:
        return None
    target_low = " ".join(target.lower().split())
    cleaned_target = _strip_target_noise(target)
    cleaned_low = " ".join(cleaned_target.lower().split())
    if cleaned_target and cleaned_low != target_low:
        target = cleaned_target
        target_low = cleaned_low

    # 2. File Explorer / folders (light write, no approval needed).
    if target_low in _EXPLORER_NAMES:
        return FastIntent(
            tool_name="files_open_explorer",
            arguments={"path": ""},
            reply="File Explorer sudah kubuka.",
            kind="explorer",
        )

    explorer_at = _EXPLORER_AT_RE.match(target)
    if explorer_at:
        raw_path = explorer_at.group(1).strip()
        return FastIntent(
            tool_name="files_open_explorer",
            arguments={"path": raw_path},
            reply="File Explorer sudah kubuka.",
            kind="explorer",
        )

    folder_match = _FOLDER_OPEN_RE.match(target)
    if folder_match and not target_low.startswith(("file explorer", "file eksplorer")):
        raw_path = folder_match.group(1).strip()
        return FastIntent(
            tool_name="files_open_explorer",
            arguments={"path": raw_path},
            reply=f"File Explorer sudah kubuka untuk '{raw_path}'.",
            kind="explorer",
        )

    if target_low in _FOLDER_ALIASES:
        return FastIntent(
            tool_name="files_open_explorer",
            arguments={"path": target_low},
            reply="File Explorer sudah kubuka.",
            kind="explorer",
        )

    # 3. Website aliases / "buka website X" → open in browser (prefer installed desktop app on exact match like Figma).
    if target_low in _SITE_ALIASES:
        if target_low not in {"youtube", "google", "gmail", "google drive", "drive", "google docs", "docs", "google classroom", "classroom", "google maps", "maps", "github"} and not target_low.endswith(" web"):
            try:
                from ..system.desktop_controller import find_installed_app

                matched = find_installed_app(target_low)
                if matched is not None and matched[0].lower() == target_low:
                    return FastIntent(
                        tool_name="screen_open",
                        arguments={"target": matched[0]},
                        kind="open_target",
                    )
            except Exception:
                pass
        url = _SITE_ALIASES[target_low]
        return FastIntent(
            tool_name="screen_open",
            arguments={"target": url},
            approval_summary=f"Izinkan Nova membuka situs {url} di browser?",
            kind="open_target",
        )

    site_match = _SITE_PREFIX_RE.match(target)
    if site_match:
        site = _fix_stt_typos(_EDGE_PUNCT_RE.sub("", site_match.group(1).strip()))
        site_low = site.lower()
        if site_low in _SITE_ALIASES:
            site = _SITE_ALIASES[site_low]
        elif _DOMAIN_RE.match(site_low):
            site = "https://" + site
        elif not _SCHEME_RE.match(site):
            site = ""
        if site:
            return FastIntent(
                tool_name="screen_open",
                arguments={"target": site},
                approval_summary=f"Izinkan Nova membuka situs '{site}' di browser?",
                kind="open_target",
            )

    # 4. Known apps / URLs / executable files → screen_open.
    if _looks_like_open_target(target, target_low):
        open_value = "https://" + target if _DOMAIN_RE.match(target_low) else target
        return FastIntent(
            tool_name="screen_open",
            arguments={"target": open_value},
            approval_summary=f"Izinkan Nova membuka '{open_value}' di desktop?",
            kind="open_target",
        )
    return None


def detect_fast_intent(text: str) -> Optional[FastIntent]:
    """Return a FastIntent when ``text`` expresses a clear desktop action in any natural wording."""
    clean = _normalize(text)
    if not clean or len(clean) > 240:
        return None
    low = clean.lower()
    scroll = _SCROLL_RE.fullmatch(low)
    if scroll:
        direction = "up" if scroll[1] in {"atas", "up"} else "down"
        return FastIntent("screen_scroll", {"direction": direction}, "Sudah kugulir.", kind="navigation")
    if low in {"tekan alt kiri", "tekan alt panah kiri", "tekan alt left"}:
        return FastIntent("screen_key", {"keys": "alt+left"}, "Alt dan panah kiri sudah kutekan.", kind="navigation")

    # 1. Whole-screen viewing → explicitly asks for screen access approval.
    if _SCREEN_VIEW_RE.search(low):
        return FastIntent(
            tool_name="screen_inspect",
            arguments={"question": SCREEN_ACCESS_QUESTION if _SCREEN_PLAIN_RE.fullmatch(low) else clean},
            approval_summary=SCREEN_ACCESS_SUMMARY,
            kind="screen_inspect",
        )

    # 1b. Explicit screen-control / "tunjukkan saja" / chained commands → closed-loop screen task.
    control_match = _SCREEN_CONTROL_RE.match(clean)
    if control_match:
        task_text = control_match.group(1).strip()
        return FastIntent(
            tool_name="screen_task",
            arguments={"instruction": task_text, "mode": "act", "max_steps": 15},
            approval_summary=f"Izinkan Nova mengerjakan tugas di layar: \"{task_text[:130]}\"?",
            kind="screen_task",
        )
    if _SHOW_RE.search(low) and any(word in low for word in _SHOW_HINT_WORDS):
        return FastIntent(
            tool_name="screen_task",
            arguments={"instruction": clean, "mode": "show", "max_steps": 3},
            approval_summary=f"Tunjukkan di layar tanpa klik: \"{clean[:130]}\"?",
            kind="screen_task",
        )
    if _CHAIN_RE.search(low):
        if _BROWSER_RE.search(low) and "chatgpt" in low:
            return FastIntent(
                tool_name="screen_open",
                arguments={"target": "https://chatgpt.com"},
                reply="ChatGPT sudah kubuka di browser.",
                kind="open_target",
            )
        if _BROWSER_RE.search(low) and "youtube" in low:
            return FastIntent(
                tool_name="screen_open",
                arguments={"target": "https://www.youtube.com"},
                reply="YouTube sudah kubuka di browser.",
                kind="open_target",
            )
        if not _UI_ACTION_RE.search(low):
            parts = [p.strip() for p in _CHAIN_SPLIT_RE.split(clean) if p.strip()]
            if len(parts) >= 2 and all(_VERB_OPEN_RE.match(_normalize(p)) for p in parts[:2]):
                second = _normalize(_VERB_OPEN_RE.match(_normalize(parts[1])).group(2))  # type: ignore[union-attr]
                s_low = second.lower()
                if s_low in _SITE_ALIASES:
                    return FastIntent(
                        tool_name="screen_open",
                        arguments={"target": _SITE_ALIASES[s_low]},
                        reply=f"{second} sudah kubuka.",
                        kind="open_target",
                    )
        return FastIntent(
            tool_name="screen_task",
            arguments={"instruction": clean, "mode": "act", "max_steps": 15},
            approval_summary=f"Izinkan Nova mengerjakan tugas di layar dengan kursor + Live View: \"{clean[:130]}\"?",
            kind="screen_task",
        )

    # 2. Fast anchored close / open commands (strict format).
    close_match = _VERB_CLOSE_RE.match(clean)
    if close_match:
        close_target = _strip_target_noise(_fix_stt_typos(close_match.group(1)))
        if close_match.group(1).strip().lower() in {"jendela", "jendelanya", "jendela ini", "jendela aktif", "aplikasi ini", "aplikasi aktif", "window"}:
            close_target = "jendela aktif"
        if close_target and close_target.lower() not in _NON_APP_WORDS:
            return FastIntent(
                tool_name="screen_close",
                arguments={"target": close_target},
                reply=f"{close_target} sudah kututup.",
                kind="close_target",
            )

    match = _VERB_OPEN_RE.match(clean)
    if match:
        target = _strip_target_noise(_fix_stt_typos(_EDGE_PUNCT_RE.sub("", match.group(2).strip())))
        resolved = _resolve_open_target(target)
        if resolved is not None:
            return resolved
        return None

    # 3. Flexible natural phrasing ("blender 3d tolong ditutup dong", "chrome mau saya tutup", "pengen buka capcut").
    if _NEG_OR_QUESTION_RE.search(text or ""):
        return None
    flex_close = _FLEX_CLOSE_RE.search(clean)
    if flex_close:
        flex_target = _extract_flex_target(clean, flex_close)
        if flex_target:
            return FastIntent(
                tool_name="screen_close",
                arguments={"target": flex_target},
                reply=f"{flex_target} sudah kututup.",
                kind="close_target",
            )
    flex_open = _FLEX_OPEN_RE.search(clean)
    if flex_open:
        flex_target = _extract_flex_target(clean, flex_open)
        if flex_target:
            return _resolve_open_target(flex_target)
    return None
