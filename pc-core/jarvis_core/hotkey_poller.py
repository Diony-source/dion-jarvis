"""Global Windows hotkey listener for Ctrl+Alt Push-to-Talk and Ctrl+Shift Quick Bar."""

from __future__ import annotations

import ctypes
from typing import Callable

from PyQt6.QtCore import QTimer

VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SHIFT = 0x10


class HotkeyPoller:
    """Polls Win32 GetAsyncKeyState safely without third-party hook issues."""

    def __init__(
        self,
        on_ptt_press: Callable[[], None],
        on_ptt_release: Callable[[], None],
        on_toggle_text: Callable[[], None],
    ) -> None:
        self.on_ptt_press = on_ptt_press
        self.on_ptt_release = on_ptt_release
        self.on_toggle_text = on_toggle_text
        self._ptt_down = False
        self._text_down = False
        self._timer = QTimer()
        self._timer.timeout.connect(self._poll)

    def start(self) -> None:
        self._timer.start(30)

    def stop(self) -> None:
        self._timer.stop()

    @staticmethod
    def _is_down(vk: int) -> bool:
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)

    def _poll(self) -> None:
        ctrl = self._is_down(VK_CONTROL)
        alt = self._is_down(VK_MENU)
        shift = self._is_down(VK_SHIFT)

        ptt_now = ctrl and alt and not shift
        if ptt_now and not self._ptt_down:
            self._ptt_down = True
            self.on_ptt_press()
        elif not ptt_now and self._ptt_down:
            self._ptt_down = False
            self.on_ptt_release()

        text_now = ctrl and shift and not alt
        if text_now and not self._text_down:
            self._text_down = True
            self.on_toggle_text()
        elif not text_now:
            self._text_down = False
