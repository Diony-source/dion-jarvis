"""Optional local PC 'Hey Jarvis' ONNX wake-word + Turkish STT + Neural TTS."""

from __future__ import annotations

import asyncio
import io
import logging
import threading
import wave
from pathlib import Path
from typing import Awaitable, Callable

import edge_tts
import miniaudio
import numpy as np
import onnxruntime as ort
import sounddevice as sd
import speech_recognition as sr

logger = logging.getLogger("jarvis.voice")


class PcVoiceEngine:
    """Runs local openWakeWord ONNX inference + Edge-TTS playback on Windows PC."""

    SAMPLE_RATE = 16000
    CHUNK_SAMPLES = 1280  # 80ms frame expected by openWakeWord

    def __init__(
        self,
        assets_dir: Path,
        on_command: Callable[[str], Awaitable[str]],
        get_threshold: Callable[[], float],
    ) -> None:
        self.assets_dir = assets_dir
        self.on_command = on_command
        self.get_threshold = get_threshold
        self.running = False
        self.status = "Hazır (Kapalı)"
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event = threading.Event()
        self._busy_lock = threading.Lock()

    def models_available(self) -> bool:
        needed = ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx")
        return all((self.assets_dir / f).exists() for f in needed)

    def start(self, loop: asyncio.AbstractEventLoop) -> tuple[bool, str]:
        if self.running:
            return True, "Zaten dinleniyor."
        if not self.models_available():
            self.status = "ONNX modelleri bulunamadı"
            return False, self.status
        try:
            sd.query_devices(kind="input")
        except Exception as exc:
            self.status = f"Mikrofon bulunamadı: {exc}"
            return False, self.status

        self._loop = loop
        self._stop_event.clear()
        self.running = True
        self.status = "'Hey Jarvis' dinleniyor"
        self._thread = threading.Thread(target=self._wake_loop, daemon=True)
        self._thread.start()
        return True, self.status

    def stop(self) -> None:
        self._stop_event.set()
        self.running = False
        self.status = "Duraklatıldı"

    def listen_once_async(self) -> None:
        if not self._loop:
            return
        threading.Thread(target=self._handle_interaction_sync, daemon=True).start()

    def _wake_loop(self) -> None:
        try:
            mel_sess = ort.InferenceSession(str(self.assets_dir / "melspectrogram.onnx"))
            emb_sess = ort.InferenceSession(str(self.assets_dir / "embedding_model.onnx"))
            ww_sess = ort.InferenceSession(str(self.assets_dir / "hey_jarvis_v0.1.onnx"))
        except Exception as exc:
            self.status = f"ONNX başlatma hatası: {exc}"
            self.running = False
            return

        mel_buffer = np.zeros((0, 32), dtype=np.float32)
        emb_buffer = np.zeros((16, 96), dtype=np.float32)
        cooldown_until = 0.0

        while not self._stop_event.is_set():
            try:
                with sd.InputStream(samplerate=self.SAMPLE_RATE, channels=1, dtype="int16", blocksize=self.CHUNK_SAMPLES) as stream:
                    while not self._stop_event.is_set():
                        chunk, _ = stream.read(self.CHUNK_SAMPLES)
                        audio = chunk[:, 0].astype(np.float32)[None, :]
                        mel = mel_sess.run(None, {mel_sess.get_inputs()[0].name: audio})[0]
                        mel = mel / 10.0 + 2.0
                        mel_frames = mel.reshape(-1, 32)
                        mel_buffer = np.vstack([mel_buffer, mel_frames])[-150:]
                        if mel_buffer.shape[0] < 76:
                            continue
                        emb_in = mel_buffer[-76:][None, :, :, None]
                        emb = emb_sess.run(None, {emb_sess.get_inputs()[0].name: emb_in})[0].reshape(-1, 96)
                        emb_buffer = np.vstack([emb_buffer, emb])[-16:]
                        score = float(ww_sess.run(None, {ww_sess.get_inputs()[0].name: emb_buffer[None, :, :]})[0][0][0])
                        import time
                        now = time.monotonic()
                        if score >= self.get_threshold() and now >= cooldown_until:
                            cooldown_until = now + 3.0
                            stream.stop()
                            self._handle_interaction_sync()
                            break
            except Exception as exc:
                logger.warning("Wake loop audio warning: %s", exc)
                self._stop_event.wait(1.0)

    def _handle_interaction_sync(self) -> None:
        if not self._busy_lock.acquire(blocking=False):
            return
        try:
            self.status = "Komut dinleniyor..."
            pcm = self._record_phrase(seconds=4.5)
            transcript = self._transcribe_tr(pcm)
            if not transcript:
                self._speak_blocking("Seni duyamadım.")
                return
            self.status = f"İşleniyor: {transcript}"
            if self._loop:
                fut = asyncio.run_coroutine_threadsafe(self.on_command(transcript), self._loop)
                reply = fut.result(timeout=20.0)
                self._speak_blocking(reply)
        except Exception as exc:
            logger.warning("Voice interaction error: %s", exc)
        finally:
            self.status = "'Hey Jarvis' dinleniyor" if self.running else "Hazır (Kapalı)"
            self._busy_lock.release()

    def _record_phrase(self, seconds: float) -> bytes:
        frames = int(self.SAMPLE_RATE * seconds)
        recording = sd.rec(frames, samplerate=self.SAMPLE_RATE, channels=1, dtype="int16")
        sd.wait()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.SAMPLE_RATE)
            wf.writeframes(recording.tobytes())
        return buf.getvalue()

    @staticmethod
    def _transcribe_tr(wav_bytes: bytes) -> str:
        rec = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
            audio_data = rec.record(source)
        try:
            return str(rec.recognize_google(audio_data, language="tr-TR")).strip()
        except (sr.UnknownValueError, sr.RequestError):
            return ""

    def _speak_blocking(self, text: str) -> None:
        if not text.strip():
            return
        try:
            mp3_bytes = asyncio.run(self._synthesize_edge_tts(text))
            decoded = miniaudio.decode(mp3_bytes, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
            samples = np.frombuffer(decoded.samples, dtype=np.int16)
            sd.play(samples, samplerate=24000)
            sd.wait()
        except Exception as exc:
            logger.warning("Edge-TTS playback skipped: %s", exc)

    @staticmethod
    async def _synthesize_edge_tts(text: str) -> bytes:
        comm = edge_tts.Communicate(text=text, voice="tr-TR-AhmetNeural")
        chunks: list[bytes] = []
        async for item in comm.stream():
            if item["type"] == "audio":
                chunks.append(item["data"])
        return b"".join(chunks)
