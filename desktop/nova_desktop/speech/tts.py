"""3-layer free Text-to-Speech engine (edge-tts -> Gemini TTS / server ai-proxy -> Piper offline)."""

from __future__ import annotations

import asyncio
import base64
import logging
import random
import wave
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import edge_tts
import httpx

from ..config import CACHE_DIR, NovaSettings, get_settings
from .voices import detect_language, pick_edge_voice

if TYPE_CHECKING:
    from ..db.repositories import NovaRepository

try:
    from google import genai
    from google.genai import types as genai_types
except Exception:  # pragma: no cover
    genai = None  # type: ignore[assignment]
    genai_types = None  # type: ignore[assignment]

try:
    from piper_tts import PiperVoice
except Exception:  # pragma: no cover
    PiperVoice = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

ACK_PHRASES = {
    "oke": "Oke.",
    "siap": "Siap.",
    "sebentar": "Sebentar ya.",
}


class TTSEngine:
    """Synthesize speech with automatic free fallback chain (cloud + local Piper offline)."""

    def __init__(
        self,
        settings: Optional[NovaSettings] = None,
        repo: Optional[NovaRepository] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.repo = repo
        self._piper_voices: dict[Path, object] = {}

    async def synthesize(self, text: str, voice_override: Optional[str] = None) -> tuple[bytes, str]:
        """Return (audio_bytes, provider_name). Raises RuntimeError if all 3 layers fail."""
        clean = text.strip()
        if not clean:
            return b"", "none"

        lang = detect_language(clean)
        voice = voice_override or pick_edge_voice(
            clean,
            voice_id=self.settings.nova_tts_voice_id,
            voice_en=self.settings.nova_tts_voice_en,
        )

        # 1. Edge TTS (3.5-second timeout for snappy fallback)
        try:
            audio = await asyncio.wait_for(self._edge_tts(clean, voice), timeout=3.5)
            if audio:
                return audio, "edge-tts"
        except Exception as exc:
            logger.warning("edge-tts gagal/timeout: %s", repr(exc))

        # 2. Gemini TTS fallback (via Supabase ai-proxy server first, or local key if explicitly set)
        if self.settings.use_server_ai_proxy and self.repo is not None and self.repo.session_mgr.is_signed_in:
            try:
                audio = await self._server_proxy_tts(clean)
                if audio:
                    return audio, "gemini-tts-server"
            except Exception as exc:
                logger.warning("Gemini TTS via ai-proxy gagal: %s", exc)

        gemini_key = self.settings.get_secret("gemini_api_key")
        if gemini_key and genai is not None:
            try:
                audio = await asyncio.to_thread(self._gemini_tts, clean, gemini_key)
                if audio:
                    return audio, "gemini-tts"
            except Exception as exc:
                logger.warning("Gemini TTS lokal gagal: %s", exc)

        # 3. Piper offline fallback (Indonesian id_ID / English en_US local ONNX models)
        model_path = self.settings.resolve_piper_model(lang)
        if model_path is not None and PiperVoice is not None:
            try:
                audio = await asyncio.to_thread(self._piper_tts, clean, model_path)
                if audio:
                    return audio, "piper"
            except Exception as exc:
                logger.warning("Piper TTS gagal: %s", exc)

        raise RuntimeError("Suara tidak tersedia dari edge-tts, Gemini TTS, maupun Piper.")

    async def _edge_tts(self, text: str, voice: str) -> bytes:
        communicate = edge_tts.Communicate(text=text, voice=voice)
        chunks: list[bytes] = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
        return b"".join(chunks)

    async def _server_proxy_tts(self, text: str) -> bytes:
        assert self.repo is not None
        self.repo.sync_user_token()
        token = self.repo.session_mgr.session.get("access_token", "")
        if not token:
            return b""
        url = f"{self.settings.supabase_url.rstrip('/')}/functions/v1/{self.settings.ai_proxy_function}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "apikey": self.settings.supabase_publishable_key,
                    "Content-Type": "application/json",
                },
                json={"action": "tts", "text": text, "voice_name": "Orus"},
            )
            resp.raise_for_status()
            raw_b64 = str(resp.json().get("audio_base64") or "")
            if not raw_b64:
                return b""
            raw_bytes = base64.b64decode(raw_b64)
            if raw_bytes[:4] == b"RIFF":
                return raw_bytes
            return self._wrap_pcm_wav(raw_bytes)

    @staticmethod
    def _wrap_pcm_wav(pcm: bytes, framerate: int = 24000) -> bytes:
        buf = BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(framerate)
            wf.writeframes(pcm)
        return buf.getvalue()

    def _gemini_tts(self, text: str, api_key: str) -> bytes:
        assert genai is not None and genai_types is not None
        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model="gemini-2.5-flash-preview-tts",
            contents=text,
            config=genai_types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=genai_types.SpeechConfig(
                    voice_config=genai_types.VoiceConfig(
                        prebuilt_voice_config=genai_types.PrebuiltVoiceConfig(voice_name="Orus")
                    )
                ),
            ),
        )
        for cand in getattr(resp, "candidates", []) or []:
            for part in getattr(cand.content, "parts", []) or []:
                inline = getattr(part, "inline_data", None)
                if inline and inline.data:
                    return self._wrap_pcm_wav(inline.data)
        return b""

    def _piper_tts(self, text: str, model_path: Path) -> bytes:
        assert PiperVoice is not None
        voice = self._piper_voices.get(model_path)
        if voice is None:
            voice = PiperVoice.load(str(model_path))
            self._piper_voices[model_path] = voice
        buf = BytesIO()
        with wave.open(buf, "wb") as wf:
            voice.synthesize_wav(text, wf)  # type: ignore[attr-defined]
        return buf.getvalue()

    async def ensure_ack_clips(self) -> list[Path]:
        """Pre-generate local acknowledgement clips (Edge MP3 or offline Piper WAV) for <0.3s response."""
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        piper_model = self.settings.resolve_piper_model("id")
        for slug, phrase in ACK_PHRASES.items():
            mp3_target = CACHE_DIR / f"ack_{slug}.mp3"
            wav_target = CACHE_DIR / f"ack_{slug}.wav"
            if mp3_target.exists():
                paths.append(mp3_target)
                continue
            try:
                data = await asyncio.wait_for(
                    self._edge_tts(phrase, self.settings.nova_tts_voice_id),
                    timeout=6.0,
                )
                if data:
                    mp3_target.write_bytes(data)
                    paths.append(mp3_target)
                    continue
            except Exception:
                pass
            if not wav_target.exists() and piper_model is not None and PiperVoice is not None:
                try:
                    wav_bytes = await asyncio.to_thread(self._piper_tts, phrase, piper_model)
                    if wav_bytes:
                        wav_target.write_bytes(wav_bytes)
                except Exception:
                    pass
            if wav_target.exists():
                paths.append(wav_target)
        return paths

    def pick_cached_ack_bytes(self) -> Optional[bytes]:
        """Return random cached acknowledgement audio bytes (.mp3 or offline .wav) if available."""
        clips = list(CACHE_DIR.glob("ack_*.mp3")) or list(CACHE_DIR.glob("ack_*.wav"))
        if not clips:
            return None
        chosen = random.choice(clips)
        try:
            return chosen.read_bytes()
        except OSError:
            return None
