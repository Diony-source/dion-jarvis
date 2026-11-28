"""Continuous ONNX + standalone 'Jarvis' wake detector with live voice barge-in."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np
import onnxruntime as ort
import sounddevice as sd

from jarvis_core.audio_io import adaptive_threshold, auto_pick_live_mic, resample_mono_int16
from jarvis_core.barge_in import extract_wake_command, has_stop_word, is_tts_self_echo, recognize_tr_utterance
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
    on_wake_utterance: Callable[[str], None] | None = None,
    is_tts_speaking: Callable[[], bool] = lambda: False,
    get_tts_text: Callable[[], str] = lambda: "",
    on_barge_in: Callable[[str], None] | None = None,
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

    while not stop_event.is_set():
        if is_paused():
            stop_event.wait(0.12)
            continue
        action_kind, action_text = "", ""
        pre_roll: deque[np.ndarray] = deque(maxlen=4)
        burst_chunks: list[np.ndarray] = []
        noise_samples: list[float] = []
        in_burst, sil_frames = False, 0

        try:
            with MicStream(device=mic_idx, samplerate=sr, blocksize=block) as stream:
                while not stop_event.is_set() and not is_paused():
                    chunk, _ = stream.read(block)
                    mono = chunk[:, 0]
                    pre_roll.append(mono.copy())
                    pcm_16k = resample_mono_int16(mono, sr, 16000)

                    mel = mel_s.run(None, {mel_s.get_inputs()[0].name: pcm_16k.astype(np.float32)[None, :]})[0]
                    mel_buf = np.vstack([mel_buf, (mel / 10.0 + 2.0).reshape(-1, 32)])[-150:]
                    if mel_buf.shape[0] >= 76:
                        emb = emb_s.run(None, {emb_s.get_inputs()[0].name: mel_buf[-76:][None, :, :, None]})[0].reshape(-1, 96)
                        emb_buf = np.vstack([emb_buf, emb])[-16:]
                        raw_out = ww_s.run(None, {ww_s.get_inputs()[0].name: emb_buf[None, :, :]})[0]
                        score = float(np.asarray(raw_out).reshape(-1)[0])
                        now = time.monotonic()
                        if score >= min(get_threshold(), 0.14) and now >= cooldown_until:
                            cooldown_until = now + 2.2
                            action_kind = "barge" if (is_tts_speaking() and on_barge_in) else "wake"
                            break

                    rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)))
                    if not in_burst:
                        noise_samples.append(rms)
                        if len(noise_samples) > 12:
                            noise_samples.pop(0)
                    base_thr = adaptive_threshold(noise_samples)
                    speech_thr = max(520.0, base_thr * 1.4) if is_tts_speaking() else base_thr

                    if rms > speech_thr:
                        if not in_burst:
                            in_burst = True
                            burst_chunks = list(pre_roll)
                            sil_frames = 0
                        else:
                            burst_chunks.append(mono.copy())
                            sil_frames = 0
                    elif in_burst:
                        burst_chunks.append(mono.copy())
                        sil_frames += 1

                    max_burst_frames = 14 if is_tts_speaking() else 45
                    end_sil = 4 if is_tts_speaking() else 6
                    if in_burst and (sil_frames >= end_sil or len(burst_chunks) >= max_burst_frames):
                        merged_16k = resample_mono_int16(np.concatenate(burst_chunks), sr, 16000)
                        in_burst, burst_chunks, sil_frames = False, [], 0
                        heard = recognize_tr_utterance(merged_16k)
                        if not heard:
                            continue
                        if is_tts_speaking():
                            if is_tts_self_echo(heard, get_tts_text()):
                                continue
                            matched, tail = extract_wake_command(heard)
                            if matched or has_stop_word(heard):
                                action_kind, action_text = "barge", (tail if matched else heard)
                                break
                        else:
                            matched, tail = extract_wake_command(heard)
                            if matched:
                                action_kind, action_text = "wake", tail
                                break

            if action_kind:
                mel_buf = np.zeros((0, 32), dtype=np.float32)
                emb_buf = np.zeros((16, 96), dtype=np.float32)
                if action_kind == "barge" and on_barge_in is not None:
                    on_barge_in(action_text)
                elif action_text and on_wake_utterance is not None:
                    on_wake_utterance(action_text)
                else:
                    on_detected()
        except Exception as exc:
            logger.warning("Wake loop audio warning: %s", exc)
            stop_event.wait(0.8)
