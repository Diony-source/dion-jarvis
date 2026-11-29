"""Deterministic Windows GUI automation: real window filtering, focus, expanded hotkeys & Discord."""

from __future__ import annotations

import ctypes
import logging
import re
import subprocess
import time
from ctypes import wintypes
from difflib import SequenceMatcher
from typing import Any

import psutil

from jarvis_core.browser_tabs import control_browser_tab
from jarvis_core.input_driver import send_vk_chord, type_unicode_text
from jarvis_core.screen_actor import get_active_window_title
from jarvis_core.ui_inspector import get_monitor_index_for_point, score_ui_text_match

logger = logging.getLogger("jarvis.winauto")

_USER32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
_SW_RESTORE = 9
_VK: dict[str, int] = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24,
}
for _i in range(10):
    _VK[str(_i)] = 0x30 + _i
for _c in range(26):
    _VK[chr(97 + _c)] = 0x41 + _c
for _f in range(1, 13):
    _VK[f"f{_f}"] = 0x6F + _f

_APP_LAUNCH = {
    "discord": "Update.exe --processStart Discord.exe",
    "spotify": "spotify.exe",
    "chrome": "chrome.exe",
    "brave": "brave.exe",
    "msedge": "msedge.exe",
    "edge": "msedge.exe",
}
_IGNORED_PROCS = {"textinputhost.exe", "applicationframehost.exe", "discordsystemhelper.exe", "spotifylauncher.exe", "pythonw.exe", "python.exe"}


def _fold_tr(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().translate(str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")).lower())


def list_open_windows() -> list[dict[str, Any]]:
    if not _USER32:
        return []
    out: list[dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd: int, _lp: int) -> bool:
        if not _USER32.IsWindowVisible(hwnd):
            return True
        rect = wintypes.RECT()
        if not _USER32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        width, height = int(rect.right - rect.left), int(rect.bottom - rect.top)
        if width < 260 or height < 180:
            return True
        ln = int(_USER32.GetWindowTextLengthW(hwnd))
        if ln <= 0:
            return True
        buf = ctypes.create_unicode_buffer(ln + 1)
        _USER32.GetWindowTextW(hwnd, buf, ln + 1)
        pid = ctypes.c_ulong()
        _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            proc = psutil.Process(pid.value).name()
        except Exception as exc:
            logger.debug("Process name lookup skipped: %s", exc)
            proc = ""
        title = buf.value.strip()
        if title and proc.lower() not in _IGNORED_PROCS:
            mon = get_monitor_index_for_point(rect.left + width // 2, rect.top + height // 2)
            out.append({"hwnd": int(hwnd), "pid": int(pid.value), "process": proc, "title": title, "monitor": mon, "rect": (rect.left, rect.top, width, height)})
        return True

    _USER32.EnumWindows(_cb, 0)
    return out[:30]


def _bring_to_front(hwnd: int) -> None:
    if not _USER32:
        return
    if _USER32.IsIconic(hwnd):
        _USER32.ShowWindow(hwnd, _SW_RESTORE)
    send_vk_chord([0x12])
    _USER32.SetForegroundWindow(hwnd)
    try:
        from jarvis_core.live_tracker import live_tracker

        live_tracker.update_focused_window(int(hwnd))
    except Exception as exc:
        logger.debug("Live tracker focus update skipped: %s", exc)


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
    codes = [_VK[k.strip().lower()] for k in keys if k.strip().lower() in _VK]
    if not codes:
        return f"Bilinmeyen tuşlar: {keys}"
    send_vk_chord(codes)
    return "Tuş kombinasyonu gönderildi."


def paste_text(text: str, press_enter: bool = False) -> str:
    return type_unicode_text(text, press_enter=press_enter)


_CURRENT_CHAT_CUES = ("acik", "aktif", "active", "current", "open", "mevcut", "su an", "buraya", "bu kanal", "bu kisi", "secili")


def _is_current_chat_ref(rec: str) -> bool:
    folded = _fold_tr(rec)
    return (not folded) or any(cue in folded for cue in _CURRENT_CHAT_CUES)


def _discord_title_matches(rec: str, clean_title: str) -> bool:
    r_cmp = re.sub(r"[^a-z0-9]", "", _fold_tr(rec))
    t_cmp = re.sub(r"[^a-z0-9]", "", _fold_tr(clean_title))
    if not r_cmp or not t_cmp:
        return False
    if len(r_cmp) >= 5 and (r_cmp in t_cmp or t_cmp in r_cmp):
        return True
    return SequenceMatcher(None, r_cmp, t_cmp).ratio() >= 0.62


def _read_clean_discord_title() -> tuple[str, str]:
    raw = get_active_window_title()
    clean = re.sub(r"^\(\d+\)\s*", "", re.sub(r"\s*-\s*Discord.*$", "", raw, flags=re.IGNORECASE)).lstrip("@# ").strip()
    return raw, clean


def send_discord_message(recipient: str, message: str) -> str:
    rec, msg = recipient.strip(), message.strip()
    if not msg:
        return "Discord için mesaj metni gerekli."
    ok, info = focus_window("discord")
    if not ok:
        return info
    time.sleep(0.40)
    if _is_current_chat_ref(rec):
        _, clean_title = _read_clean_discord_title()
        type_unicode_text(msg, press_enter=True)
        return f"Discord'da açık olan '{clean_title or 'aktif'}' sohbetine '{msg}' mesajı gönderildi."

    r_cmp = re.sub(r"[^a-z0-9]", "", _fold_tr(rec))
    queries = [rec] + ([r_cmp[:3]] if len(r_cmp) >= 3 else [])
    new_title, clean_title, matched = "", "", False
    for q_try in queries:
        send_vk_chord([0x1B])
        time.sleep(0.08)
        send_vk_chord([0x11, 0x4B])
        time.sleep(0.42)
        type_unicode_text(q_try, press_enter=False)
        time.sleep(0.55)
        send_vk_chord([0x0D])
        time.sleep(0.55)
        new_title, clean_title = _read_clean_discord_title()
        if _discord_title_matches(rec, clean_title) or score_ui_text_match(rec, clean_title) >= 0.58:
            matched = True
            break
    if not matched:
        send_vk_chord([0x1B])
        return f"Discord'da '{rec}' adında bir kişi/kanal doğrulanamadı (açık pencere: '{new_title}'); yanlış yere gitmemesi için mesaj gönderilmedi."
    type_unicode_text(msg, press_enter=True)
    return f"Discord'da '{clean_title}' sohbetine '{msg}' mesajı gönderildi."


__all__ = ["list_open_windows", "focus_window", "press_hotkey", "paste_text", "send_discord_message", "control_browser_tab"]
