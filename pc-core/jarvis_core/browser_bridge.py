"""Local browser WebSocket bridge (/ws/browser) with GSMTC + slider fallback for universal web/video control."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

from fastapi import WebSocket

from jarvis_core.browser_tabs import control_browser_tab
from jarvis_core.input_driver import send_vk_chord
from jarvis_core.media_session import control_media, get_active_media_sessions
from jarvis_core.screen_actor import perform_screen_action
from jarvis_core.ui_inspector import inspect_window_elements

logger = logging.getLogger("jarvis.browser_bridge")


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
        if ftype == "browser_tabs" and isinstance(data.get("tabs"), list):
            self._tabs = [t for t in data["tabs"] if isinstance(t, dict)][:30]
        elif ftype == "browser_rpc_result":
            rid = str(data.get("request_id", ""))
            fut = self._pending.pop(rid, None)
            if fut and not fut.done():
                fut.set_result(data)

    async def call_rpc(
        self,
        action: str,
        tab_query: str = "",
        seconds: float | None = None,
        rate: float | None = None,
        target_text: str = "",
        timeout: float = 3.0,
    ) -> tuple[bool, str]:
        if self._socket is None:
            return False, "Tarayıcı eklenti köprüsü bağlı değil."
        rid = uuid.uuid4().hex[:12]
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[rid] = fut
        try:
            await self._socket.send_text(json.dumps({
                "type": "browser_rpc",
                "request_id": rid,
                "action": action,
                "tab_query": tab_query,
                "seconds": seconds,
                "rate": rate,
                "target_text": target_text,
            }))
            res = await asyncio.wait_for(fut, timeout=timeout)
            return bool(res.get("ok")), str(res.get("message") or "")
        except (asyncio.TimeoutError, Exception) as exc:
            self._pending.pop(rid, None)
            return False, f"Tarayıcı RPC hatası: {exc}"


browser_bridge = BrowserBridgeHub()


def _try_slider_seek(seconds: float) -> tuple[bool, str]:
    elements = inspect_window_elements(max_items=50, time_budget=0.35)
    sessions = get_active_media_sessions()
    dur = next((s["duration_sec"] for s in sessions if s.get("duration_sec", 0) > 0), 0.0)
    sliders = [el for el in elements if el.get("role") == "Slider" and el["rect"][2] >= 180]
    if sliders and dur > 0:
        sl = max(sliders, key=lambda s: s["rect"][2])
        left, _, width, _ = sl["rect"]
        ratio = max(0.01, min(0.99, float(seconds) / float(dur)))
        px = int(left + round(width * ratio))
        py = int(sl["y"])
        ok, _ = perform_screen_action("click", px, py, context_text="YouTube video slider")
        if ok:
            mm, ss = divmod(int(seconds), 60)
            return True, f"Video çubuğu {mm}:{ss:02d} konumuna tıklandı."
    if dur > 0:
        digit_idx = max(0, min(9, int(round((float(seconds) / float(dur)) * 10))))
        send_vk_chord([0x30 + digit_idx])
        return True, f"Video yaklaşık %{digit_idx * 10} konumuna alındı."
    return False, "Video süresi belirlenemediği için tarayıcıda konum sarılamadı."


async def execute_browser_action(
    action: str,
    tab_query: str = "",
    seconds: float | None = None,
    rate: float | None = None,
    target_text: str = "",
) -> tuple[bool, str]:
    act = action.strip().lower()
    if browser_bridge.is_connected():
        ok, msg = await browser_bridge.call_rpc(act, tab_query=tab_query, seconds=seconds, rate=rate, target_text=target_text)
        if ok:
            return True, msg

    if act == "seek_video" and seconds is not None:
        ok, msg = control_media("seek_to", seconds=seconds, app_hint="chrome|brave|edge|firefox|opera")
        if ok:
            return True, msg
        if tab_query:
            control_browser_tab(tab_query, "switch", return_to_previous=False)
            time.sleep(0.25)
        return _try_slider_seek(float(seconds))

    if act in ("pause_video", "play_video", "toggle_video"):
        if not tab_query:
            ok, msg = control_media("pause" if act == "pause_video" else "play", app_hint="chrome|brave|edge|firefox")
            if ok:
                return True, msg
        return True, control_browser_tab(tab_query, act, return_to_previous=False)

    if act in ("switch_tab", "switch", "close_tab", "mute_tab"):
        mapped = "switch" if act == "switch_tab" else act
        return True, control_browser_tab(tab_query, mapped, return_to_previous=False)

    if act == "set_rate":
        return False, "Oynatma hızı değişimi için Chrome/Brave/Edge'e `pc-core/browser-bridge` eklentisini yükleyin."

    return False, f"Tarayıcı eylemi için sayfa/eklenti köprüsü gerekli ({act})."
