"""Multimodal desktop voice engine: Push-to-Talk, standalone 'Jarvis', and voice barge-in."""

from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path
from typing import Any, Awaitable, Callable

import numpy as np
import sounddevice as sd

from jarvis_core.audio_io import TtsPlayer, adaptive_threshold, auto_pick_live_mic, pcm16_to_wav_bytes, resample_mono_int16
from jarvis_core.barge_in import has_stop_word
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.mic_stream import MicStream
from jarvis_core.voice_turn import run_voice_turn
from jarvis_core.wake_loop import run_onnx_wake_loop

logger = logging.getLogger("jarvis.voice")


class PcVoiceEngine:
    """Handles Push-to-Talk (Ctrl+Alt), standalone 'Jarvis', and instant TTS barge-in."""

    def __init__(
        self,
        assets_dir: Path,
        config_store: ConfigStore,
        memory_db: MemoryDb,
        gemini: GeminiService,
        on_route_command: Callable[[str, str], Awaitable[dict[str, Any]]],
        on_ui_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.assets_dir = assets_dir
        self.config_store = config_store
        self.memory_db = memory_db
        self.gemini = gemini
        self.on_route_command = on_route_command
        self.on_ui_event = on_ui_event
        self._loop: asyncio.AbstractEventLoop | None = None

        self.tts = TtsPlayer(get_output_device=lambda: self.config_store.config.output_device, on_level=lambda lvl: self._emit({"speak_level": lvl}))
        self.running = False
        self.status = "Hazır • 'Jarvis' de veya Ctrl+Alt basılı tut"
        self.phase = "idle"
        self._wake_stop = threading.Event()
        self._ptt_active = threading.Event()
        self._capturing = threading.Event()
        self._busy_lock = threading.Lock()
        self._ptt_chunks: list[np.ndarray] = []
        self._ptt_rate = 16000
        self._ptt_thread: threading.Thread | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def models_available(self) -> bool:
        return all((self.assets_dir / f).exists() for f in ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx"))

    def start(self, loop: asyncio.AbstractEventLoop) -> tuple[bool, str]:
        self._loop = loop
        if self.running:
            return True, self.status
        if not self.models_available():
            return False, "ONNX modelleri bulunamadı."
        mic_idx = auto_pick_live_mic(self.config_store.config.input_device)
        if mic_idx is None:
            return False, "Aktif mikrofon bulunamadı."
        self.config_store.update(input_device=mic_idx)
        self._wake_stop.clear()
        self.running = True
        self.status = "'Jarvis' dinleniyor"
        self._emit({"phase": "idle", "status": self.status})
        threading.Thread(target=self._wake_loop, daemon=True).start()
        return True, self.status

    def stop(self) -> None:
        self._wake_stop.set()
        self.running = False
        self.status = "Hazır • Ctrl+Alt basılı tut konuş"
        self._emit({"phase": "idle", "status": self.status})

    def start_ptt(self) -> None:
        self.tts.stop_speaking()
        if self._ptt_active.is_set():
            return
        self._ptt_chunks = []
        self._ptt_active.set()
        self._capturing.set()
        self.phase = "listening"
        self.status = "Dinleniyor..."
        self._emit({"phase": "listening", "status": self.status, "transcript": ""})
        self._ptt_thread = threading.Thread(target=self._record_ptt_loop, daemon=True)
        self._ptt_thread.start()

    def stop_ptt_and_process(self) -> None:
        if not self._ptt_active.is_set():
            return
        self._ptt_active.clear()
        self._capturing.clear()
        if self._ptt_thread:
            self._ptt_thread.join(timeout=1.0)
        chunks, rate = list(self._ptt_chunks), self._ptt_rate
        threading.Thread(target=self._process_audio_chunks, args=(chunks, rate), daemon=True).start()

    def listen_once_async(self) -> None:
        self.tts.stop_speaking()
        threading.Thread(target=self._vad_capture_and_process, daemon=True).start()

    def speak_async(self, text: str) -> None:
        def _run() -> None:
            self._emit({"phase": "speaking", "reply": text})
            self.tts.speak_blocking(text)
            if not self._capturing.is_set():
                self._emit({"phase": "idle", "status": self.status})
        threading.Thread(target=_run, daemon=True).start()

    def _record_ptt_loop(self) -> None:
        mic_idx = auto_pick_live_mic(self.config_store.config.input_device)
        if mic_idx is not None and self.config_store.config.input_device is None:
            self.config_store.update(input_device=mic_idx)
        try:
            sr = int(sd.query_devices(mic_idx, "input")["default_samplerate"])
        except Exception:
            sr = 16000
        self._ptt_rate = sr
        block = max(256, int(sr * 0.05))
        try:
            with MicStream(device=mic_idx, samplerate=sr, blocksize=block) as stream:
                while self._ptt_active.is_set():
                    data, _ = stream.read(block)
                    mono = data[:, 0].copy()
                    self._ptt_chunks.append(mono)
                    rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2))) / 5500.0
                    self._emit({"mic_level": min(1.0, rms)})
        except Exception as exc:
            logger.warning("PTT audio error: %s", exc)
            self._emit({"phase": "idle", "status": f"Mikrofon hatası: {exc}"})
        finally:
            self._capturing.clear()
            self._emit({"mic_level": 0.0})

    def _vad_capture_and_process(self) -> None:
        if not self._busy_lock.acquire(blocking=False):
            return
        self._capturing.set()
        try:
            self._emit({"phase": "listening", "status": "Dinleniyor..."})
            mic_idx = auto_pick_live_mic(self.config_store.config.input_device)
            sr = int(sd.query_devices(mic_idx, "input")["default_samplerate"])
            block = int(sr * 0.08)
            chunks, noise_levels, speech_thr = [], [], 220.0
            heard_speech, silence_frames, max_frames = False, 0, int(7.5 / 0.08)
            with MicStream(device=mic_idx, samplerate=sr, blocksize=block) as stream:
                for i in range(max_frames):
                    if self._ptt_active.is_set():
                        return
                    data, _ = stream.read(block)
                    mono = data[:, 0].copy()
                    chunks.append(mono)
                    rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)))
                    if i < 3:
                        noise_levels.append(rms)
                        speech_thr = adaptive_threshold(noise_levels)
                    self._emit({"mic_level": min(1.0, rms / 5500.0)})
                    if rms > speech_thr:
                        heard_speech, silence_frames = True, 0
                    elif heard_speech:
                        silence_frames += 1
                        if silence_frames >= 10:
                            break
            self._emit({"mic_level": 0.0})
            self._capturing.clear()
            self._process_chunks_sync(chunks, sr)
        except Exception as exc:
            logger.warning("VAD capture error: %s", exc)
            self._emit({"phase": "idle", "status": self.status})
        finally:
            self._capturing.clear()
            self._busy_lock.release()

    def _process_audio_chunks(self, chunks: list[np.ndarray], src_rate: int) -> None:
        with self._busy_lock:
            self._process_chunks_sync(chunks, src_rate)

    def _process_prefilled_text(self, text: str) -> None:
        with self._busy_lock:
            self._emit({"phase": "thinking", "transcript": text, "status": "Düşünüyor..."})
            out = run_voice_turn(None, text, self.config_store, self.memory_db, self.gemini, self.on_route_command, self._loop)
            self._speak_turn_result(out)

    def _process_chunks_sync(self, chunks: list[np.ndarray], src_rate: int) -> None:
        if not chunks:
            self._emit({"phase": "idle", "status": self.status})
            return
        raw_pcm = np.concatenate(chunks)
        if len(raw_pcm) < int(src_rate * 0.25):
            self._emit({"phase": "idle", "status": "Çok kısa kayıt."})
            return
        wav_bytes = pcm16_to_wav_bytes(resample_mono_int16(raw_pcm, src_rate, 16000), 16000)
        self._emit({"phase": "thinking", "status": "Düşünüyor..."})
        out = run_voice_turn(wav_bytes, "", self.config_store, self.memory_db, self.gemini, self.on_route_command, self._loop)
        self._speak_turn_result(out)

    def _speak_turn_result(self, out: dict[str, Any]) -> None:
        reply = str(out.get("reply") or "")
        self._emit({"phase": "speaking", "transcript": out.get("transcript", ""), "reply": reply, "pending": out.get("pending"), "point_px": out.get("point_px")})
        self.tts.speak_blocking(reply)
        self._emit({"phase": "idle", "status": self.status})

    def _on_barge_in(self, remainder: str) -> None:
        self.tts.stop_speaking()
        clean = remainder.strip()
        if clean and has_stop_word(clean) and len(clean.split()) <= 2:
            self._emit({"phase": "idle", "status": "Durdum. Dinliyorum."})
            return
        if clean:
            threading.Thread(target=self._process_prefilled_text, args=(clean,), daemon=True).start()
        else:
            threading.Thread(target=self._vad_capture_and_process, daemon=True).start()

    def _wake_loop(self) -> None:
        run_onnx_wake_loop(
            assets_dir=self.assets_dir,
            stop_event=self._wake_stop,
            is_paused=lambda: self._ptt_active.is_set() or self._capturing.is_set(),
            get_configured_mic=lambda: self.config_store.config.input_device,
            get_threshold=lambda: self.config_store.config.wake_word_threshold,
            on_detected=self._vad_capture_and_process,
            on_error=lambda msg: (setattr(self, "running", False), self._emit({"phase": "idle", "status": msg})),
            on_wake_utterance=lambda cmd: threading.Thread(target=self._process_prefilled_text, args=(cmd,), daemon=True).start(),
            is_tts_speaking=lambda: self.tts.is_speaking,
            get_tts_text=lambda: self.tts.current_text,
            on_barge_in=self._on_barge_in,
        )

    def _emit(self, payload: dict[str, Any]) -> None:
        if self.on_ui_event:
            self.on_ui_event(payload)
