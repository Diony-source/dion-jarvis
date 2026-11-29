"""Multimodal desktop voice engine: Push-to-Talk, selectable wake word, 3.4s pause patience, and live barge-in."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

import numpy as np
import sounddevice as sd

from jarvis_core.audio_io import TtsPlayer, auto_pick_live_mic, pcm16_to_wav_bytes, resample_mono_int16
from jarvis_core.barge_in import has_stop_word
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.live_tracker import live_tracker
from jarvis_core.memory_db import MemoryDb
from jarvis_core.mic_stream import MicStream
from jarvis_core.voice_turn import capture_vad_speech, run_voice_turn
from jarvis_core.wake_loop import run_onnx_wake_loop

logger = logging.getLogger("jarvis.voice")


class PcVoiceEngine:
    """Handles Push-to-Talk (Ctrl+Alt), 'Jarvis'/'Hey Jarvis' wake modes, and instant TTS barge-in."""

    def __init__(self, assets_dir: Path, config_store: ConfigStore, memory_db: MemoryDb, gemini: GeminiService, on_route_command: Callable[[str, str], Awaitable[dict[str, Any]]], on_ui_event: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.assets_dir, self.config_store, self.memory_db, self.gemini = assets_dir, config_store, memory_db, gemini
        self.on_route_command, self.on_ui_event = on_route_command, on_ui_event
        self._loop: asyncio.AbstractEventLoop | None = None
        self.tts = TtsPlayer(get_output_device=lambda: self.config_store.config.output_device, on_level=lambda lvl: self._emit({"speak_level": lvl}))
        self.running = False
        self.status, self.phase = "Hazır • 'Jarvis' de veya Ctrl+Alt basılı tut", "idle"
        self._wake_stop, self._ptt_active, self._capturing = threading.Event(), threading.Event(), threading.Event()
        self._busy_lock = threading.Lock()
        self._ptt_chunks: list[np.ndarray] = []
        self._ptt_rate, self._ptt_thread = 16000, None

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

    def _stop_tts_drain(self) -> None:
        was_speaking = self.tts.is_speaking
        self.tts.stop_speaking()
        if was_speaking:
            time.sleep(0.18)

    def start_ptt(self) -> None:
        self._stop_tts_drain()
        live_tracker.mark_speech_start()
        if self._ptt_active.is_set():
            return
        self._ptt_chunks = []
        self._ptt_active.set()
        self._capturing.set()
        self.phase, self.status = "listening", "Dinleniyor..."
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
        threading.Thread(target=self._process_audio_chunks, args=(list(self._ptt_chunks), self._ptt_rate), daemon=True).start()

    def listen_once_async(self) -> None:
        self._stop_tts_drain()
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
        live_tracker.mark_speech_start()
        self._capturing.set()
        out: dict[str, Any] | None = None
        try:
            self._emit({"phase": "listening", "status": "Dinleniyor..."})
            chunks, sr, heard = capture_vad_speech(
                self.config_store.config.input_device,
                self.config_store.config.speech_pause_seconds,
                self._ptt_active.is_set,
                lambda lvl: self._emit({"mic_level": lvl}),
            )
            self._emit({"mic_level": 0.0})
            self._capturing.clear()
            if not heard or not chunks:
                self._emit({"phase": "idle", "status": self.status})
                return
            out = self._analyze_chunks_locked(chunks, sr)
        except Exception as exc:
            logger.warning("VAD capture error: %s", exc)
            self._emit({"phase": "idle", "status": self.status})
        finally:
            self._capturing.clear()
            self._busy_lock.release()
        if out:
            self._speak_turn_result(out)

    def _run_locked_turn(self, fn: Callable[[], dict[str, Any] | None]) -> None:
        out: dict[str, Any] | None = None
        try:
            with self._busy_lock:
                out = fn()
        except Exception as exc:
            logger.warning("Voice turn failed: %s", exc)
        if out:
            self._speak_turn_result(out)
        elif not self._capturing.is_set():
            self._emit({"phase": "idle", "status": self.status})

    def _process_audio_chunks(self, chunks: list[np.ndarray], src_rate: int) -> None:
        self._run_locked_turn(lambda: self._analyze_chunks_locked(chunks, src_rate))

    def _process_prefilled_text(self, text: str) -> None:
        def _job() -> dict[str, Any]:
            self._emit({"phase": "thinking", "transcript": text, "status": "Düşünüyor..."})
            return run_voice_turn(None, text, self.config_store, self.memory_db, self.gemini, self.on_route_command, self._loop)
        self._run_locked_turn(_job)

    def _process_pcm_16k(self, pcm_16k: np.ndarray) -> None:
        def _job() -> dict[str, Any]:
            wav_bytes = pcm16_to_wav_bytes(pcm_16k, 16000)
            self._emit({"phase": "thinking", "status": "Düşünüyor..."})
            return run_voice_turn(wav_bytes, "", self.config_store, self.memory_db, self.gemini, self.on_route_command, self._loop)
        self._run_locked_turn(_job)

    def _analyze_chunks_locked(self, chunks: list[np.ndarray], src_rate: int) -> dict[str, Any] | None:
        if not chunks:
            self._emit({"phase": "idle", "status": self.status})
            return None
        raw_pcm = np.concatenate(chunks)
        if len(raw_pcm) < int(src_rate * 0.25):
            self._emit({"phase": "idle", "status": "Çok kısa kayıt."})
            return None
        wav_bytes = pcm16_to_wav_bytes(resample_mono_int16(raw_pcm, src_rate, 16000), 16000)
        self._emit({"phase": "thinking", "status": "Düşünüyor..."})
        return run_voice_turn(wav_bytes, "", self.config_store, self.memory_db, self.gemini, self.on_route_command, self._loop)

    def _speak_turn_result(self, out: dict[str, Any]) -> None:
        reply = str(out.get("reply") or "")
        self._emit({"phase": "speaking", "transcript": out.get("transcript", ""), "reply": reply, "pending": out.get("pending"), "point_px": out.get("point_px")})
        self.tts.speak_blocking(reply)
        if not self._capturing.is_set():
            self._emit({"phase": "idle", "status": self.status})

    def _on_barge_in(self, remainder: str) -> None:
        self.tts.stop_speaking()
        time.sleep(0.06)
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
            on_wake_audio=lambda pcm: threading.Thread(target=self._process_pcm_16k, args=(pcm,), daemon=True).start(),
            is_tts_speaking=lambda: self.tts.is_speaking,
            get_tts_text=lambda: self.tts.current_text,
            on_barge_in=self._on_barge_in,
            get_wake_mode=lambda: self.config_store.config.wake_mode,
            get_pause_seconds=lambda: self.config_store.config.speech_pause_seconds,
        )

    def _emit(self, payload: dict[str, Any]) -> None:
        if self.on_ui_event:
            self.on_ui_event(payload)
