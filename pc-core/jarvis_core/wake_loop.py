"""Continuous ONNX + selectable 'Jarvis'/'Hey Jarvis' wake loop with background STT barge-in."""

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
    get_wake_mode: Callable[[], str] = lambda: "jarvis",
    get_pause_seconds: Callable[[], float] = lambda: 3.4,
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
    mel_buf, emb_buf = np.zeros((0, 32), dtype=np.float32), np.zeros((16, 96), dtype=np.float32)
    cooldown_until = 0.0

    while not stop_event.is_set():
        if is_paused():
            stop_event.wait(0.12)
            continue
        result_box: dict[str, str] = {}
        wake_hit = threading.Event()
        pre_roll: deque[np.ndarray] = deque(maxlen=4)
        burst_chunks: list[np.ndarray] = []
        noise_samples: list[float] = []
        in_burst, sil_frames = False, 0

        def _eval_burst(pcm_data: np.ndarray, while_tts: bool, mode: str) -> None:
            heard = recognize_tr_utterance(pcm_data)
            if not heard or wake_hit.is_set():
                return
            if while_tts:
                if is_tts_self_echo(heard, get_tts_text()):
                    return
                matched, tail = extract_wake_command(heard, wake_mode="both")
                if matched or has_stop_word(heard):
                    result_box["kind"] = "barge"
                    result_box["text"] = tail if matched else heard
                    wake_hit.set()
            else:
                matched, tail = extract_wake_command(heard, wake_mode=mode)
                if matched:
                    result_box["kind"] = "wake"
                    result_box["text"] = tail
                    wake_hit.set()

        try:
            with MicStream(device=mic_idx, samplerate=sr, blocksize=block) as stream:
                while not stop_event.is_set() and not is_paused() and not wake_hit.is_set():
                    chunk, _ = stream.read(block)
                    mono = chunk[:, 0]
                    pre_roll.append(mono.copy())
                    pcm_16k = resample_mono_int16(mono, sr, 16000)

                    speaking_now = is_tts_speaking()
                    mode_now = get_wake_mode()
                    if mode_now in ("hey_jarvis", "both") or speaking_now:
                        mel = mel_s.run(None, {mel_s.get_inputs()[0].name: pcm_16k.astype(np.float32)[None, :]})[0]
                        mel_buf = np.vstack([mel_buf, (mel / 10.0 + 2.0).reshape(-1, 32)])[-150:]
                        if mel_buf.shape[0] >= 76:
                            emb = emb_s.run(None, {emb_s.get_inputs()[0].name: mel_buf[-76:][None, :, :, None]})[0].reshape(-1, 96)
                            emb_buf = np.vstack([emb_buf, emb])[-16:]
                            raw_out = ww_s.run(None, {ww_s.get_inputs()[0].name: emb_buf[None, :, :]})[0]
                            score = float(np.asarray(raw_out).reshape(-1)[0])
                            now = time.monotonic()
                            if score >= min(get_threshold(), 0.14) and now >= cooldown_until:
                                cooldown_until = now + 2.0
                                result_box["kind"] = "barge" if (speaking_now and on_barge_in) else "wake"
                                result_box["text"] = ""
                                wake_hit.set()
                                break

                    rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)))
                    if not in_burst:
                        noise_samples.append(rms)
                        if len(noise_samples) > 12:
                            noise_samples.pop(0)
                    base_thr = max(140.0, adaptive_threshold(noise_samples) * 0.72)
                    speech_thr = max(150.0, base_thr * 1.45) if speaking_now else base_thr

                    if rms > speech_thr:
                        burst_chunks = list(pre_roll) if not in_burst else burst_chunks + [mono.copy()]
                        in_burst, sil_frames = True, 0
                    elif in_burst:
                        burst_chunks.append(mono.copy())
                        sil_frames += 1

                    if not in_burst:
                        continue
                    long_sil = max(25, int(get_pause_seconds() / 0.08))
                    if speaking_now:
                        ready = sil_frames >= 3 or len(burst_chunks) >= 12
                    elif len(burst_chunks) <= 18:
                        ready = sil_frames >= 6
                    else:
                        ready = sil_frames >= long_sil or len(burst_chunks) >= 240
                    if ready:
                        merged = resample_mono_int16(np.concatenate(burst_chunks), sr, 16000)
                        in_burst, burst_chunks, sil_frames = False, [], 0
                        threading.Thread(target=_eval_burst, args=(merged, speaking_now, mode_now), daemon=True).start()

            if wake_hit.is_set():
                mel_buf, emb_buf = np.zeros((0, 32), dtype=np.float32), np.zeros((16, 96), dtype=np.float32)
                kind, txt = result_box.get("kind", ""), result_box.get("text", "")
                if kind == "barge" and on_barge_in is not None:
                    on_barge_in(txt)
                elif txt and on_wake_utterance is not None:
                    on_wake_utterance(txt)
                else:
                    on_detected()
        except Exception as exc:
            logger.warning("Wake loop audio warning: %s", exc)
            stop_event.wait(0.8)
