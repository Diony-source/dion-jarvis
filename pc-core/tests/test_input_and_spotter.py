"""Integration tests for 64-bit SendInput, OfflineSpotter latency/accuracy, and dual-monitor capture."""

import ctypes
import subprocess
import time

import numpy as np

from jarvis_core.input_driver import INPUT
from jarvis_core.offline_spotter import OfflineSpotter
from jarvis_core.screen_vision import capture_all_monitors


def _synth_16k_phrase(phrase: str) -> np.ndarray:
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$ms=New-Object System.IO.MemoryStream; "
        "$fmt=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono); "
        "$s.SetOutputToAudioStream($ms,$fmt); "
        f"$s.Speak('{phrase}'); "
        "[Convert]::ToBase64String($ms.ToArray())"
    )
    import base64

    b64 = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps], text=True, timeout=8).strip()
    raw = base64.b64decode(b64)
    return np.frombuffer(raw, dtype=np.int16)


def test_win32_input_struct_is_40_bytes_on_x64() -> None:
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected


def test_offline_spotter_recognizes_jarvis_fast_and_rejects_chatter() -> None:
    spotter = OfflineSpotter()
    try:
        jarvis_pcm = _synth_16k_phrase("Jarvis")
        hey_pcm = _synth_16k_phrase("Hey Jarvis")
        noise_pcm = _synth_16k_phrase("Hello world how are you today")

        _ = spotter.spot_wav(jarvis_pcm)  # warm up PowerShell worker
        t0 = time.perf_counter()
        ok1, txt1, conf1 = spotter.spot_wav(jarvis_pcm)
        dt1 = time.perf_counter() - t0
        ok2, txt2, _ = spotter.spot_wav(hey_pcm)
        ok3, _, _ = spotter.spot_wav(noise_pcm)

        assert ok1 is True and txt1 == "jarvis" and conf1 >= 0.55
        assert dt1 < 0.35
        assert ok2 is True and "jarvis" in txt2
        assert ok3 is False
    finally:
        spotter.close()


def test_capture_all_monitors_returns_valid_list() -> None:
    mons = capture_all_monitors(max_width=800)
    assert isinstance(mons, list)
