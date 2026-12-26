"""Local CPU Speech-to-Text engine using faster-whisper."""

from __future__ import annotations

import logging
import os
import threading
from typing import Optional

from faster_whisper import WhisperModel
from faster_whisper.utils import download_model
from huggingface_hub.errors import LocalEntryNotFoundError
from pathlib import Path

from ..agent.intents import fix_stt_typos
from ..config import NovaSettings, get_settings
from .audio_io import SAMPLE_RATE, decode_audio_bytes_to_pcm

logger = logging.getLogger(__name__)


class STTEngine:
    """Thread-safe lazy loader around faster-whisper for Indonesian/English voice input."""

    def __init__(self, settings: Optional[NovaSettings] = None) -> None:
        self.settings = settings or get_settings()
        self._model: Optional[WhisperModel] = None
        self._lock = threading.Lock()

    def _get_model(self) -> WhisperModel:
        with self._lock:
            if self._model is None:
                logger.info(
                    "Memuat model faster-whisper (%s, %s)...",
                    self.settings.nova_whisper_model,
                    self.settings.nova_whisper_compute_type,
                )
                cpu_threads = max(4, min(8, os.cpu_count() or 4))
                model_source = self.settings.nova_whisper_model
                if not Path(model_source).is_dir():
                    try:
                        cached = Path(download_model(model_source, local_files_only=True))
                    except LocalEntryNotFoundError:
                        pass
                    else:
                        if all((cached / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json")):
                            model_source = str(cached)
                self._model = WhisperModel(
                    model_source,
                    device="cpu",
                    compute_type=self.settings.nova_whisper_compute_type,
                    cpu_threads=cpu_threads,
                )
            return self._model

    def warm(self) -> None:
        if self._model is None:
            try:
                self._get_model()
            except Exception as exc:
                logger.warning("Pemanasan STT tertunda (%s)", type(exc).__name__)

    def transcribe_bytes(self, audio_bytes: bytes, language: Optional[str] = "id") -> dict[str, str]:
        """Decode audio into 16 kHz mono PCM and transcribe fast with faster-whisper."""
        if not audio_bytes:
            return {"text": "", "language": language or "id"}
        pcm16k, _sr = decode_audio_bytes_to_pcm(audio_bytes, target_rate=SAMPLE_RATE)
        if pcm16k.size == 0:
            return {"text": "", "language": language or "id"}
        effective_lang = language or "id"
        model = self._get_model()
        segments, info = model.transcribe(
            pcm16k,
            language=effective_lang,
            initial_prompt=(
                "Nova, buka, tutup, setuju, setujui, terima, batal, Google Chrome, ChatGPT, "
                "Blender, CapCut, WhatsApp, Visual Studio Code, Discord, Spotify, Notepad, "
                "File Explorer, Figma, OBS, jendela baru, layar, klik."
            ),
            without_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 350, "threshold": 0.40},
            condition_on_previous_text=False,
            beam_size=1,
        )
        text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
        text = fix_stt_typos(text)
        detected = getattr(info, "language", None) or effective_lang
        return {"text": text, "language": str(detected)}
