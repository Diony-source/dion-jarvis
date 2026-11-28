"""Deterministic Windows GUI automation: window focus, clipboard paste, hotkeys, Discord, and browser tabs."""

from __future__ import annotations

import ctypes
import logging
import re
import subprocess
import time
from typing import Any

import psutil

from jarvis_core.screen_actor import get_active_window_title, is_click_safe

logger = logging.getLogger("jarvis.winauto")

_USER32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
_KERNEL32 = getattr(ctypes, "windll", None) and ctypes.windll.kernel32
_SW_RESTORE = 9
_KEYEVENTF_KEYUP = 0x0002
_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002
_VK = {
    "ctrl": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "enter": 0x0D,
    "esc": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "k": 0x4B,
    "m": 0x4D,
    "t": 0x54,
    "v": 0x56,
    "w": 0x57,
    "a": 0x41,
}
_APP_LAUNCH = {
    "discord": "Update.exe --processStart Discord.exe",
    "spotify": "spotify.exe",
    "chrome": "chrome.exe",
    "msedge": "msedge.exe",
    "edge": "msedge.exe",
}
_BROWSERS = ("chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe", "firefox.exe")


def _fold_tr(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().translate(str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")).lower())


def list_open_windows() -> list[dict[str, Any]]:
    if not _USER32:
        return []
    out: list[dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd: int, _lp: int) -> bool:
        if _USER32.IsWindowVisible(hwnd):
            ln = int(_USER32.GetWindowTextLengthW(hwnd))
            if ln > 0:
                buf = ctypes.create_unicode_buffer(ln + 1)
                _USER32.GetWindowTextW(hwnd, buf, ln + 1)
                pid = ctypes.c_ulong()
                _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                try:
                    proc = psutil.Process(pid.value).name()
                except Exception:
                    proc = ""
                title = buf.value.strip()
                if title and proc.lower() not in ("textinputhost.exe", "applicationframehost.exe"):
                    out.append({"hwnd": int(hwnd), "pid": int(pid.value), "process": proc, "title": title})
        return True

    _USER32.EnumWindows(_cb, 0)
    return out[:30]


def _bring_to_front(hwnd: int) -> None:
    if not _USER32:
        return
    if _USER32.IsIconic(hwnd):
        _USER32.ShowWindow(hwnd, _SW_RESTORE)
    _USER32.keybd_event(0x12, 0, 0, 0)
    _USER32.keybd_event(0x12, 0, _KEYEVENTF_KEYUP, 0)
    _USER32.SetForegroundWindow(hwnd)


def focus_window(query: str) -> tuple[bool, str]:
    q = _fold_tr(query)
    if not q:
        return False, "Odaklanılacak pencere belirtilmedi."
    wins = list_open_windows()
    for w in wins:
        if q in _fold_tr(w["title"]) or q in _fold_tr(w["process"]):
            _bring_to_front(w["hwnd"])
            time.sleep(0.25)
            return True, f"{w['title']} penceresine geçildi."

    for key, cmd in _APP_LAUNCH.items():
        if key in q:
            try:
                subprocess.Popen(cmd, shell=True)
            except OSError as exc:
                return False, f"{key} başlatılamadı: {exc}"
            for _ in range(15):
                time.sleep(0.3)
                for w in list_open_windows():
                    if key in _fold_tr(w["process"]) or key in _fold_tr(w["title"]):
                        _bring_to_front(w["hwnd"])
                        return True, f"{w['title']} açıldı ve öne getirildi."
            return False, f"{key} başlatıldı ancak penceresi henüz görünmedi."
    return False, f"'{query}' ile eşleşen açık pencere bulunamadı."


def press_hotkey(keys: list[str]) -> str:
    if not _USER32 or not keys:
        return "Tuş kombinasyonu desteklenmiyor."
    codes = [_VK[k.strip().lower()] for k in keys if k.strip().lower() in _VK]
    if not codes:
        return f"Bilinmeyen tuşlar: {keys}"
    for code in codes:
        _USER32.keybd_event(code, 0, 0, 0)
        time.sleep(0.02)
    for code in reversed(codes):
        _USER32.keybd_event(code, 0, _KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)
    return "Tuş kombinasyonu gönderildi."


def paste_text(text: str, press_enter: bool = False) -> str:
    if not text or not _USER32 or not _KERNEL32:
        return "Yazılacak metin boş."
    if not is_click_safe(get_active_window_title()):
        return "Güvenlik nedeniyle hassas pencerede otomatik yazma engellendi."
    data = (text + "\0").encode("utf-16-le")
    if not _USER32.OpenClipboard(0):
        return "Pano açılamadı."
    try:
        _USER32.EmptyClipboard()
        hmem = _KERNEL32.GlobalAlloc(_GMEM_MOVEABLE, len(data))
        if not hmem:
            return "Pano belleği ayrılamadı."
        _KERNEL32.GlobalLock.restype = ctypes.c_void_p
        ptr = _KERNEL32.GlobalLock(hmem)
        ctypes.memmove(ptr, data, len(data))
        _KERNEL32.GlobalUnlock(hmem)
        _USER32.SetClipboardData(_CF_UNICODETEXT, hmem)
    finally:
        _USER32.CloseClipboard()
    press_hotkey(["ctrl", "v"])
    time.sleep(0.12)
    if press_enter:
        press_hotkey(["enter"])
    return f"'{text[:40]}' yazıldı."


def send_discord_message(recipient: str, message: str) -> str:
    rec = recipient.strip()
    msg = message.strip()
    if not rec or not msg:
        return "Discord için hem alıcı hem mesaj metni gerekli."
    ok, info = focus_window("discord")
    if not ok:
        return info
    time.sleep(0.45)
    press_hotkey(["ctrl", "k"])
    time.sleep(0.38)
    paste_text(rec, press_enter=False)
    time.sleep(0.50)
    press_hotkey(["enter"])
    time.sleep(0.45)
    paste_text(msg, press_enter=True)
    return f"Discord'da {rec} kişisine '{msg}' mesajını gönderdim."


def control_browser_tab(tab_query: str, action: str = "switch") -> str:
    wins = list_open_windows()
    q_fold = _fold_tr(tab_query)
    browser_wins = [w for w in wins if w["process"].lower() in _BROWSERS]
    if not browser_wins:
        return "Açık bir tarayıcı penceresi bulunamadı."
    target = next((w for w in browser_wins if q_fold and q_fold in _fold_tr(w["title"])), browser_wins[0])
    _bring_to_front(target["hwnd"])
    time.sleep(0.28)
    if q_fold and q_fold not in _fold_tr(target["title"]):
        press_hotkey(["ctrl", "shift", "a"])
        time.sleep(0.38)
        paste_text(tab_query.strip(), press_enter=False)
        time.sleep(0.45)
        press_hotkey(["enter"])
        time.sleep(0.40)

    act = action.strip().lower()
    if act in ("pause_video", "play_video", "toggle_video"):
        press_hotkey(["esc"])
        time.sleep(0.08)
        press_hotkey(["k"])
    elif act == "mute_tab":
        press_hotkey(["m"])
    elif act == "close_tab":
        press_hotkey(["ctrl", "w"])
    active = get_active_window_title() or target["title"]
    if act in ("pause_video", "play_video", "toggle_video"):
        return f"'{active}' sekmesindeki videonun oynatması değiştirildi."
    if act == "close_tab":
        return f"'{tab_query or active}' sekmesi kapatıldı."
    if act == "mute_tab":
        return f"'{active}' sekmesinin sesi değiştirildi."
    return f"'{active}' sekmesine geçildi."
