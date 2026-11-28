"""ONNX 'Hey Jarvis' wake-word detection loop extracted to keep voice_engine concise."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import onnxruntime as ort
import sounddevice as sd

from jarvis_core.audio_io import auto_pick_live_mic, resample_mono_int16
from jarvis_core.mic_stream import MicStream

logger = logging.getLogger("jarvis.wake")


def run_onnx_wake_loop(
    assets_dir: Path,
    stop_event: threading.Event,
    is_paused: Callable[[], bool],
    get_configured_mic: Callable[[], int | None],
    get_threshold: Callable[[], float],
    on_detected: Callable[[], None],
    on_error: Callable[[str], None],
) -> None:
    try:
        mel_s = ort.InferenceSession(str(assets_dir / "melspectrogram.onnx"))
        emb_s = ort.InferenceSession(str(assets_dir / "embedding_model.onnx"))
        ww_s = ort.InferenceSession(str(assets_dir / "hey_jarvis_v0.1.onnx"))
    except Exception as exc:
        on_error(f"ONNX hatası: {exc}")
        return

    mic_idx = auto_pick_live_mic(get_configured_mic())
    try:
        sr = int(sd.query_devices(mic_idx, "input")["default_samplerate"])
    except Exception:
        sr = 16000
    block = max(320, int(sr * 0.08))
    mel_buf = np.zeros((0, 32), dtype=np.float32)
    emb_buf = np.zeros((16, 96), dtype=np.float32)
    cooldown_until = 0.0
    detected = False

    while not stop_event.is_set():
        if is_paused():
            stop_event.wait(0.15)
            continue
        try:
            with MicStream(device=mic_idx, samplerate=sr, blocksize=block) as stream:
                while not stop_event.is_set() and not is_paused():
                    chunk, _ = stream.read(block)
                    pcm_16k = resample_mono_int16(chunk[:, 0], sr, 16000)
                    mel = mel_s.run(None, {mel_s.get_inputs()[0].name: pcm_16k.astype(np.float32)[None, :]})[0]
                    mel_buf = np.vstack([mel_buf, (mel / 10.0 + 2.0).reshape(-1, 32)])[-150:]
                    if mel_buf.shape[0] < 76:
                        continue
                    emb = emb_s.run(None, {emb_s.get_inputs()[0].name: mel_buf[-76:][None, :, :, None]})[0].reshape(-1, 96)
                    emb_buf = np.vstack([emb_buf, emb])[-16:]
                    raw_out = ww_s.run(None, {ww_s.get_inputs()[0].name: emb_buf[None, :, :]})[0]
                    score = float(np.asarray(raw_out).reshape(-1)[0])
                    now = time.monotonic()
                    if score >= get_threshold() and now >= cooldown_until:
                        cooldown_until = now + 3.5
                        detected = True
                        break
            if detected:
                detected = False
                mel_buf = np.zeros((0, 32), dtype=np.float32)
                emb_buf = np.zeros((16, 96), dtype=np.float32)
                on_detected()
        except Exception as exc:
            detected = False
            logger.warning("Wake loop audio warning: %s", exc)
            stop_event.wait(0.8)
