"""Tests for audio resampling, screen vision mapping, and multimodal Gemini voice JSON."""

import asyncio
from pathlib import Path

import httpx
import numpy as np
import pytest

from jarvis_core.audio_io import pcm16_to_wav_bytes, resample_mono_int16
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.screen_vision import MonitorRect, capture_cursor_monitor


def test_resample_mono_int16_length_and_wav_header() -> None:
    src = np.sin(np.linspace(0, 20 * np.pi, 48000)).astype(np.float32) * 10000.0
    out = resample_mono_int16(src.astype(np.int16), src_rate=48000, dst_rate=16000)
    assert len(out) == 16000
    wav = pcm16_to_wav_bytes(out, 16000)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"


def test_monitor_rect_maps_normalized_coordinates() -> None:
    rect = MonitorRect(left=1920, top=0, width=2560, height=1440)
    px, py = rect.map_normalized_point(500, 250)
    assert px == 1920 + 1280
    assert py == 360

    jpeg_bytes, captured_rect = capture_cursor_monitor(max_width=640)
    assert jpeg_bytes is None or (len(jpeg_bytes) > 500 and captured_rect is not None)


def test_multimodal_voice_parses_route_and_point(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = MemoryDb(tmp_path / "mm.db")
    svc = GeminiService(db)

    class FakeResp:
        status_code = 200
        text = "ok"

        @staticmethod
        def json():
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"transcript":"Eren abimi hoparlörde ara","route_command":"Eren abimi hoparlörde ara","point_norm":[420,180],"reply":"Eren abini arıyorum."}'
                                }
                            ]
                        }
                    }
                ]
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url: str, json: dict, headers: dict):
            assert "gemini-flash-lite-latest" in url
            return FakeResp()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    wav = pcm16_to_wav_bytes(np.zeros(4000, dtype=np.int16), 16000)
    res = asyncio.run(svc.ask_multimodal_voice("demo-key", "Dion", wav, b"fakejpeg"))
    assert res["route_command"] == "Eren abimi hoparlörde ara"
    assert res["point_norm"] == [420, 180]
    assert res["reply"] == "Eren abini arıyorum."
    db.close()


def test_mic_stream_callback_reads_exact_frames(monkeypatch: pytest.MonkeyPatch) -> None:
    from jarvis_core import mic_stream

    class FakeInputStream:
        def __init__(self, *, samplerate: int, channels: int, dtype: str, device: int | None, blocksize: int, callback) -> None:
            del samplerate, channels, dtype, device, blocksize
            self._cb = callback

        def start(self) -> None:
            chunk = np.full((160, 1), 1000, dtype=np.int16)
            for _ in range(3):
                self._cb(chunk, 160, None, None)

        def stop(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(mic_stream.sd, "InputStream", FakeInputStream)
    with mic_stream.MicStream(device=None, samplerate=16000, blocksize=160) as stream:
        data, overflowed = stream.read(320)
        assert not overflowed
        assert data.shape == (320, 1)
        assert data.dtype == np.int16
        assert int(data[0, 0]) == 1000
