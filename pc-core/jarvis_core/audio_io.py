"""Windows audio device discovery, resampling, auto-live mic selection, and stereo TTS."""

from __future__ import annotations

import asyncio
import io
import logging
import re
import subprocess
import threading
import time
import wave
from typing import Any, Callable

import edge_tts
import miniaudio
import numpy as np
import sounddevice as sd

logger = logging.getLogger("jarvis.audio")

_EXCLUDED_INPUT_KEYWORDS = (
    "stereo",
    "karışım",
    "karisim",
    "mix",
    "hat giri",
    "line in",
    "eşleştirici",
    "mapper",
    "birincil ses yakalama",
)


def _is_excluded_input_name(name: str) -> bool:
    low = name.lower()
    return any(kw in low for kw in _EXCLUDED_INPUT_KEYWORDS)


def list_input_devices() -> list[dict[str, Any]]:
    devices = sd.query_devices()
    mme = [
        {"index": i, "name": d["name"], "samplerate": int(d["default_samplerate"])}
        for i, d in enumerate(devices)
        if d["hostapi"] == 0 and d["max_input_channels"] > 0 and not _is_excluded_input_name(d["name"])
    ]
    seen_prefixes = {item["name"][:22].lower() for item in mme}
    extras = [
        {"index": i, "name": d["name"], "samplerate": int(d["default_samplerate"])}
        for i, d in enumerate(devices)
        if d["hostapi"] == 3
        and d["max_input_channels"] > 0
        and not _is_excluded_input_name(d["name"])
        and d["name"][:22].lower() not in seen_prefixes
    ]
    return mme + extras


def list_output_devices() -> list[dict[str, Any]]:
    return [
        {"index": i, "name": d["name"], "samplerate": int(d["default_samplerate"])}
        for i, d in enumerate(sd.query_devices())
        if d["hostapi"] == 0 and d["max_output_channels"] > 0
    ]


def resample_mono_int16(samples: np.ndarray, src_rate: int, dst_rate: int = 16000) -> np.ndarray:
    if len(samples) == 0 or src_rate == dst_rate:
        return samples.astype(np.int16)
    src_len = len(samples)
    dst_len = max(1, int(round(src_len * dst_rate / float(src_rate))))
    x_old = np.linspace(0.0, 1.0, src_len, endpoint=False)
    x_new = np.linspace(0.0, 1.0, dst_len, endpoint=False)
    resampled = np.interp(x_new, x_old, samples.astype(np.float32))
    return np.clip(resampled, -32768.0, 32767.0).astype(np.int16)


def pcm16_to_wav_bytes(samples: np.ndarray, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.astype(np.int16).tobytes())
    return buf.getvalue()


def probe_mic_rms(device_index: int | None, duration_sec: float = 0.16) -> float:
    try:
        info = sd.query_devices(device_index, "input")
        sr = int(info["default_samplerate"])
        rec = sd.rec(int(sr * duration_sec), samplerate=sr, channels=1, dtype="float32", device=device_index)
        sd.wait()
        arr = np.nan_to_num(rec.astype(np.float64), nan=0.0, posinf=0.0, neginf=0.0)
        rms = float(np.sqrt(np.mean(arr * arr)))
        if not np.isfinite(rms) or rms > 1.5:
            return -1.0
        return rms
    except Exception as exc:
        logger.debug("Mic probe failed for device %s: %s", device_index, exc)
        return -1.0


