"""Qt-safe voice & agent coordinator bridging MicRecorder, faster-whisper, AgentLoop, TTS, and Nova Pill."""

from __future__ import annotations

import asyncio
import logging
import threading
from time import perf_counter
from typing import Any, Optional

from PySide6.QtCore import QObject, Signal

from .api.app import NovaBackendServices
from .speech.audio_io import AudioPlayer, MicRecorder
from .system.permissions import open_windows_privacy_page
from .system.duplex import DuplexSession
from .system.screen_agent import ScreenTaskAgent
from .tools.screen_tool import ScreenControllerState

logger = logging.getLogger(__name__)


class VoiceAgentCoordinator(QObject):
    """Orchestrates voice capture, STT, agent reasoning, TTS playback, and approval events."""

    state_changed = Signal(str, str)  # state_name, transcript_or_message
    levels_updated = Signal(list)     # 7 floats [0..1]
    answer_ready = Signal(str)        # assistant reply text
    approval_needed = Signal(dict)    # approval record
    data_updated = Signal()           # refresh UI views
    continuous_changed = Signal(bool) # True while hands-free Nova Pill mic stays ON

    def __init__(
        self,
        services: NovaBackendServices,
        screen_state: ScreenControllerState,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.svc = services
        self.screen_state = screen_state
        self._state = "idle"
        self._continuous_listening = False
        self._turn_seq = 0
        self._lock = threading.Lock()
        self._cancel_token = threading.Event()

        self.recorder = MicRecorder(
            on_levels=self._emit_levels,
            on_speech_end=self._on_speech_end,
        )
        self.player = AudioPlayer(on_levels=self._emit_levels)

    def _emit_levels(self, bars: list[float]) -> None:
        self.levels_updated.emit(bars)

    def warm_ack_clips(self) -> None:
        """Pre-generate local 'Oke'/'Siap' MP3 clips in background."""
        def _bg() -> None:
            try:
                asyncio.run(self.svc.tts.ensure_ack_clips())
            except Exception:
                pass

        threading.Thread(target=_bg, name="nova-ack-warm", daemon=True).start()

    def _set_continuous(self, enabled: bool) -> None:
        if self._continuous_listening != enabled:
            self._continuous_listening = enabled
            self.continuous_changed.emit(enabled)

    def _resume_continuous_mic(self) -> None:
        """Re-arm hands-free microphone after a reply/error until user disables it."""
        if (
            not self._continuous_listening
            or self._cancel_token.is_set()
            or self.screen_state.live_lock.locked()
        ):
            return
        try:
            self.recorder.cancel()
            import time
            time.sleep(0.35)  # brief tail-echo guard after TTS playback
            if (
                not self._continuous_listening
                or self._cancel_token.is_set()
                or self.screen_state.live_lock.locked()
            ):
                return
            self.recorder.start()
            if self._state != "waiting_approval":
                self._set_state("listening", "Mendengarkan terus… (ketuk mik untuk mematikan)")
        except Exception as exc:
            logger.warning("Gagal melanjutkan mikrofon: %s", exc)
            self._set_continuous(False)
            self._set_state("error", f"Mikrofon terputus ({exc}).")

    def toggle_listening(self) -> None:
        """Toggle continuous hands-free mic mode ON/OFF (stays active until user disables)."""
        with self._lock:
            if self.screen_state.live_lock.locked():
                self.emergency_stop()
                return
            if self._continuous_listening or self._state == "listening":
                self._set_continuous(False)
                self._cancel_token.set()
                wav = self.recorder.stop()
                self.player.stop()
                if wav and self._state == "listening":
                    self._cancel_token.clear()
                    threading.Thread(
                        target=self._process_audio_pipeline, args=(wav,), daemon=True
                    ).start()
                    return
                self._set_state("idle", "Mikrofon dinonaktifkan.")
                return

            if self._state in ("thinking", "speaking"):
                # Interruption support: stop speaking immediately and pivot straight into listening!
                self._turn_seq += 1
                self.player.stop()
                self._cancel_token.clear()
                self.screen_state.reset()

            if not bool(self.svc.repo.local.get_pref("perm_microphone", True)):
                self._set_state("error", "Izin mikrofon dicabut di Pengaturan → Keamanan.")
                return
            self._cancel_token.clear()
            self.screen_state.reset()
            try:
                self.recorder.start()
                threading.Thread(target=self.svc.stt.warm, name="nova-stt-warm", daemon=True).start()
                self._set_continuous(True)
                self._set_state("listening", "Mendengarkan terus… (ketuk mik untuk mematikan)")
            except Exception as exc:
                self._set_continuous(False)
                logger.warning("Gagal membuka mikrofon: %s", exc)
                opened = open_windows_privacy_page("microphone")
                suffix = " Membuka pengaturan privasi mikrofon Windows." if opened else ""
                self._set_state("error", f"Mikrofon tidak tersedia ({exc}).{suffix}")

    def toggle_live(self) -> None:
        if self.screen_state.live_lock.locked():
            self.emergency_stop()
            return
        if self._state not in ("idle", "error"):
            return
        self._cancel_token.clear()
        self.screen_state.reset()
        self._set_state("thinking", "Menyambungkan audio Live…")

        def run_live() -> None:
            agent = ScreenTaskAgent(controller=self.svc.desktop, llm=self.svc.llm)
            result = asyncio.run(DuplexSession(agent, conversation=True).run(""))
            if not self._cancel_token.is_set():
                if not result["ok"] and "kuota" in result["message"].lower():
                    self._set_state("idle", "Kuota Live tercapai. Beralih ke mikrofon dan percakapan bergiliran.")
                    self.toggle_listening()
                    return
                self._set_state("idle" if result["ok"] else "error", result["message"])

        threading.Thread(target=run_live, name="nova-duplex", daemon=True).start()

    def emergency_stop(self) -> None:
        """Immediately halt continuous mic, recording, playback, and screen control (<1s)."""
        self._set_continuous(False)
        self._cancel_token.set()
        self.screen_state.trigger_stop()
        self.recorder.cancel()
        self.player.stop()
        self._set_state("idle", "Dihentikan.")

    def submit_text_command(self, text: str) -> None:
        """Process a typed text command asynchronously — interrupts any active turn immediately."""
        clean = text.strip()
        if not clean:
            return
        self._turn_seq += 1
        turn_id = self._turn_seq
        self.player.stop()
        self._cancel_token.clear()
        self.screen_state.reset()
        threading.Thread(
            target=self._run_text_pipeline, args=(clean, turn_id), daemon=True
        ).start()

    def decide_approval(self, approval_id: str, decision: str) -> None:
        """Approve or reject a pending tool action and execute if approved."""
        def _bg() -> None:
            try:
                updated = self.svc.repo.decide_approval(approval_id, decision)
                if not updated or updated.get("_conflict"):
                    self.data_updated.emit()
                    return
                if updated["status"] == "approved":
                    self._set_state("thinking", "Menjalankan aksi yang disetujui...")
                    res = asyncio.run(self.svc.agent_loop.execute_approved_action(approval_id))
                    tool_name = str((updated.get("payload") or {}).get("tool_name") or "")
                    msg = self._format_tool_result(tool_name, res)
                    self.svc.repo.add_chat_message("assistant", msg)
                    self.answer_ready.emit(msg)
                    self._maybe_speak(msg)
                else:
                    msg = "Oke, aksi dibatalkan."
                    self.svc.repo.add_chat_message("assistant", msg)
                    self.answer_ready.emit(msg)
                self._set_state("idle", "")
                self.data_updated.emit()
            except Exception as exc:
                logger.exception("Gagal memproses persetujuan: %s", exc)
                self._set_state("error", str(exc))
                self.data_updated.emit()

        threading.Thread(target=_bg, daemon=True).start()

    @staticmethod
    def _format_tool_result(tool_name: str, res: Any) -> str:
        """Turn an approved tool result into a short spoken/displayed reply."""
        if not isinstance(res, dict):
            return f"Selesai: {res}"
        if res.get("ok") is False:
            return str(res.get("message") or "Aksi gagal dijalankan.")
        if tool_name == "screen_inspect":
            desc = str(res.get("description") or "").strip()
            return f"Menurut Nova Live View: {desc}" if desc else "Layar sudah diperiksa."
        if res.get("opened"):
            return f"Selesai: dibuka {res['opened']}."
        if res.get("target"):
            return f"Selesai: {res['target']} sudah dibuka di desktop."
        if res.get("clicked"):
            return f"Selesai: klik di {res['clicked']}."
        if res.get("typed_chars") is not None:
            return f"Selesai: {res['typed_chars']} karakter diketik."
        if res.get("keys"):
            return f"Selesai: tombol {res.get('combo') or res['keys']} ditekan."
        if res.get("message"):
            return f"Selesai: {res['message']}"
        return f"Selesai: {res}"

    def _on_speech_end(self, wav_bytes: bytes) -> None:
        if self._cancel_token.is_set():
            return
        if not wav_bytes:
            if self._continuous_listening:
                self._resume_continuous_mic()
            else:
                self._set_state("error", "Suara tidak terdengar jelas.")
            return
        self._process_audio_pipeline(wav_bytes)

    def _process_audio_pipeline(self, wav_bytes: bytes) -> None:
        self._turn_seq += 1
        turn_id = self._turn_seq
        self.player.stop()
        self._set_state("thinking", "Mengenali ucapan...")
        # Instant cached ack (<0.3s) unless silent mode
        active_mode = self.svc.repo.get_active_mode()
        allow_voice = bool((active_mode or {}).get("read_responses", True)) and not bool((active_mode or {}).get("dnd", False))
        if allow_voice:
            ack_bytes = self.svc.tts.pick_cached_ack_bytes()
            if ack_bytes:
                threading.Thread(target=self.player.play_bytes, args=(ack_bytes,), daemon=True).start()

        try:
            lang_pref = str(self.svc.repo.local.get_pref("voice_language", "Otomatis")).lower()
            stt_lang = "en" if ("inggris" in lang_pref or "english" in lang_pref) and "otomatis" not in lang_pref else "id"
            started = perf_counter()
            stt_res = self.svc.stt.transcribe_bytes(wav_bytes, language=stt_lang)
            logger.info("STT selesai dalam %.0f ms", (perf_counter() - started) * 1000)
        except Exception as exc:
            logger.exception("STT gagal: %s", exc)
            self._set_state("error", f"STT gagal: {exc}")
            if self._continuous_listening:
                self._resume_continuous_mic()
            return

        if self._cancel_token.is_set() or turn_id != self._turn_seq:
            return

        text = stt_res.get("text", "").strip()
        if not text:
            if self._continuous_listening:
                self._resume_continuous_mic()
                return
            self._set_state("error", "Suara belum terdengar jelas.")
            if allow_voice:
                self._maybe_speak("Maaf, suaranya belum terdengar jelas.")
            return

        self._run_text_pipeline(text, turn_id)

    def _run_text_pipeline(self, text: str, turn_id: Optional[int] = None) -> None:
        if turn_id is not None and turn_id != self._turn_seq:
            return
        if text.strip().lower().strip(".,!?") in {"stop", "nova stop", "stop nova", "berhenti", "nova berhenti"}:
            self.emergency_stop()
            return
        if turn_id is None:
            self._turn_seq += 1
            turn_id = self._turn_seq
        self._set_state("thinking", text)
        try:
            started = perf_counter()
            turn = asyncio.run(self.svc.agent_loop.run(text))
            logger.info("Pemrosesan perintah (%s) selesai dalam %.0f ms", turn.provider, (perf_counter() - started) * 1000)
        except Exception as exc:
            if turn_id != self._turn_seq:
                return
            logger.exception("Agent loop error: %s", exc)
            self._set_state("error", f"Gagal memproses: {exc}")
            self.data_updated.emit()
            if self._continuous_listening:
                self._resume_continuous_mic()
            return

        # Stale interrupted turn: discard silently so the new command owns Nova cleanly!
        if self._cancel_token.is_set() or turn_id != self._turn_seq:
            self.data_updated.emit()
            return

        self.data_updated.emit()
        for ap in turn.pending_approvals:
            self.approval_needed.emit(ap)

        if turn.pending_approvals:
            self._set_state("waiting_approval", turn.reply)
            if self._continuous_listening:
                self._resume_continuous_mic()
            return

        self.answer_ready.emit(turn.reply)
        self._maybe_speak(turn.reply)
        if turn_id != self._turn_seq:
            return
        if self._continuous_listening:
            self._resume_continuous_mic()
        elif self._state != "error":
            self._set_state("idle", turn.reply)

    def _maybe_speak(self, text: str) -> None:
        active_mode = self.svc.repo.get_active_mode()
        if active_mode and (not active_mode.get("read_responses", True) or active_mode.get("dnd", False)):
            return
        if self._cancel_token.is_set():
            return
        try:
            audio_bytes, _provider = asyncio.run(self.svc.tts.synthesize(text))
            if audio_bytes and not self._cancel_token.is_set():
                self._set_state("speaking", text)
                self.player.play_bytes(audio_bytes)
        except Exception as exc:
            logger.warning("TTS fallback habis: %s", exc)

    def _set_state(self, state: str, msg: str) -> None:
        self._state = state
        self.state_changed.emit(state, msg)
