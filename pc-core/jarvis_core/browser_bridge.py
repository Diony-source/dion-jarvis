"""Local browser WebSocket bridge (/ws/browser) with smart GSMTC & active-window video playback."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

from fastapi import WebSocket

from jarvis_core.browser_tabs import control_browser_tab, list_open_browser_tabs
from jarvis_core.input_driver import send_vk_chord
from jarvis_core.media_session import control_media, get_active_media_sessions
from jarvis_core.screen_actor import perform_screen_action
from jarvis_core.ui_inspector import inspect_window_elements

logger = logging.getLogger("jarvis.browser_bridge")
_GENERIC_VIDEO_QUERIES = {"", "youtube", "youtube shorts", "shorts", "video", "reels", "google", "tarayici"}


class BrowserBridgeHub:
    """Manages local browser extension WebSocket connections and live DOM/video RPC."""

    def __init__(self) -> None:
        self._socket: WebSocket | None = None
        self._tabs: list[dict[str, Any]] = []
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}

    def is_connected(self) -> bool:
        return self._socket is not None

    def get_tabs(self) -> list[dict[str, Any]]:
        return list(self._tabs)

    async def register(self, ws: WebSocket) -> None:
        self._socket = ws
        logger.info("Browser bridge extension connected.")

    def unregister(self, ws: WebSocket) -> None:
        if self._socket is ws:
            self._socket = None
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_result({"ok": False, "message": "Tarayıcı bağlantısı kapandı."})
        self._pending.clear()

    def handle_frame(self, raw: str) -> None:
        try:
            data = json.loads(raw)
        except ValueError:
            return
        ftype = str(data.get("type", ""))
        if ftype == "ping":
            return
        if ftype == "browser_tabs" and isinstance(data.get("tabs"), list):
            self._tabs = [t for t in data["tabs"] if isinstance(t, dict)][:30]
        elif ftype == "browser_rpc_result":
            rid = str(data.get("request_id", ""))
            fut = self._pending.pop(rid, None)
            if fut and not fut.done():
                fut.set_result(data)

    async def call_rpc_raw(self, payload: dict[str, Any], timeout: float = 6.0) -> dict[str, Any]:
        if self._socket is None:
            return {"ok": False, "message": "Tarayıcı eklenti köprüsü bağlı değil."}
        rid = uuid.uuid4().hex[:12]
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[rid] = fut
        try:
            await self._socket.send_text(json.dumps({"type": "browser_rpc", "request_id": rid, **payload}))
            return await asyncio.wait_for(fut, timeout=timeout)
        except (asyncio.TimeoutError, Exception) as exc:
            self._pending.pop(rid, None)
            return {"ok": False, "message": f"Tarayıcı RPC hatası: {exc}"}

    async def call_rpc(
        self, action: str, tab_query: str = "", seconds: float | None = None,
        rate: float | None = None, target_text: str = "", timeout: float = 5.0, **extra: Any,
    ) -> tuple[bool, str]:
        res = await self.call_rpc_raw({"action": action, "tab_query": tab_query, "seconds": seconds, "rate": rate, "target_text": target_text, **extra}, timeout=timeout)
        return bool(res.get("ok")), str(res.get("message") or "")


browser_bridge = BrowserBridgeHub()


def _try_slider_seek(seconds: float) -> tuple[bool, str]:
    elements = inspect_window_elements(max_items=55, time_budget=0.35)
    sessions = get_active_media_sessions()
    dur = next((s["duration_sec"] for s in sessions if s.get("duration_sec", 0) > 0), 0.0)
    sliders = [el for el in elements if el.get("role") == "Slider" and el["rect"][2] >= 180]
    if sliders and dur > 0:
        sl = max(sliders, key=lambda s: s["rect"][2])
        left, _, width, _ = sl["rect"]
        px = int(left + round(width * max(0.01, min(0.99, float(seconds) / float(dur)))))
        ok, _ = perform_screen_action("click", px, int(sl["y"]), context_text="YouTube video slider")
        if ok:
            mm, ss = divmod(int(seconds), 60)
            return True, f"Video çubuğu {mm}:{ss:02d} konumuna tıklandı."
    if dur > 0:
        digit_idx = max(0, min(9, int(round((float(seconds) / float(dur)) * 10))))
        send_vk_chord([0x30 + digit_idx])
        return True, f"Video yaklaşık %{digit_idx * 10} konumuna alındı."
    return False, "Video süresi belirlenemediği için tarayıcıda konum sarılamadı."


def _focus_active_browser_and_toggle_video() -> tuple[bool, str]:
    from jarvis_core.win_automation import _bring_to_front, list_open_windows

    browsers = ("brave.exe", "chrome.exe", "msedge.exe", "opera.exe", "vivaldi.exe", "firefox.exe")
    bwin = next((w for w in list_open_windows() if w["process"].lower() in browsers), None)
    if not bwin:
        return False, "Açık tarayıcı penceresi bulunamadı."
    _bring_to_front(bwin["hwnd"])
    time.sleep(0.22)
    send_vk_chord([0x4B])  # 'K' toggles HTML5 YouTube/Shorts playback without opening Ctrl+Shift+A
    return True, f"'{bwin['title'][:45]}' penceresinde video kontrol edildi."


def _has_playing_browser_session() -> bool:
    return any(
        any(b in str(s.get("app", "")).lower() for b in ("brave", "chrome", "edge", "firefox", "opera"))
        and str(s.get("status", "")).lower() == "playing"
        for s in get_active_media_sessions()
    )


async def execute_browser_action(
    action: str, tab_query: str = "", seconds: float | None = None,
    rate: float | None = None, target_text: str = "", volume_percent: int | None = None,
) -> tuple[bool, str]:
    act = action.strip().lower()
    if browser_bridge.is_connected():
        eff_query = tab_query
        if act == "seek_video" and seconds is not None and not eff_query.strip() and float(seconds) > 65.0:
            if any("youtube.com/watch" in str(t.get("url", "")) for t in browser_bridge.get_tabs()):
                eff_query = "youtube.com/watch"
        ok, msg = await browser_bridge.call_rpc(
            act, tab_query=eff_query, seconds=seconds, rate=rate, target_text=target_text, volume_percent=volume_percent,
        )
        if ok:
            return True, msg
        if act == "seek_video" and "uzunluğunda olduğu için" in msg:
            return False, msg
        if act == "pause_video" and not _has_playing_browser_session():
            return False, msg

    if act == "seek_video" and seconds is not None:
        if tab_query:
            control_browser_tab(tab_query, "switch", return_to_previous=False)
            time.sleep(0.28)
        ok, msg = control_media("seek_to", seconds=seconds, app_hint="chrome|brave|edge|firefox|opera")
        if ok:
            return True, msg
        return _try_slider_seek(float(seconds))

    if act in ("pause_video", "play_video", "toggle_video"):
        q_low = tab_query.strip().lower()
        sessions = get_active_media_sessions()
        browser_sess = next((s for s in sessions if any(b in s.get("app", "").lower() for b in ("brave", "chrome", "edge", "firefox", "opera"))), None)
        if browser_sess:
            st = browser_sess.get("status", "")
            if (act == "play_video" and st == "paused") or (act == "pause_video" and st == "playing"):
                ok, msg = control_media("play" if act == "play_video" else "pause", app_hint="brave|chrome|edge|firefox|opera")
                if ok and (act != "pause_video" or (time.sleep(0.25) is None and not _has_playing_browser_session())):
                    return True, msg
        if act == "pause_video" and not _has_playing_browser_session():
            return False, "Tarayıcıda şu an oynatılan aktif bir video bulunamadı."
        if q_low in _GENERIC_VIDEO_QUERIES or not any(q_low in t.lower() for t in list_open_browser_tabs()):
            ok, msg = _focus_active_browser_and_toggle_video()
            if ok and act == "pause_video":
                time.sleep(0.25)
                if _has_playing_browser_session():
                    return False, "Tarayıcıdaki video duraklatılamadı."
            return ok, msg
        return True, control_browser_tab(tab_query, act, return_to_previous=False)

    if act in ("switch_tab", "switch", "close_tab", "mute_tab"):
        mapped = "switch" if act == "switch_tab" else act
        return True, control_browser_tab(tab_query, mapped, return_to_previous=False)

    if act in ("set_rate", "set_volume"):
        return False, "Bu eylem için Brave/Chrome eklentisinin bağlı olması gerekiyor."
    return False, f"Tarayıcı eylemi için sayfa/eklenti köprüsü gerekli ({act})."
