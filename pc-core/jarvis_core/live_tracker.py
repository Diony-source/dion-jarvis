"""Continuous zero-token PC monitor: cursor, hovered window, recent apps, speech-start snapshot & tabs."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from collections import deque
from ctypes import wintypes
from typing import Any

import psutil

from jarvis_core.browser_tabs import list_open_browser_tabs
from jarvis_core.screen_vision import get_cursor_position
from jarvis_core.ui_inspector import get_monitor_index_for_point

logger = logging.getLogger("jarvis.tracker")

_USER32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
_OWN_PROCS = {"pythonw.exe", "python.exe", "textinputhost.exe", "applicationframehost.exe", "shellexperiencehost.exe"}
_GA_ROOT = 2


def _read_window_meta(hwnd: int) -> dict[str, Any] | None:
    if not _USER32 or not hwnd:
        return None
    try:
        ln = int(_USER32.GetWindowTextLengthW(hwnd))
        title = ""
        if ln > 0:
            buf = ctypes.create_unicode_buffer(ln + 1)
            _USER32.GetWindowTextW(hwnd, buf, ln + 1)
            title = buf.value.strip()
        pid = ctypes.c_ulong()
        _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc = psutil.Process(pid.value).name() if pid.value else ""
        rect = wintypes.RECT()
        _USER32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        mon = get_monitor_index_for_point(rect.left + w // 2, rect.top + h // 2)
        return {"hwnd": int(hwnd), "process": proc, "title": title, "monitor": mon, "rect": (rect.left, rect.top, w, h)}
    except Exception as exc:
        logger.debug("Read window meta skipped: %s", exc)
        return None


def _hovered_window_at(cx: int, cy: int) -> dict[str, Any] | None:
    if not _USER32:
        return None
    try:
        pt = wintypes.POINT(int(cx), int(cy))
        hwnd = _USER32.WindowFromPoint(pt)
        if not hwnd:
            return None
        root = _USER32.GetAncestor(hwnd, _GA_ROOT) or hwnd
        return _read_window_meta(int(root))
    except Exception as exc:
        logger.debug("Hovered window lookup skipped: %s", exc)
        return None


class LiveDesktopTracker:
    """Tracks cursor, hovered window, recent foreground apps, and browser tabs in the background."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cursor: tuple[int, int] = (0, 0)
        self._hovered: dict[str, Any] | None = None
        self._last_user_win: dict[str, Any] | None = None
        self._recent_wins: deque[dict[str, Any]] = deque(maxlen=6)
        self._tabs: list[str] = []
        self._speech_snap: dict[str, Any] | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        tick = 0
        while not self._stop.is_set():
            try:
                cx, cy = get_cursor_position()
                hov = _hovered_window_at(cx, cy)
                fg_hwnd = int(_USER32.GetForegroundWindow()) if _USER32 else 0
                fg = _read_window_meta(fg_hwnd) if fg_hwnd else None
                tabs: list[str] | None = None
                if tick % 4 == 0:
                    tabs = list_open_browser_tabs()
                with self._lock:
                    self._cursor = (cx, cy)
                    if hov and hov.get("process", "").lower() not in _OWN_PROCS and hov.get("title"):
                        self._hovered = hov
                    if fg and fg.get("process", "").lower() not in _OWN_PROCS and fg.get("title"):
                        self._last_user_win = fg
                        if not self._recent_wins or self._recent_wins[0].get("title") != fg.get("title"):
                            self._recent_wins.appendleft(fg)
                    if tabs is not None:
                        self._tabs = tabs
            except Exception as exc:
                logger.debug("Tracker tick skipped: %s", exc)
            tick += 1
            self._stop.wait(0.9)

    def mark_speech_start(self) -> None:
        cx, cy = get_cursor_position()
        hov = _hovered_window_at(cx, cy)
        with self._lock:
            self._cursor = (cx, cy)
            if hov and hov.get("process", "").lower() not in _OWN_PROCS:
                self._hovered = hov
            self._speech_snap = {
                "cursor": (cx, cy),
                "hovered": dict(self._hovered) if self._hovered else None,
                "last_user_win": dict(self._last_user_win) if self._last_user_win else None,
                "ts": time.time(),
            }

    def last_user_window_title(self) -> str:
        with self._lock:
            if self._speech_snap and self._speech_snap.get("last_user_win"):
                return str(self._speech_snap["last_user_win"].get("title", ""))
            return str((self._last_user_win or {}).get("title", ""))

    def last_user_window_hwnd(self) -> int | None:
        with self._lock:
            snap_win = (self._speech_snap or {}).get("last_user_win") or self._last_user_win
            return int(snap_win["hwnd"]) if snap_win and snap_win.get("hwnd") else None

    def update_focused_window(self, hwnd: int) -> None:
        meta = _read_window_meta(int(hwnd))
        if not meta or meta.get("process", "").lower() in _OWN_PROCS:
            return
        with self._lock:
            self._last_user_win = meta
            if self._speech_snap is not None:
                self._speech_snap["last_user_win"] = dict(meta)
            if not self._recent_wins or self._recent_wins[0].get("hwnd") != meta.get("hwnd"):
                self._recent_wins.appendleft(meta)

    def resolve_active_user_hwnd(self) -> int | None:
        if _USER32:
            try:
                fg_hwnd = int(_USER32.GetForegroundWindow())
                meta = _read_window_meta(fg_hwnd) if fg_hwnd else None
                if meta and meta.get("process", "").lower() not in _OWN_PROCS and meta.get("title"):
                    return fg_hwnd
            except Exception as exc:
                logger.debug("Live foreground hwnd lookup skipped: %s", exc)
        return self.last_user_window_hwnd()

    def resolve_target_hwnd(self, step_idx: int, transcript: str, wins: list[dict[str, Any]]) -> int | None:
        if step_idx == 0:
            low = transcript.lower()
            for hint in ("spotify", "discord", "brave", "chrome", "edge"):
                if hint in low:
                    m = next((w for w in wins if hint in w.get("process", "").lower() or hint in w.get("title", "").lower()), None)
                    if m and m.get("hwnd"):
                        self.update_focused_window(int(m["hwnd"]))
                        return int(m["hwnd"])
        return self.resolve_active_user_hwnd()

    def get_tabs(self) -> list[str]:
        with self._lock:
            return list(self._tabs) if self._tabs else list_open_browser_tabs()

    def build_telemetry_block(self, phone_connected: bool, devices: list[str], mon_map: dict[int, Any] | None = None) -> str:
        with self._lock:
            snap = self._speech_snap if (self._speech_snap and (time.time() - self._speech_snap["ts"]) < 25.0) else None
            cx, cy = snap["cursor"] if snap else self._cursor
            hov = (snap or {}).get("hovered") or self._hovered
            fg = (snap or {}).get("last_user_win") or self._last_user_win
            recent = [f"{w.get('process', '')}: {str(w.get('title', ''))[:32]}" for w in list(self._recent_wins)[:4]]

        norm_str = f"px=({cx},{cy})"
        mon_num = get_monitor_index_for_point(cx, cy)
        if mon_map:
            for idx, r in mon_map.items():
                if r and r.left <= cx < r.left + r.width and r.top <= cy < r.top + r.height:
                    nx = int(round((cx - r.left) * 1000 / max(1, r.width)))
                    ny = int(round((cy - r.top) * 1000 / max(1, r.height)))
                    mon_num = idx
                    norm_str = f"Ekran {idx} MOUSE[{nx},{ny}]"
                    break

        hov_str = f"{hov.get('process', '')}: {str(hov.get('title', ''))[:40]}" if hov else "-"
        fg_str = f"{fg.get('process', '')}: {str(fg.get('title', ''))[:40]}" if fg else "-"
        lines: list[str] = []
        if phone_connected:
            lines.append(f"Telefon Köprüsü: BAĞLI ({', '.join(devices) or 'aktif'})")
        lines.append(f"Canlı Fare & Odak: {norm_str} | İmlecin Üstündeki Pencere: {hov_str} | Kullanıcı Son Odağı (Ekran {mon_num}): {fg_str}")
        if recent:
            lines.append("Son Kullanılan Pencereler: " + " -> ".join(recent))
        return "\n".join(lines)


live_tracker = LiveDesktopTracker()