def auto_pick_live_mic(configured_idx: int | None) -> int | None:
    if configured_idx is not None:
        try:
            dev_info = sd.query_devices(configured_idx)
            if dev_info["max_input_channels"] > 0 and not _is_excluded_input_name(dev_info["name"]):
                return configured_idx
        except Exception as exc:
            logger.debug("Configured mic %s unavailable: %s", configured_idx, exc)

    default_idx = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else None
    if default_idx is not None and default_idx >= 0:
        try:
            def_name = sd.query_devices(default_idx)["name"]
        except Exception as exc:
            logger.debug("Default mic query failed: %s", exc)
            def_name = ""
        if def_name and not _is_excluded_input_name(def_name) and probe_mic_rms(default_idx) >= 0.00008:
            return int(default_idx)

    best_idx = default_idx if (default_idx is not None and default_idx >= 0) else None
    best_rms = 0.0
    for dev in list_input_devices():
        rms = probe_mic_rms(dev["index"])
        if rms > best_rms:
            best_rms = rms
            best_idx = int(dev["index"])
    return best_idx if best_rms >= 0.00008 else (int(default_idx) if default_idx is not None and default_idx >= 0 else best_idx)


class TtsPlayer:
    """Streams 48kHz stereo Edge-TTS playback with <25ms barge-in interruption."""

    def __init__(self, get_output_device: Callable[[], int | None], on_level: Callable[[float], None] | None = None) -> None:
        self.get_output_device = get_output_device
        self.on_level = on_level
        self._stop_flag = threading.Event()
        self._play_lock = threading.Lock()
        self._sapi_proc: subprocess.Popen[bytes] | None = None
        self.is_speaking: bool = False
        self.current_text: str = ""

    def stop_speaking(self) -> None:
        self._stop_flag.set()
        proc = self._sapi_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        self.is_speaking = False
        if self.on_level:
            self.on_level(0.0)

    def speak_blocking(self, text: str) -> None:
        clean = re.sub(r"[\x00-\x1f\x7f]+", " ", text).strip()
        if not clean or not re.search(r"\w", clean):
            return
        with self._play_lock:
            self._stop_flag.clear()
            self.current_text = clean
            self.is_speaking = True
            try:
                mp3_bytes = asyncio.run(self._synthesize_mp3(clean))
                if self._stop_flag.is_set() or not mp3_bytes:
                    return
                decoded = miniaudio.decode(mp3_bytes, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=2, sample_rate=48000)
                pcm = np.frombuffer(decoded.samples, dtype=np.int16).reshape(-1, 2)
                self._stream_pcm(pcm, sample_rate=48000)
            except Exception as exc:
                print(f"Edge-TTS unavailable ({exc}), trying Windows SAPI fallback.")
                self._fallback_sapi(clean)
            finally:
                self.is_speaking = False
                self.current_text = ""
                if self.on_level:
                    self.on_level(0.0)

    def _stream_pcm(self, pcm: np.ndarray, sample_rate: int) -> None:
        out_dev = self.get_output_device()
        block = 1024
        with sd.OutputStream(samplerate=sample_rate, channels=2, dtype="int16", device=out_dev, blocksize=block) as stream:
            for start in range(0, len(pcm), block):
                if self._stop_flag.is_set():
                    break
                chunk = pcm[start : start + block]
                if self.on_level:
                    rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2))) / 9000.0
                    self.on_level(min(1.0, rms))
                stream.write(chunk)

    @staticmethod
    async def _synthesize_mp3(text: str) -> bytes:
        comm = edge_tts.Communicate(text=text, voice="tr-TR-AhmetNeural")
        chunks = [item["data"] async for item in comm.stream() if item["type"] == "audio"]
        return b"".join(chunks)

    def _fallback_sapi(self, text: str) -> None:
        safe = text.replace("'", " ")
        cmd = f"Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')"
        try:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", cmd],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._sapi_proc = proc
            deadline = time.monotonic() + 20.0
            while proc.poll() is None and time.monotonic() < deadline:
                if self._stop_flag.is_set():
                    proc.kill()
                    break
                time.sleep(0.05)
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            self._sapi_proc = None


def adaptive_threshold(noise_rms_samples: list[float]) -> float:
    if not noise_rms_samples:
        return 220.0
    noise_rms = float(sum(noise_rms_samples) / len(noise_rms_samples))
    return max(220.0, noise_rms * 3.0)
