"""Background conditional watcher service for 'after video ends' & delayed autonomous actions."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any, Callable

from jarvis_core.browser_bridge import browser_bridge, execute_browser_action
from jarvis_core.media_session import control_media, get_active_media_sessions
from jarvis_core.screen_actor import perform_screen_action
from jarvis_core.screen_vision import capture_cursor_monitor
from jarvis_core.win_automation import press_hotkey

logger = logging.getLogger("jarvis.watcher")


def _execute_followup(then_step: dict[str, Any]) -> str:
    tool = str(then_step.get("tool", "scroll_screen")).strip().lower()
    if tool == "scroll_screen":
        _, rect = capture_cursor_monitor(max_width=640)
        if rect:
            px, py = rect.map_normalized_point(float(then_step.get("x_norm", 500)), float(then_step.get("y_norm", 500)))
        else:
            px, py = 600, 450
        amt = abs(int(then_step.get("amount", 480) or 480))
        delta = amt if str(then_step.get("direction", "down")).lower() == "up" else -amt
        _, msg = perform_screen_action("scroll", px, py, context_text="Watcher follow-up", scroll_delta=delta)
        return msg
    if tool == "press_hotkey":
        return press_hotkey([str(k) for k in (then_step.get("keys") or ["down"])])
    if tool == "media_control":
        sec = then_step.get("seconds")
        _, msg = control_media(str(then_step.get("action", "next")), seconds=(float(sec) if sec is not None else None))
        return msg
    return f"Beklenen görev tetiklendi ({tool})."


def detect_media_ended_sample(
    baseline_title: str,
    baseline_dur: float,
    max_seen_pos: float,
    session: dict[str, Any] | None,
) -> tuple[bool, float, str]:
    """Pure decision helper for media end / Shorts-Reels loop wraparound detection."""
    if session is None:
        return True, max_seen_pos, "Medya oturumu kapandı."
    cur_title = str(session.get("title", "") or "")
    cur_pos = float(session.get("position_sec", 0.0) or 0.0)
    cur_dur = float(session.get("duration_sec", 0.0) or 0.0)
    cur_status = str(session.get("status", "") or "").lower()

    if baseline_title and cur_title and cur_title != baseline_title:
        return True, cur_pos, "Sonraki medyaya geçildi."
    new_max = max(max_seen_pos, cur_pos)
    eff_dur = cur_dur if cur_dur > 0 else baseline_dur
    if eff_dur > 3.0 and cur_pos >= (eff_dur - 1.2):
        return True, new_max, "Video sonuna ulaştı."
    if max_seen_pos >= max(4.0, eff_dur * 0.7 if eff_dur > 0 else 4.0) and cur_pos < (max_seen_pos - 3.0):
        return True, new_max, "Video başa sardı (bitti)."
    if cur_status in ("stopped", "closed"):
        return True, new_max, f"Medya durdu ({cur_status})."
    return False, new_max, ""


def should_advance_dom_video(cur_title: str, next_title: str, pos: float, dur: float, max_pos: float) -> tuple[bool, float, str]:
    """Pure decision helper for repeating end-of-Short/video DOM tracking."""
    if next_title and cur_title and next_title != cur_title:
        return False, pos, next_title
    updated_title = next_title or cur_title
    if dur < 2.0:
        return False, max(max_pos, pos), updated_title
    new_max = max(max_pos, pos)
    if pos >= (dur - 0.8) or (new_max >= max(3.0, dur * 0.72) and pos <= 1.2):
        return True, 0.0, ""
    return False, new_max, updated_title


class WatcherService:
    """Runs one active non-blocking background condition watcher at a time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_notify: Callable[[str], None] | None = None

    def set_notifier(self, fn: Callable[[str], None] | None) -> None:
        self._on_notify = fn

    def cancel_watch(self) -> str:
        with self._lock:
            self._cancel.set()
            alive = bool(self._thread and self._thread.is_alive())
        return "Bekleyen zamanlı görev iptal edildi." if alive else "Aktif bekleyen görev yok."

    def schedule_watch(
        self,
        condition: str,
        wait_seconds: float,
        then_step: dict[str, Any],
        on_notify: Callable[[str], None] | None = None,
    ) -> str:
        with self._lock:
            self._cancel.set()
            cancel_ev = threading.Event()
            self._cancel = cancel_ev
            notify_fn = on_notify or self._on_notify

            def _runner() -> None:
                cond = condition.strip().lower()
                if cond == "delay_seconds":
                    secs = max(1.0, min(600.0, float(wait_seconds or 5.0)))
                    if cancel_ev.wait(secs):
                        return
                    res_msg = _execute_followup(then_step)
                    if notify_fn:
                        notify_fn(f"Zamanlı görev tamamlandı: {res_msg}")
                    return

                sessions = get_active_media_sessions()
                base = next((s for s in sessions if s.get("status") == "playing"), sessions[0] if sessions else None)
                base_title = str((base or {}).get("title", "") or "")
                base_dur = float((base or {}).get("duration_sec", 0.0) or 0.0)
                max_pos = float((base or {}).get("position_sec", 0.0) or 0.0)

                if not base or base_dur <= 0:
                    fallback_wait = max(3.0, min(120.0, float(wait_seconds or 15.0)))
                    if cancel_ev.wait(fallback_wait):
                        return
                    res_msg = _execute_followup(then_step)
                    if notify_fn:
                        notify_fn(f"Video bekleme tamamlandı: {res_msg}")
                    return

                deadline = time.monotonic() + 600.0
                while time.monotonic() < deadline and not cancel_ev.is_set():
                    if cancel_ev.wait(0.8):
                        return
                    cur_list = get_active_media_sessions()
                    cur = next((s for s in cur_list if s.get("app") == base.get("app")), cur_list[0] if cur_list else None)
                    ended, max_pos, reason = detect_media_ended_sample(base_title, base_dur, max_pos, cur)
                    if ended:
                        res_msg = _execute_followup(then_step)
                        if notify_fn:
                            notify_fn(f"{reason} {res_msg}")
                        return

            self._thread = threading.Thread(target=_runner, daemon=True)
            self._thread.start()
        if condition.strip().lower() == "delay_seconds":
            return f"Tamam, {int(max(1.0, wait_seconds))} saniye sonra işlemi otomatik yapacağım."
        return "Tamam, video biter bitmez sonraki adıma geçeceğim."

    def start_video_end_scroll_loop(self, direction: str = "down", loop: asyncio.AbstractEventLoop | None = None) -> str:
        """Advance to the next Short/Reel strictly each time the active video reaches its end."""
        with self._lock:
            self._cancel.set()
            cancel_ev = threading.Event()
            self._cancel = cancel_ev
            dir_low = direction.strip().lower()

            def _video_end_runner() -> None:
                cur_title, max_pos, base_dur, cooldown_until = "", 0.0, 0.0, 0.0
                deadline = time.monotonic() + 1800.0
                while time.monotonic() < deadline and not cancel_ev.is_set():
                    if cancel_ev.wait(0.5):
                        return
                    if time.monotonic() < cooldown_until:
                        continue
                    if loop is not None and browser_bridge.is_connected():
                        try:
                            dom = asyncio.run_coroutine_threadsafe(
                                browser_bridge.call_rpc_raw({"action": "inspect_dom", "tab_query": "youtube"}, timeout=1.5),
                                loop,
                            ).result(timeout=1.8)
                            vid = dom.get("video") if isinstance(dom, dict) else None
                            ptitle = str(((dom or {}).get("page") or {}).get("title") or "")
                            if isinstance(vid, dict) and float(vid.get("duration") or 0) >= 2.0:
                                advance, max_pos, cur_title = should_advance_dom_video(
                                    cur_title, ptitle, float(vid.get("currentTime") or 0), float(vid.get("duration") or 0), max_pos,
                                )
                                if advance:
                                    act = "next_short" if dir_low != "up" else "dom_scroll"
                                    asyncio.run_coroutine_threadsafe(
                                        execute_browser_action(act, tab_query="youtube"), loop,
                                    ).result(timeout=2.2)
                                    cooldown_until = time.monotonic() + 2.2
                                continue
                        except Exception as exc:
                            logger.debug("DOM video-end probe skipped: %s", exc)
                    sess_list = get_active_media_sessions()
                    sess = next((s for s in sess_list if s.get("status") == "playing"), None)
                    if not sess:
                        continue
                    ended, max_pos, _ = detect_media_ended_sample(cur_title, base_dur, max_pos, sess)
                    if not cur_title:
                        cur_title = str(sess.get("title") or "")
                        base_dur = float(sess.get("duration_sec") or 0.0)
                    if ended:
                        press_hotkey(["up" if dir_low == "up" else "down"])
                        cur_title, max_pos, base_dur = "", 0.0, 0.0
                        cooldown_until = time.monotonic() + 2.2

            self._thread = threading.Thread(target=_video_end_runner, daemon=True)
            self._thread.start()
        return "Tamam, her Shorts veya video bittikçe otomatik sonrakine geçeceğim; durdurmak için 'Kaydırmayı durdur' veya 'Dur' demen yeterli."

    def start_continuous_scroll(self, direction: str = "down") -> str:
        with self._lock:
            self._cancel.set()
            cancel_ev = threading.Event()
            self._cancel = cancel_ev

            def _scroll_loop() -> None:
                _, rect = capture_cursor_monitor(max_width=640)
                px, py = (rect.map_normalized_point(500, 500) if rect else (960, 540))
                delta = 150 if direction.strip().lower() == "up" else -150
                deadline = time.monotonic() + 180.0
                while time.monotonic() < deadline and not cancel_ev.is_set():
                    perform_screen_action("scroll", px, py, context_text="Auto scroll", scroll_delta=delta)
                    if cancel_ev.wait(0.85):
                        return

            self._thread = threading.Thread(target=_scroll_loop, daemon=True)
            self._thread.start()
        return "Yavaş kaydırma başlatıldı; durdurmak için 'Dur' demen yeterli."


watcher_service = WatcherService()
