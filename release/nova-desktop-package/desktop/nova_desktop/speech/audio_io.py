"""Real-time microphone capture, audio playback, and 7-bar spectrum/RMS extraction."""

from __future__ import annotations

import io
import threading
import time
import wave
from typing import Callable, Optional

import av
import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
BLOCK_SIZE = 320  # 20 ms at 16 kHz
BAR_COUNT = 7


def compute_spectrum_bars(samples: np.ndarray, noise_floor: float = 0.0038) -> tuple[float, list[float]]:
    """Compute overall RMS and 7 smoothed frequency-band amplitudes in [0.0, 1.0]."""
    if samples.size == 0:
        return 0.0, [0.0] * BAR_COUNT
    arr = samples.astype(np.float32).flatten()
    rms = float(np.sqrt(np.mean(arr * arr)))
    if rms < noise_floor:
        return rms, [0.0] * BAR_COUNT

    fft = np.abs(np.fft.rfft(arr * np.hanning(len(arr))))
    if fft.size < BAR_COUNT + 1:
        norm = min(1.0, (rms - noise_floor) / 0.06)
        return rms, [norm] * BAR_COUNT

    # Focus voice frequencies (~100 Hz - 4 kHz) with higher sensitivity for quiet laptop mics.
    useful = fft[1 : max(BAR_COUNT + 1, min(len(fft), 96))]
    chunks = np.array_split(useful, BAR_COUNT)
    bars: list[float] = []
    for chunk in chunks:
        if chunk.size:
            energy = float(0.65 * np.max(chunk) + 0.35 * np.mean(chunk))
        else:
            energy = 0.0
        scaled = min(1.0, max(0.0, energy / max(1.0, len(arr) * 0.009)))
        bars.append(scaled)
    return rms, bars


def smooth_bars(prev: list[float], target: list[float]) -> list[float]:
    """Fast attack (0.65), slow decay (0.28) so Nova Pill bars look fluid without jitter."""
    out: list[float] = []
    for p, t in zip(prev, target):
        alpha = 0.65 if t > p else 0.28
        out.append(p + (t - p) * alpha)
    return out


