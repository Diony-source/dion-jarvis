"""Local-first multilingual speech-to-text via faster-whisper (CUDA -> CPU int8 auto-fallback)."""

from __future__ import annotations

import io
import logging
import threading
import wave
from typing import Any

import numpy as np

logger = logging.getLogger("jarvis.stt")

_MODEL_LOCK = threading.Lock()
_MODEL_INSTANCE: Any = None
_MODEL_KEY: str = ""
_CUDA_FAILED = False

_INITIAL_PROMPT = (
    "Jarvis. Türkçe ve İngilizce karışık komutlar: Spotify, YouTube, Discord, WhatsApp, "
    "Chrome, Brave, Edge, playlist, klasör, video, dakika, saniye, aç, kapat."
)


def _init_whisper(model_name: str, device: str, compute_type: str, **extra: Any):
    from faster_whisper import WhisperModel

    try:
        return WhisperModel(model_name, device=device, compute_type=compute_type, local_files_only=True, **extra)
    except Exception:
        return WhisperModel(model_name, device=device, compute_type=compute_type, **extra)


def _load_whisper(model_name: str):
    global _MODEL_INSTANCE, _MODEL_KEY, _CUDA_FAILED
    with _MODEL_LOCK:
        if _MODEL_INSTANCE is not None and _MODEL_KEY == model_name:
            return _MODEL_INSTANCE

        if not _CUDA_FAILED:
            try:
                inst = _init_whisper(model_name, "cuda", "float16")
                _MODEL_INSTANCE, _MODEL_KEY = inst, model_name
                logger.info("Loaded faster-whisper '%s' on CUDA float16.", model_name)
                return inst
            except (RuntimeError, ValueError, OSError) as exc:
                logger.info("Whisper CUDA unavailable (%s); falling back to CPU int8.", exc)
                _CUDA_FAILED = True
        inst = _init_whisper(model_name, "cpu", "int8", cpu_threads=6)
        _MODEL_INSTANCE, _MODEL_KEY = inst, model_name
        logger.info("Loaded faster-whisper '%s' on CPU int8.", model_name)
        return inst


def _wav_bytes_to_float32_16k(wav_bytes: bytes) -> np.ndarray | None:
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        if not raw or sw != 2:
            return None
        pcm = np.frombuffer(raw, dtype=np.int16)
        if ch > 1:
            pcm = pcm.reshape(-1, ch)[:, 0]
        if sr != 16000 and sr > 0:
            from jarvis_core.audio_io import resample_mono_int16

            pcm = resample_mono_int16(pcm, sr, 16000)
        return (pcm.astype(np.float32) / 32768.0).clip(-1.0, 1.0)
    except Exception as exc:
        logger.debug("WAV decode skipped: %s", exc)
        return None


def transcribe_pcm16(pcm_16k: np.ndarray, model_name: str = "small") -> str:
    global _MODEL_INSTANCE, _CUDA_FAILED
    if pcm_16k is None or len(pcm_16k) < 1600:
        return ""
    audio = (pcm_16k.astype(np.float32) / 32768.0).clip(-1.0, 1.0)
    return _run_transcribe(audio, model_name=model_name)


def transcribe_wav_bytes(wav_bytes: bytes | None, model_name: str = "small") -> str:
    if not wav_bytes:
        return ""
    audio = _wav_bytes_to_float32_16k(wav_bytes)
    if audio is None or len(audio) < 1600:
        return ""
    return _run_transcribe(audio, model_name=model_name)


def _run_transcribe(audio_f32: np.ndarray, model_name: str = "small") -> str:
    global _MODEL_INSTANCE, _CUDA_FAILED
    for attempt in range(2):
        try:
            model = _load_whisper(model_name)
            segments, _ = model.transcribe(
                audio_f32,
                beam_size=1,
                best_of=1,
                vad_filter=True,
                initial_prompt=_INITIAL_PROMPT,
            )
            text = " ".join(seg.text.strip() for seg in segments if seg.text and seg.text.strip()).strip()
            return text
        except (RuntimeError, ValueError, OSError) as exc:
            if attempt == 0 and not _CUDA_FAILED:
                logger.info("Whisper runtime fallback to CPU (%s).", exc)
                _CUDA_FAILED = True
                with _MODEL_LOCK:
                    _MODEL_INSTANCE = None
                continue
            logger.warning("Local STT transcribe skipped: %s", exc)
            return ""
        except Exception as exc:
            logger.warning("Local STT unexpected error: %s", exc)
            return ""
    return ""
