"""Tests for v0.19.0-beta: rich control states, anti-lecture retry, 3-state toggle & media_ended watcher."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from jarvis_core import desktop_agent, intent_planner
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.ui_inspector import format_elements_for_prompt
from jarvis_core.watcher_service import WatcherService, detect_media_ended_sample


def test_rich_control_state_formatting_and_anti_lecture_guard(tmp_path: Path, monkeypatch) -> None:
    els = [
        {"id": 14, "role": "Button", "name": "Karıştır", "value": "Durum:Açık | İpucu:Akıllı Karıştır", "x": 300, "y": 900, "rect": (280, 885, 40, 30), "monitor": 1},
    ]
    txt = format_elements_for_prompt(els)
    assert "[14] Button" in txt and "Durum:Açık" in txt and "Akıllı Karıştır" in txt

    assert intent_planner.is_passive_lecture("Mesaj alanına tıklayıp Enter'a basmanız yeterli.") is True
    assert intent_planner.is_passive_lecture("Mesajı Discord'a gönderdim.") is False

    cfg = ConfigStore(tmp_path / "cfg")
    cfg.update(ai_provider="local", screen_vision_enabled=False)
    db = MemoryDb(tmp_path / "guard.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)

    async def fake_plan(*_a, **_kw):
        return {"mode": "act", "goal": "Discord mesajını yaz ve gönder", "text_to_type": "bu mesaj Jarvis ile yollandı", "done_check": "Mesaj gönderilmeli"}

    typed: list[tuple[str, bool]] = []
    brain_replies = iter([
        (True, json.dumps({"steps": [], "need_reobserve": False, "reply": "Mesaj alanına tıklayıp Enter'a basmanız yeterli."})),
        (True, json.dumps({"steps": [{"tool": "type_text", "text": "bu mesaj Jarvis ile yollandı", "press_enter": True}], "need_reobserve": False, "reply": "Mesajı gönderdim."})),
    ])

    async def fake_brain_ask(*_a, **_kw):
        return next(brain_replies)

    monkeypatch.setattr(desktop_agent, "build_goal_plan", fake_plan)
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

    async def fake_plan(*_a, **_kw):
        return {"mode": "act", "goal": "Spotify karıştırmayı kapat", "text_to_type": "", "done_check": "Karıştır Durum:Kapalı olmalı"}

    brain_turns = iter([
        (True, json.dumps({"steps": [{"tool": "click_element", "id": 14, "button": "left"}], "need_reobserve": True, "reply": ""})),
        (True, json.dumps({"steps": [{"tool": "click_element", "id": 14, "button": "left"}], "need_reobserve": True, "reply": ""})),
        (True, json.dumps({"steps": [], "need_reobserve": False, "reply": "Karıştırma artık tamamen kapalı."})),
    ])

    async def fake_brain_ask(*_a, **_kw):
        return next(brain_turns)

    monkeypatch.setattr(desktop_agent, "build_goal_plan", fake_plan)
    monkeypatch.setattr(desktop_agent.LocalFirstBrain, "ask_json_multimodal", fake_brain_ask)
    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [])
    monkeypatch.setattr(desktop_agent, "inspect_window_elements", fake_inspect)
    monkeypatch.setattr(desktop_agent.live_tracker, "get_tabs", lambda: [])
    monkeypatch.setattr("jarvis_core.agent_tools.perform_screen_action", fake_click)

    out = asyncio.run(desktop_agent.run_agent_turn(None, "Spotify'da karıştırmayı kapat", "pc-voice", cfg, db, exe, gem, hub))
    assert state_idx["i"] == 2
    assert "kapalı" in out["reply"].lower()
    db.close()


def test_watcher_media_ended_and_wraparound_detection() -> None:
    ended_end, _, reason1 = detect_media_ended_sample("Short", 20.0, 18.5, {"title": "Short", "position_sec": 19.3, "duration_sec": 20.0, "status": "playing"})
    assert ended_end is True and "sonuna" in reason1.lower()

    ended_loop, _, reason2 = detect_media_ended_sample("Short", 18.0, 16.5, {"title": "Short", "position_sec": 0.4, "duration_sec": 18.0, "status": "playing"})
    assert ended_loop is True and "başa" in reason2.lower()

    not_yet, max_p, _ = detect_media_ended_sample("Short", 20.0, 4.0, {"title": "Short", "position_sec": 7.5, "duration_sec": 20.0, "status": "playing"})
    assert not_yet is False and max_p == 7.5

    ws = WatcherService()
    msg = ws.schedule_watch("media_ended", 15.0, {"tool": "scroll_screen", "direction": "down"})
    assert "video biter bitmez" in msg.lower()
    cancel_msg = ws.cancel_watch()
    assert "iptal" in cancel_msg.lower() or "yok" in cancel_msg.lower()


def test_new_tab_single_step_progress_ledger_and_loop_breaker(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg_loop")
    cfg.update(ai_provider="local", screen_vision_enabled=False)
    db = MemoryDb(tmp_path / "loop.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)

    opened_urls: list[str] = []
    monkeypatch.setattr("jarvis_core.pc_executor.webbrowser.open_new_tab", lambda url: opened_urls.append(url) or True)
    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [])
    monkeypatch.setattr(desktop_agent, "inspect_window_elements", lambda **_kw: [{"id": 35, "role": "Button", "name": "Yeni sekme", "value": "", "x": 100, "y": 20, "rect": (90, 10, 20, 20), "monitor": 1}])
    monkeypatch.setattr(desktop_agent.live_tracker, "get_tabs", lambda: ["YouTube"])

    async def fake_plan(*_a, **_kw):
        return {"mode": "act", "goal": "Yeni bir YouTube sekmesi aç", "text_to_type": "", "done_check": "Yeni sekme açılmalı"}

    monkeypatch.setattr(desktop_agent, "build_goal_plan", fake_plan)

    seen_user_msgs: list[str] = []

    async def fake_open_tab_brain(_self, _cfg, _sys, user_msg, **_kw):
        seen_user_msgs.append(user_msg)
        return True, json.dumps({"steps": [{"tool": "open_app_or_url", "target": "https://www.youtube.com"}], "need_reobserve": False, "reply": ""})

    monkeypatch.setattr(desktop_agent.LocalFirstBrain, "ask_json_multimodal", fake_open_tab_brain)
    out1 = asyncio.run(desktop_agent.run_agent_turn(None, "Yeni bir YouTube sekmesi açar mısın bana?", "pc-voice", cfg, db, exe, gem, hub))
    assert opened_urls == ["https://www.youtube.com"]
    assert len(seen_user_msgs) == 1
    assert "yeni sekmede" in out1["reply"].lower()

    # Verify loop breaker stops repeated identical click on unchanged state & step_idx > 0 carries progress ledger
    seen_user_msgs.clear()
    monkeypatch.setattr("jarvis_core.agent_tools.perform_screen_action", lambda *_a, **_kw: (True, "Tıklandı."))
    monkeypatch.setattr(desktop_agent, "capture_state_signature", lambda: {"title": "Brave", "el_names": [], "media": "-"})

    async def fake_repeating_brain(_self, _cfg, _sys, user_msg, **_kw):
        seen_user_msgs.append(user_msg)
        return True, json.dumps({"steps": [{"tool": "click_element", "id": 35, "button": "left"}], "need_reobserve": True, "reply": "Sekme açıldı."})

    monkeypatch.setattr(desktop_agent.LocalFirstBrain, "ask_json_multimodal", fake_repeating_brain)
    out2 = asyncio.run(desktop_agent.run_agent_turn(None, "Yeni sekme aç", "pc-voice", cfg, db, exe, gem, hub))
    assert len(seen_user_msgs) == 2
    assert "Şimdiye kadar uygulanan adımlar" in seen_user_msgs[1]
    assert len(out2["actions_log"]) == 1
    db.close()