def decode_audio_bytes_to_pcm(audio_bytes: bytes, target_rate: Optional[int] = None) -> tuple[np.ndarray, int]:
    """Decode MP3/WAV/OGG bytes into float32 mono PCM + sample rate using PyAV."""
    bio = io.BytesIO(audio_bytes)
    try:
        with av.open(bio, mode="r") as container:
            stream = next(s for s in container.streams if s.type == "audio")
            sample_rate = int(target_rate or stream.rate or 24000)
            resampler = av.AudioResampler(format="flt", layout="mono", rate=sample_rate)
            frames: list[np.ndarray] = []
            for frame in container.decode(stream):
                for resampled in resampler.resample(frame):
                    arr = resampled.to_ndarray()
                    frames.append(arr.reshape(-1))
            if not frames:
                return np.zeros(0, dtype=np.float32), sample_rate
            return np.concatenate(frames).astype(np.float32), sample_rate
    except Exception:
        bio.seek(0)
        with wave.open(bio, "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
            pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if wf.getnchannels() > 1:
                pcm = pcm.reshape(-1, wf.getnchannels()).mean(axis=1)
            if target_rate and sr != target_rate and pcm.size > 1:
                new_len = max(1, int(round(pcm.size * float(target_rate) / float(sr))))
                old_x = np.linspace(0.0, 1.0, num=pcm.size, endpoint=False)
                new_x = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
                pcm = np.interp(new_x, old_x, pcm).astype(np.float32)
                sr = target_rate
            return pcm, sr


class MicRecorder:
    """16 kHz microphone stream with noise gate, VAD silence endpoint, and level callback."""

    def __init__(
        self,
        on_levels: Optional[Callable[[list[float]], None]] = None,
        on_speech_end: Optional[Callable[[bytes], None]] = None,
        silence_seconds: float = 0.48,
        noise_floor: float = 0.0045,
        max_utterance_seconds: float = 10.0,
    ) -> None:
        self.on_levels = on_levels
        self.on_speech_end = on_speech_end
        self.silence_seconds = silence_seconds
        self.noise_floor = noise_floor
        self.max_utterance_seconds = max_utterance_seconds
        self._stream: Optional[sd.InputStream] = None
        self._recording = False
        self._frames: list[np.ndarray] = []
        self._rms_history: list[float] = []
        self._ambient_floor = noise_floor
        self._bars = [0.0] * BAR_COUNT
        self._speech_detected = False
        self._speech_blocks = 0
        self._silence_blocks = 0
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self) -> None:
        """Open microphone input stream and start capturing utterance."""
        with self._lock:
            if self._recording:
                return
            self._frames = []
            self._rms_history = []
            self._ambient_floor = self.noise_floor
            self._bars = [0.0] * BAR_COUNT
            self._speech_detected = False
            self._speech_blocks = 0
            self._silence_blocks = 0
            self._recording = True
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=BLOCK_SIZE,
                callback=self._callback,
            )
            self._stream.start()

    def _callback(self, indata: np.ndarray, _frames: int, _time_info: Any, _status: Any) -> None:
        if not self._recording:
            return
        block = indata[:, 0].copy()
        rms, raw_bars = compute_spectrum_bars(block, noise_floor=self.noise_floor)
        self._bars = smooth_bars(self._bars, raw_bars)
        if self.on_levels:
            try:
                self.on_levels(list(self._bars))
            except Exception:
                pass

        with self._lock:
            if not self._recording:
                return
            self._frames.append(block)
            # Track adaptive ambient room noise floor so fan hum never prevents endpointing.
            self._rms_history.append(rms)
            if len(self._rms_history) > 120:
                del self._rms_history[:-120]
            if len(self._rms_history) >= 12 and not self._speech_detected:
                p25 = float(np.percentile(self._rms_history, 25))
                self._ambient_floor = max(self.noise_floor, min(0.025, p25))
            speech_thresh = max(0.0055, min(0.045, self._ambient_floor * 2.15))

            max_blocks = int(self.max_utterance_seconds / (BLOCK_SIZE / SAMPLE_RATE))
            should_finish = False
            if rms >= speech_thresh:
                self._speech_blocks += 1
                self._silence_blocks = 0
                if self._speech_blocks >= 5:  # ~100 ms speech
                    self._speech_detected = True
            elif self._speech_detected:
                self._silence_blocks += 1
                needed = int(self.silence_seconds / (BLOCK_SIZE / SAMPLE_RATE))
                if self._silence_blocks >= max(14, needed):
                    should_finish = True

            if self._speech_detected and len(self._frames) >= max_blocks:
                should_finish = True
            elif not self._speech_detected and len(self._frames) > 25:
                # Keep 500 ms before onset. Waiting for the user must not consume
                # their utterance budget or make Whisper transcribe idle audio.
                self._frames = self._frames[-25:]
                if rms < speech_thresh:
                    self._speech_blocks = 0

            if should_finish:
                # Trigger endpoint callback outside audio callback thread.
                self._recording = False
                stream = self._stream
                self._stream = None
                wav_bytes = self._export_wav_locked()
                self._frames = []
                if stream is not None:
                    threading.Thread(target=self._close_stream, args=(stream,), daemon=True).start()
                if self.on_speech_end:
                    threading.Thread(
                        target=self.on_speech_end, args=(wav_bytes,), daemon=True
                    ).start()

    @staticmethod
    def _close_stream(stream: Any) -> None:
        try:
            stream.stop()
            stream.close()
        except Exception:
            pass

    def _export_wav_locked(self) -> bytes:
        if not self._frames:
            return b""
        pcm = np.concatenate(self._frames).astype(np.float32)
        # Remove DC offset and auto-boost quiet laptop microphones toward 0.80 peak.
        pcm = pcm - float(np.mean(pcm))
        peak = float(np.max(np.abs(pcm))) if pcm.size else 0.0
        rms_all = float(np.sqrt(np.mean(pcm * pcm))) if pcm.size else 0.0
        if peak > 0.004 and rms_all > 0.002:
            gain = min(22.0, 0.80 / peak)
            pcm = pcm * gain
        pcm16 = np.clip(pcm * 32767.0, -32768, 32767).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm16.tobytes())
        return buf.getvalue()

    def stop(self) -> bytes:
        """Stop capturing and return WAV bytes (empty if aborted before speech)."""
        with self._lock:
            self._recording = False
            stream = self._stream
            self._stream = None
            wav_bytes = self._export_wav_locked() if self._speech_blocks >= 5 else b""
            self._frames = []
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        return wav_bytes

    def cancel(self) -> None:
        """Discard recorded audio immediately without triggering transcription."""
        with self._lock:
            self._recording = False
            self._frames = []
            self._speech_blocks = 0
            stream = self._stream
            self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass


class AudioPlayer:
    """Interruptible audio playback with live waveform RMS/FFT callbacks."""

    def __init__(self, on_levels: Optional[Callable[[list[float]], None]] = None) -> None:
        self.on_levels = on_levels
        self._stop_event = threading.Event()
        self._play_lock = threading.Lock()
        self._playing = False

    @property
    def is_playing(self) -> bool:
        return self._playing

    def stop(self) -> None:
        """Immediately halt active audio playback (< 100 ms)."""
        self._stop_event.set()

    def play_bytes(self, audio_bytes: bytes) -> bool:
        """Decode and play audio synchronously with cancellation support."""
        if not audio_bytes:
            return False
        pcm, sr = decode_audio_bytes_to_pcm(audio_bytes)
        if pcm.size == 0:
            return False

        with self._play_lock:
            self._stop_event.clear()
            self._playing = True
            bars = [0.0] * BAR_COUNT
            chunk_size = max(256, int(sr * 0.03))
            try:
                with sd.OutputStream(samplerate=sr, channels=1, dtype="float32") as stream:
                    idx = 0
                    while idx < pcm.size and not self._stop_event.is_set():
                        chunk = pcm[idx : idx + chunk_size]
                        idx += chunk_size
                        stream.write(chunk.reshape(-1, 1))
                        _, raw = compute_spectrum_bars(chunk, noise_floor=0.005)
                        bars = smooth_bars(bars, raw)
                        if self.on_levels:
                            try:
                                self.on_levels(list(bars))
                            except Exception:
                                pass
                return not self._stop_event.is_set()
            except Exception:
                return False
            finally:
                self._playing = False
                if self.on_levels:
                    try:
                        self.on_levels([0.0] * BAR_COUNT)
                    except Exception:
                        pass
                time.sleep(0.01)
