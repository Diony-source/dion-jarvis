"""Executes multimodal voice/screen turns with multi-tool dispatch, clicks, and memory."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.screen_actor import get_active_window_title, perform_screen_action
from jarvis_core.screen_vision import MonitorRect, capture_cursor_monitor


def run_voice_turn(
    wav_bytes: bytes | None,
    prefilled_text: str,
    config_store: ConfigStore,
    memory_db: MemoryDb,
    gemini: GeminiService,
    on_route_command: Callable[[str, str], Awaitable[dict[str, Any]]],
    loop: asyncio.AbstractEventLoop | None,
) -> dict[str, Any]:
    cfg = config_store.config
    shot_jpeg: bytes | None = None
    mon_rect: MonitorRect | None = None
    if cfg.screen_vision_enabled:
        shot_jpeg, mon_rect = capture_cursor_monitor()
    active_win = get_active_window_title()

    try:
        if prefilled_text.strip():
            res = asyncio.run(gemini.ask_structured(cfg.gemini_api_key, cfg.user_name, prefilled_text.strip(), screenshot_jpeg=shot_jpeg, active_window=active_win))
            res["transcript"] = prefilled_text.strip()
        else:
            res = asyncio.run(gemini.ask_multimodal_voice(cfg.gemini_api_key, cfg.user_name, wav_bytes or b"", screenshot_jpeg=shot_jpeg, active_window=active_win))
    except Exception as exc:
        res = {"transcript": prefilled_text, "route_commands": [], "screen_action": "none", "point_norm": None, "remember_facts": [], "reply": f"Bağlantı hatası: {exc}"}

    facts = res.get("remember_facts") or []
    if facts:
        memory_db.upsert_facts(facts)

    transcript = str(res.get("transcript") or prefilled_text or "").strip()
    cmds = [str(c).strip() for c in (res.get("route_commands") or []) if str(c).strip()]
    reply = str(res.get("reply") or "").strip()
    pending = None

    point_px = None
    pt = res.get("point_norm")
    screen_action = str(res.get("screen_action", "none")).lower()
    if pt and mon_rect:
        point_px = mon_rect.map_normalized_point(pt[0], pt[1])
        if screen_action in ("click", "double_click"):
            ok, msg = perform_screen_action(screen_action, point_px[0], point_px[1], context_text=transcript)
            if not ok and msg:
                reply = msg

    if cmds and loop:
        replies: list[str] = []
        for cmd in cmds[:3]:
            fut = asyncio.run_coroutine_threadsafe(on_route_command(cmd, "pc-voice"), loop)
            routed = fut.result(timeout=20.0)
            if routed.get("reply"):
                replies.append(str(routed["reply"]))
            if routed.get("pending"):
                pending = routed["pending"]
        if replies:
            reply = " ".join(replies)
    elif transcript:
        memory_db.log_conversation("pc-voice", transcript, reply)

    return {"transcript": transcript, "reply": reply, "pending": pending, "point_px": point_px}
