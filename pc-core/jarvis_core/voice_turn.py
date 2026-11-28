"""Executes VAD capture and multimodal voice/screen turns through the multi-step desktop agent."""

from __future__ import annotations

import asyncio
import threading
from typing import Any, Awaitable, Callable

import numpy as np
import sounddevice as sd

from jarvis_core.audio_io import adaptive_threshold, auto_pick_live_mic
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.mic_stream import MicStream


def play_wake_beep() -> None:
    try:
        import winsound
        winsound.Beep(760, 65)
    except Exception:
        pass


def capture_vad_speech(
    configured_mic: int | None,
    pause_seconds: float,
    is_ptt_active: Callable[[], bool],
    on_level: Callable[[float], None],
) -> tuple[list[np.ndarray], int, bool]:
    threading.Thread(target=play_wake_beep, daemon=True).start()
    mic_idx = auto_pick_live_mic(configured_mic)
    sr = int(sd.query_devices(mic_idx, "input")["default_samplerate"])
    block = int(sr * 0.08)
    silence_limit = max(25, int(pause_seconds / 0.08))
    chunks, noise_levels, speech_thr = [], [], 200.0
    heard_speech, silence_frames, start_wait = False, 0, 100
    with MicStream(device=mic_idx, samplerate=sr, blocksize=block) as stream:
        for i in range(560):
            if is_ptt_active():
                return [], sr, False
            data, _ = stream.read(block)
            mono = data[:, 0].copy()
            chunks.append(mono)
            rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)))
            if i < 3:
                noise_levels.append(rms)
                speech_thr = max(160.0, adaptive_threshold(noise_levels) * 0.85)
            on_level(min(1.0, rms / 5500.0))
            if rms > speech_thr:
                heard_speech, silence_frames = True, 0
            elif heard_speech:
                silence_frames += 1
                if silence_frames >= silence_limit:
                    break
            elif i >= start_wait:
                break
    return chunks, sr, heard_speech


def run_voice_turn(
    wav_bytes: bytes | None,
    prefilled_text: str,
    config_store: ConfigStore,
    memory_db: MemoryDb,
    gemini: GeminiService,
    on_route_command: Callable[[str, str], Awaitable[dict[str, Any]]],
    loop: asyncio.AbstractEventLoop | None,
) -> dict[str, Any]:
    if wav_bytes is None and prefilled_text.strip() and loop is not None:
        fut = asyncio.run_coroutine_threadsafe(on_route_command(prefilled_text.strip(), "pc-voice"), loop)
        routed = fut.result(timeout=45.0)
        return {
            "transcript": prefilled_text.strip(),
            "reply": str(routed.get("reply") or ""),
            "pending": routed.get("pending"),
            "point_px": routed.get("point_px"),
        }

    from jarvis_core import server

    if loop is not None:
        fut = asyncio.run_coroutine_threadsafe(
            server.run_voice_agent_turn(wav_bytes, prefilled_text),
            loop,
        )
        return fut.result(timeout=45.0)

    return asyncio.run(server.run_voice_agent_turn(wav_bytes, prefilled_text))
