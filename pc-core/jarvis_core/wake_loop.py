"""<50ms Offline System.Speech + ONNX wake loop with instant barge-in and single-breath WAV handoff."""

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
from jarvis_core.barge_in import extract_wake_command, recognize_tr_utterance
from jarvis_core.live_tracker import live_tracker
from jarvis_core.mic_stream import MicStream
from jarvis_core.offline_spotter import OfflineSpotter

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
    on_wake_audio: Callable[[np.ndarray], None] | None = None,
    is_tts_speaking: Callable[[], bool] = lambda: False,
    get_tts_text: Callable[[], str] = lambda: "",
    on_barge_in: Callable[[str], None] | None = None,
    get_wake_mode: Callable[[], str] = lambda: "jarvis",
    get_pause_seconds: Callable[[], float] = lambda: 3.4,
) -> None:
    del get_tts_text
    try:
        mel_s = ort.InferenceSession(str(assets_dir / "melspectrogram.onnx"))
        emb_s = ort.InferenceSession(str(assets_dir / "embedding_model.onnx"))
        ww_s = ort.InferenceSession(str(assets_dir / "hey_jarvis_v0.1.onnx"))
    except Exception as exc:
        on_error(f"ONNX hatası: {exc}")
        return

    spotter = OfflineSpotter()
    mic_idx = auto_pick_live_mic(get_configured_mic())
    try:
        sr = int(sd.query_devices(mic_idx, "input")["default_samplerate"])
    except Exception:
        sr = 16000
    block = max(320, int(sr * 0.08))
    mel_buf, emb_buf = np.zeros((0, 32), dtype=np.float32), np.zeros((16, 96), dtype=np.float32)
    cooldown_until = 0.0

    try:
        while not stop_event.is_set():
            if is_paused():
                stop_event.wait(0.10)
                continue
            action_kind, action_text, full_pcm = "", "", np.zeros(0, dtype=np.int16)
            wake_hit = threading.Event()
            pre_roll: deque[np.ndarray] = deque(maxlen=4)
            tts_ring: deque[np.ndarray] = deque(maxlen=12)
            burst_chunks: list[np.ndarray] = []
            noise_samples: list[float] = []
            in_burst, sil_frames, frame_tick, early_checked = False, 0, 0, False
            echo_mute_until = 0.0

            with MicStream(device=mic_idx, samplerate=sr, blocksize=block) as stream:
                while not stop_event.is_set() and not is_paused() and not wake_hit.is_set():
                    chunk, _ = stream.read(block)
                    mono = chunk[:, 0]
                    frame_tick += 1
                    pre_roll.append(mono.copy())
                    pcm_16k = resample_mono_int16(mono, sr, 16000)

                    speaking_now = is_tts_speaking()
                    if speaking_now:
                        echo_mute_until = time.monotonic() + 0.65
                    mode_now = get_wake_mode()
                    mel = mel_s.run(None, {mel_s.get_inputs()[0].name: pcm_16k.astype(np.float32)[None, :]})[0]
                    mel_buf = np.vstack([mel_buf, (mel / 10.0 + 2.0).reshape(-1, 32)])[-150:]
                    if mel_buf.shape[0] >= 76:
                        emb = emb_s.run(None, {emb_s.get_inputs()[0].name: mel_buf[-76:][None, :, :, None]})[0].reshape(-1, 96)
                        emb_buf = np.vstack([emb_buf, emb])[-16:]
                        raw_out = ww_s.run(None, {ww_s.get_inputs()[0].name: emb_buf[None, :, :]})[0]
                        score = float(np.asarray(raw_out).reshape(-1)[0])
                        now = time.monotonic()
                        if score >= min(get_threshold(), 0.13) and now >= cooldown_until:
                            cooldown_until = now + 2.0
                            action_kind = "barge" if (speaking_now and on_barge_in) else "wake"
                            wake_hit.set()
                            break

                    rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)))
                    if speaking_now or time.monotonic() < echo_mute_until:
                        pre_roll.clear()
                        burst_chunks.clear()
                        in_burst, sil_frames = False, 0
                        if speaking_now:
                            tts_ring.append(pcm_16k)
                            if frame_tick % 4 == 0 and len(tts_ring) >= 6 and rms >= 100.0:
                                ok, sp_txt, conf = spotter.spot_wav(np.concatenate(list(tts_ring)))
                                if ok and conf >= 0.48:
                                    action_kind = "barge"
                                    action_text = "dur" if sp_txt == "stop" else ""
                                    wake_hit.set()
                                    break
                        continue

                    if not in_burst:
                        noise_samples.append(rms)
                        if len(noise_samples) > 12:
                            noise_samples.pop(0)
                    speech_thr = max(130.0, adaptive_threshold(noise_samples) * 0.68)

                    if rms > speech_thr:
                        burst_chunks = list(pre_roll) if not in_burst else burst_chunks + [mono.copy()]
                        in_burst, sil_frames = True, 0
                    elif in_burst:
                        burst_chunks.append(mono.copy())
                        sil_frames += 1

                    if not in_burst:
                        continue
                    if not early_checked and len(burst_chunks) == 12:
                        early_checked = True
                        ok_e, sp_txt_e, conf_e = spotter.spot_wav(resample_mono_int16(np.concatenate(burst_chunks), sr, 16000))
                        if ok_e and conf_e >= 0.60 and (mode_now != "hey_jarvis" or "hey" in sp_txt_e):
                            if sil_frames >= 3:
                                action_kind = "wake"
                                wake_hit.set()
                                break

                    long_sil = max(25, int(get_pause_seconds() / 0.08))
                    is_short_end = len(burst_chunks) <= 18 and sil_frames >= 5
                    is_long_end = len(burst_chunks) > 18 and (sil_frames >= long_sil or len(burst_chunks) >= 240)
                    if not (is_short_end or is_long_end):
                        continue

                    merged_16k = resample_mono_int16(np.concatenate(burst_chunks), sr, 16000)
                    in_burst, burst_chunks, sil_frames, early_checked = False, [], 0, False
                    ok_s, sp_txt, conf = spotter.spot_wav(merged_16k[:24000])
                    if ok_s and conf >= 0.52 and (mode_now != "hey_jarvis" or "hey" in sp_txt):
                        action_kind = "wake"
                        if is_long_end:
                            full_pcm = merged_16k
                        wake_hit.set()
                        break

                    heard = recognize_tr_utterance(merged_16k)
                    matched, tail = extract_wake_command(heard, wake_mode=mode_now)
                    if matched:
                        action_kind, action_text = "wake", tail
                        if is_long_end:
                            full_pcm = merged_16k
                        wake_hit.set()
                        break

            if wake_hit.is_set():
                live_tracker.mark_speech_start()
                mel_buf, emb_buf = np.zeros((0, 32), dtype=np.float32), np.zeros((16, 96), dtype=np.float32)
                if action_kind == "barge" and on_barge_in is not None:
                    on_barge_in(action_text)
                elif len(full_pcm) > 16000 and on_wake_audio is not None:
                    on_wake_audio(full_pcm)
                elif action_text and on_wake_utterance is not None:
                    on_wake_utterance(action_text)
                else:
                    on_detected()
    finally:
        spotter.close()
