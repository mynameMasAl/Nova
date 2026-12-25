"""Voice selection and language detection for Indonesian and English TTS."""

from __future__ import annotations

import re

VOICE_CATALOG: dict[str, dict[str, str]] = {
    "id-ID-ArdiNeural": {"lang": "id", "label": "Ardi (Indonesia · Pria)", "piper_lang": "id"},
    "id-ID-GadisNeural": {"lang": "id", "label": "Gadis (Indonesia · Wanita)", "piper_lang": "id"},
    "en-US-AndrewNeural": {"lang": "en", "label": "Andrew (English · Male)", "piper_lang": "en"},
    "en-US-AriaNeural": {"lang": "en", "label": "Aria (English · Female)", "piper_lang": "en"},
    "en-GB-RyanNeural": {"lang": "en", "label": "Ryan (UK English · Male)", "piper_lang": "en"},
}

_ID_HINTS = re.compile(
    r"\b(yang|dan|di|ke|dari|ini|itu|untuk|dengan|tidak|ada|kamu|saya|aku|hari|tugas|"
    r"email|pesan|tolong|bisa|mau|kalau|sudah|belum|sebentar|oke|siap|besok|pagi|malam|"
    r"jadwal|rapat|berkas|folder|mode|belajar|kerja|setujui|tolak)\b",
    re.IGNORECASE,
)
_EN_HINTS = re.compile(
    r"\b(the|and|for|with|this|that|please|what|when|where|how|your|have|has|from|"
    r"schedule|meeting|deadline|summary|folder|research|today|tomorrow|check|open)\b",
    re.IGNORECASE,
)


def detect_language(text: str) -> str:
    """Return 'id' or 'en' based on dominant token cues (defaults to 'id')."""
    if not text.strip():
        return "id"
    id_hits = len(_ID_HINTS.findall(text))
    en_hits = len(_EN_HINTS.findall(text))
    if en_hits > id_hits and en_hits >= 2:
        return "en"
    return "id"


def pick_edge_voice(text: str, voice_id: str = "id-ID-ArdiNeural", voice_en: str = "en-US-AndrewNeural") -> str:
    """Select Indonesian or English Edge TTS voice matching response language."""
    lang = detect_language(text)
    return voice_en if lang == "en" else voice_id
