"""Crash-free 64-bit Win32 SendInput keyboard driver supporting full Turkish/Unicode text."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from jarvis_core.screen_actor import get_active_window_title, is_click_safe

_USER32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_INPUT_KEYBOARD = 1
_ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTunion(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTunion)]


if _USER32:
    _USER32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
    _USER32.SendInput.restype = ctypes.c_uint


def _send_inputs(items: list[INPUT]) -> int:
    if not _USER32 or not items:
        return 0
    arr = (INPUT * len(items))(*items)
    return int(_USER32.SendInput(len(items), arr, ctypes.sizeof(INPUT)))


def send_vk_chord(vk_codes: list[int]) -> None:
    if not _USER32 or not vk_codes:
        return
    downs = [INPUT(type=_INPUT_KEYBOARD, union=_INPUTunion(ki=KEYBDINPUT(wVk=code, wScan=0, dwFlags=0, time=0, dwExtraInfo=0))) for code in vk_codes]
    ups = [INPUT(type=_INPUT_KEYBOARD, union=_INPUTunion(ki=KEYBDINPUT(wVk=code, wScan=0, dwFlags=_KEYEVENTF_KEYUP, time=0, dwExtraInfo=0))) for code in reversed(vk_codes)]
    _send_inputs(downs)
    time.sleep(0.03)
    _send_inputs(ups)


def type_unicode_text(text: str, press_enter: bool = False) -> str:
    if not text or not _USER32:
        return "Yazılacak metin boş."
    if not is_click_safe(get_active_window_title()):
        return "Güvenlik nedeniyle hassas pencerede otomatik yazma engellendi."

    utf16 = text.encode("utf-16-le")
    events: list[INPUT] = []
    for i in range(0, len(utf16), 2):
        code_unit = int.from_bytes(utf16[i : i + 2], "little")
        events.append(INPUT(type=_INPUT_KEYBOARD, union=_INPUTunion(ki=KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=_KEYEVENTF_UNICODE, time=0, dwExtraInfo=0))))
        events.append(INPUT(type=_INPUT_KEYBOARD, union=_INPUTunion(ki=KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, time=0, dwExtraInfo=0))))
    for start in range(0, len(events), 40):
        _send_inputs(events[start : start + 40])
        time.sleep(0.01)

    if press_enter:
        time.sleep(0.10)
        send_vk_chord([0x0D])
    return f"'{text[:40]}' yazıldı."
