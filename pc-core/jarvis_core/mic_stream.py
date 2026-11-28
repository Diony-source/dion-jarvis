"""Callback-based microphone stream compatible with Windows WDM-KS and MME/WASAPI."""

from __future__ import annotations

import logging
import queue
from typing import Any

import numpy as np
import sounddevice as sd

logger = logging.getLogger("jarvis.mic")


class MicStream:
    """Drop-in callback replacement for blocking sounddevice.InputStream.read()."""

    def __init__(
        self,
        device: int | None,
        samplerate: int,
        blocksize: int,
        channels: int = 1,
        dtype: str = "int16",
    ) -> None:
        self.device = device
        self.samplerate = samplerate
        self.blocksize = blocksize
        self.channels = channels
        self.dtype = dtype
        self._q: queue.Queue[np.ndarray] = queue.Queue()
        self._buf = np.zeros((0, 1), dtype=np.int16)
        self._stream: sd.InputStream | None = None

    def _cb(self, indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        del frames, time_info, status
        arr = np.asarray(indata)
        if arr.ndim == 2 and arr.shape[1] > 1:
            mono = np.mean(arr.astype(np.float32), axis=1).astype(np.int16).reshape(-1, 1)
        else:
            mono = arr.reshape(-1, 1).astype(np.int16)
        self._q.put(mono.copy())

    def _open_stream(self, ch: int) -> sd.InputStream:
        stream = sd.InputStream(
            samplerate=self.samplerate,
            channels=ch,
            dtype=self.dtype,
            device=self.device,
            blocksize=self.blocksize,
            callback=self._cb,
        )
        stream.start()
        return stream

    def __enter__(self) -> MicStream:
        self._q = queue.Queue()
        self._buf = np.zeros((0, 1), dtype=np.int16)
        try:
            self._stream = self._open_stream(self.channels)
        except Exception:
            if self.channels != 1:
                raise
            # WDM-KS drivers often reject mono capture when the hardware exposes 2 channels.
            self._stream = self._open_stream(2)
        return self

    def read(self, frames: int) -> tuple[np.ndarray, bool]:
        while len(self._buf) < frames:
            try:
                chunk = self._q.get(timeout=2.0)
            except queue.Empty as exc:
                raise RuntimeError("Mikrofondan ses gelmiyor") from exc
            self._buf = np.vstack([self._buf, chunk]) if len(self._buf) else chunk
        out = self._buf[:frames]
        self._buf = self._buf[frames:]
        return out, False

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
            except Exception as exc:
                logger.debug("MicStream stop warning: %s", exc)

    def __exit__(self, *args: Any) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
            except Exception as exc:
                logger.debug("MicStream exit stop warning: %s", exc)
            try:
                self._stream.close()
            except Exception as exc:
                logger.debug("MicStream close warning: %s", exc)
            self._stream = None
