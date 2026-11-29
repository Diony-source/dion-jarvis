"""Safe Windows mouse cursor & full action driver: click, double, right, hover, scroll & drag."""

from __future__ import annotations

import ctypes
import logging
import re
import time

logger = logging.getLogger("jarvis.screen_actor")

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
        except Exception as exc:
            logger.debug("Foreground process lookup skipped: %s", exc)
        length = int(_USER32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        _USER32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except Exception as exc:
        logger.debug("Active window title read skipped: %s", exc)
        return ""


def is_click_safe(context_text: str) -> bool:
    folded = _fold_tr(context_text)
    return not any(kw in folded for kw in _BLOCKED_CLICK_KEYWORDS)


def perform_screen_action(
    action: str,
    x: int,
    y: int,
    context_text: str = "",
    end_x: int | None = None,
    end_y: int | None = None,
    scroll_delta: int = -360,
) -> tuple[bool, str]:
    act = action.strip().lower()
    supported = ("click", "double_click", "right_click", "hover", "scroll", "drag")
    if act not in supported:
        return False, ""
    if not is_click_safe(f"{context_text} {get_active_window_title()}"):
        return False, "Güvenlik nedeniyle hassas pencerede otomatik fare işlemi engellendi."
    if not _USER32:
        return False, "Windows fare kontrolü kullanılamıyor."
    try:
        ix, iy = int(x), int(y)
        _USER32.SetCursorPos(ix, iy)
        time.sleep(0.04)
        if act == "hover":
            return True, "İmleç ilgili öğenin üzerine getirildi."
        if act == "scroll":
            _USER32.mouse_event(0x0800, 0, 0, int(scroll_delta) & 0xFFFFFFFF, 0)
            return True, "Ekran kaydırıldı."
        if act == "right_click":
            _USER32.mouse_event(0x0008, 0, 0, 0, 0)
            _USER32.mouse_event(0x0010, 0, 0, 0, 0)
            return True, "Ekranda sağ tıklandı."
        if act == "drag":
            tx = int(end_x if end_x is not None else ix)
            ty = int(end_y if end_y is not None else iy)
            _USER32.mouse_event(0x0002, 0, 0, 0, 0)
            for step in range(1, 9):
                nx = int(round(ix + (tx - ix) * (step / 8.0)))
                ny = int(round(iy + (ty - iy) * (step / 8.0)))
                _USER32.SetCursorPos(nx, ny)
                time.sleep(0.015)
            _USER32.mouse_event(0x0004, 0, 0, 0, 0)
            return True, "Sürükleme işlemi tamamlandı."
        _USER32.mouse_event(0x0002, 0, 0, 0, 0)
        _USER32.mouse_event(0x0004, 0, 0, 0, 0)
        if act == "double_click":
            time.sleep(0.07)
            _USER32.mouse_event(0x0002, 0, 0, 0, 0)
            _USER32.mouse_event(0x0004, 0, 0, 0, 0)
        return True, "Ekranda ilgili öğeye tıklandı."
    except Exception as exc:
        return False, f"Fare işlem hatası: {exc}"
