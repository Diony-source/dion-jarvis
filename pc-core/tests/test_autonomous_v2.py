"""Tests for v0.20.0-beta: GSMTC IntEnum decode, fuzzy UI click, instant Dur, anti-hallucination & watcher."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from jarvis_core import desktop_agent, intent_planner
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.media_session import _decode_playback_status, format_media_sessions_summary
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.turkish_router import TurkishRouter
from jarvis_core.ui_inspector import find_best_ui_element_by_text, format_elements_for_prompt
from jarvis_core.watcher_service import WatcherService, detect_media_ended_sample


def test_gsmtc_intenum_decode_and_fuzzy_ui_match() -> None:
    assert _decode_playback_status(4) == "playing"
    assert _decode_playback_status(5) == "paused"
    summary = format_media_sessions_summary([{"app": "SpotifyAB!Spotify", "title": "Simple Life", "artist": "Jon Wiilde", "status": "paused", "position_sec": 51.0, "duration_sec": 181.0}])
    assert "DURAKLATILDI/ÇALMIYOR" in summary and "Simple Life" in summary

    els = [
        {"id": 1, "role": "TreeItem", "name": "Neon Beast", "value": "", "x": 100, "y": 200, "rect": (40, 185, 120, 30), "monitor": 1},
        {"id": 2, "role": "ListItem", "name": "My Gasoline", "value": "", "x": 450, "y": 320, "rect": (300, 305, 300, 30), "monitor": 1},
    ]
    assert find_best_ui_element_by_text("Mike Gasoline", elements=els)["id"] == 2
    assert find_best_ui_element_by_text("MyGazor'un", elements=els)["id"] == 2
    assert find_best_ui_element_by_text("Neon Beast", elements=els)["id"] == 1


def test_instant_dur_stop_and_anti_hallucination_guard(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg")
    cfg.update(ai_provider="local", screen_vision_enabled=False)
    db = MemoryDb(tmp_path / "guard.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)
    router = TurkishRouter(cfg, db, exe, gem, hub)

    t0 = time.perf_counter()
    stop_res = asyncio.run(router.handle("Dur.", source="pc-voice"))
    assert (time.perf_counter() - t0) < 0.25 and stop_res["reply"] == "Durdum."

    els = [{"id": 14, "role": "Button", "name": "Karıştır", "value": "Durum:Açık", "x": 300, "y": 900, "rect": (280, 885, 40, 30), "monitor": 1}]
    assert "Durum:Açık" in format_elements_for_prompt(els)
    assert intent_planner.is_passive_lecture("Mesaj alanına tıklayıp Enter'a basmanız yeterli.") is True
    assert intent_planner.is_unexecuted_completion_claim("Hedef tamamlandı: Şarkı zaten çalınıyor.") is True
    assert intent_planner.classify_command_intent("Nasılsın?") == "chat"
    assert intent_planner.classify_command_intent("Şu müziği başlat") == "act"

    typed: list[tuple[str, bool]] = []
    brain_replies = iter([
        (True, json.dumps({"steps": [], "need_reobserve": False, "reply": "Hedef tamamlandı: Mesaj zaten gönderildi."})),
        (True, json.dumps({"steps": [{"tool": "type_text", "text": "bu mesaj Jarvis ile yollandı", "press_enter": True}], "need_reobserve": False, "reply": "Mesajı gönderdim."})),
    ])

    async def fake_brain_ask(_self, *_a, **_kw):
        return next(brain_replies)

    monkeypatch.setattr(desktop_agent.LocalFirstBrain, "ask_json_multimodal", fake_brain_ask)
    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [])
    monkeypatch.setattr(desktop_agent, "inspect_window_elements", lambda **_kw: [])
    monkeypatch.setattr(desktop_agent.live_tracker, "get_tabs", lambda: [])
    monkeypatch.setattr("jarvis_core.agent_tools.paste_text", lambda text, press_enter=True: typed.append((text, press_enter)) or f"'{text}' yazıldı.")
    monkeypatch.setattr(desktop_agent, "capture_state_signature", lambda: {"title": "Discord", "el_names": [], "media": "-"})

    out = asyncio.run(desktop_agent.run_agent_turn(None, "Discord'a yazıp yolla", "pc-voice", cfg, db, exe, gem, hub))
    assert typed == [("bu mesaj Jarvis ile yollandı", True)]
    assert "gönderdim" in out["reply"]
    db.close()


def test_three_state_toggle_clicks_twice_until_off(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg_toggle")
    cfg.update(ai_provider="local", screen_vision_enabled=False)
    db = MemoryDb(tmp_path / "toggle.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)

    states = ["Durum:Açık", "Durum:Karışık/Özel | İpucu:Akıllı Karıştır", "Durum:Kapalı"]
    state_idx = {"i": 0}

    def fake_inspect(**_kw):
        return [{"id": 14, "role": "Button", "name": "Karıştır", "value": states[state_idx["i"]], "x": 300, "y": 900, "rect": (280, 885, 40, 30), "monitor": 1}]

    def fake_click(act, x, y, **_kw):
        del act, x, y
        state_idx["i"] = min(2, state_idx["i"] + 1)
        return True, "Tıklandı."

    brain_turns = iter([
        (True, json.dumps({"steps": [{"tool": "click_element", "id": 14, "button": "left"}], "need_reobserve": True, "reply": ""})),
        (True, json.dumps({"steps": [{"tool": "click_element", "id": 14, "button": "left"}], "need_reobserve": True, "reply": ""})),
        (True, json.dumps({"steps": [], "need_reobserve": False, "reply": "Karıştırma artık tamamen kapalı."})),
    ])

    async def fake_brain_ask(_self, *_a, **_kw):
        return next(brain_turns)

    monkeypatch.setattr(desktop_agent.LocalFirstBrain, "ask_json_multimodal", fake_brain_ask)
    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [])
    monkeypatch.setattr(desktop_agent, "inspect_window_elements", fake_inspect)
    monkeypatch.setattr(desktop_agent.live_tracker, "get_tabs", lambda: [])
    monkeypatch.setattr("jarvis_core.agent_tools.perform_screen_action", fake_click)

    out = asyncio.run(desktop_agent.run_agent_turn(None, "Spotify'da karıştırmayı kapat", "pc-voice", cfg, db, exe, gem, hub))
    assert state_idx["i"] == 2 and "kapalı" in out["reply"].lower()
    db.close()


def test_watcher_and_loop_breaker(tmp_path: Path, monkeypatch) -> None:
    ended_end, _, reason1 = detect_media_ended_sample("Short", 20.0, 18.5, {"title": "Short", "position_sec": 19.3, "duration_sec": 20.0, "status": "playing"})
    assert ended_end is True and "sonuna" in reason1.lower()
    ended_loop, _, reason2 = detect_media_ended_sample("Short", 18.0, 16.5, {"title": "Short", "position_sec": 0.4, "duration_sec": 18.0, "status": "playing"})
    assert ended_loop is True and "başa" in reason2.lower()

    ws = WatcherService()
    msg = ws.schedule_watch("media_ended", 15.0, {"tool": "scroll_screen", "direction": "down"})
    assert "video biter bitmez" in msg.lower()
    ws.cancel_watch()

    cfg = ConfigStore(tmp_path / "cfg_loop")
    cfg.update(ai_provider="local", screen_vision_enabled=False)
    db = MemoryDb(tmp_path / "loop.db")
    exe, gem, hub = PcExecutor(), GeminiService(db), BridgeHub(db)
    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [])
    monkeypatch.setattr(desktop_agent, "inspect_window_elements", lambda **_kw: [{"id": 35, "role": "Button", "name": "Yeni sekme", "value": "", "x": 100, "y": 20, "rect": (90, 10, 20, 20), "monitor": 1}])
    monkeypatch.setattr(desktop_agent.live_tracker, "get_tabs", lambda: ["YouTube"])
    monkeypatch.setattr("jarvis_core.agent_tools.perform_screen_action", lambda *_a, **_kw: (True, "Tıklandı."))
    monkeypatch.setattr(desktop_agent, "capture_state_signature", lambda: {"title": "Brave", "el_names": [], "media": "-"})

    seen_msgs: list[str] = []

    async def fake_repeat(_self, _cfg, _sys, user_msg, **_kw):
        seen_msgs.append(user_msg)
        return True, json.dumps({"steps": [{"tool": "click_element", "id": 35, "button": "left"}], "need_reobserve": True, "reply": "Sekme açıldı."})

    monkeypatch.setattr(desktop_agent.LocalFirstBrain, "ask_json_multimodal", fake_repeat)
    out = asyncio.run(desktop_agent.run_agent_turn(None, "Yeni sekme aç", "pc-voice", cfg, db, exe, gem, hub))
    assert len(seen_msgs) == 2 and "Şimdiye kadar uygulanan adımlar" in seen_msgs[1] and len(out["actions_log"]) == 1
    db.close()
