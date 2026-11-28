"""Safe Windows mouse cursor & click automation for on-screen elements."""

from __future__ import annotations

import ctypes
import re
import time

_USER32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
_BLOCKED_CLICK_KEYWORDS = (
    "format",
    "system32",
    "banka",
    "kredi kart",
    "sifre",
    "odeme",
    "satin al",
)


def _fold_tr(text: str) -> str:
    tr_map = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
    return re.sub(r"\s+", " ", text.strip().translate(tr_map).lower())


def get_active_window_title() -> str:
    if not _USER32:
        return ""
    try:
        hwnd = _USER32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = ctypes.c_ulong()
        _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            import psutil
            pname = psutil.Process(pid.value).name().lower() if pid.value else ""
            if pname in ("pythonw.exe", "python.exe"):
                from jarvis_core.live_tracker import live_tracker
                return live_tracker.last_user_window_title()
        except Exception:
            pname = ""
        length = int(_USER32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        _USER32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except Exception:
        return ""


def is_click_safe(context_text: str) -> bool:
    folded = _fold_tr(context_text)
    return not any(kw in folded for kw in _BLOCKED_CLICK_KEYWORDS)


def perform_screen_action(action: str, x: int, y: int, context_text: str = "") -> tuple[bool, str]:
    act = action.strip().lower()
    if act not in ("click", "double_click"):
        return False, ""
    if not is_click_safe(f"{context_text} {get_active_window_title()}"):
        return False, "Güvenlik nedeniyle hassas pencerede otomatik tıklama engellendi."
    if not _USER32:
        return False, "Windows fare kontrolü kullanılamıyor."
    try:
        _USER32.SetCursorPos(int(x), int(y))
        time.sleep(0.04)
        _USER32.mouse_event(0x0002, 0, 0, 0, 0)
        _USER32.mouse_event(0x0004, 0, 0, 0, 0)
        if act == "double_click":
            time.sleep(0.07)
            _USER32.mouse_event(0x0002, 0, 0, 0, 0)
            _USER32.mouse_event(0x0004, 0, 0, 0, 0)
        return True, "Ekranda ilgili öğeye tıkladım."
    except Exception as exc:
        return False, f"Tıklama hatası: {exc}"
