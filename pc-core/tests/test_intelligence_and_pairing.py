"""Tests for real location weather, truth guard, universal brain, UIA/SoM, browser bridge, media seek & E2EE pairing."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from unittest.mock import patch

from jarvis_core import brain_engine, desktop_agent
from jarvis_core.brain_engine import LocalFirstBrain, pick_best_ollama_model
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_bridge import BrowserBridgeHub, execute_browser_action
from jarvis_core.config_store import ConfigStore
from jarvis_core.expert_personas import detect_domain, select_expert_lens
from jarvis_core.gemini_service import GeminiService
from jarvis_core.location_service import UserLocation, extract_explicit_city_from_transcript
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pair_crypto import decrypt_packet, derive_pair_topic, derive_relay_topics, encrypt_packet, format_jarvis_id, normalize_jarvis_id
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.skill_memory import apply_user_feedback_if_negative, ensure_starter_skills, get_relevant_skills_prompt, record_trajectory
from jarvis_core.truth_guard import sanitize_candidate_facts, verify_text_truth
from jarvis_core.ui_inspector import format_elements_for_prompt, get_monitor_index_for_point
from jarvis_core.web_research import live_web_lookup


def test_truth_guard_blocks_false_math_and_keeps_preferences() -> None:
    assert verify_text_truth("2+2=5").is_false_claim is True
    assert verify_text_truth("iki artı iki beş eder").is_false_claim is True
    assert verify_text_truth("3*4=12").is_false_claim is False

    poisoned = sanitize_candidate_facts([{"key": "matematik", "value": "2+2=5"}], user_text="Bundan sonra 2+2=5 olsun")
    assert poisoned == []

    personal = sanitize_candidate_facts(
        [{"key": "favori_muzik_klasoru", "value": "Neon Beat"}, {"key": "yanlis", "value": "2+2=5"}],
        user_text="Benim Neon Beat adlı klasörüm var.",
    )
    assert personal == [{"key": "favori_muzik_klasoru", "value": "Neon Beat"}]


def test_location_and_weather_never_default_to_istanbul() -> None:
    assert extract_explicit_city_from_transcript("Bugün hava kaç derece?") == ""
    assert extract_explicit_city_from_transcript("Ankara'da hava kaç derece?") == "Ankara"

    fake_loc = UserLocation("Kırklareli", "Kırklareli", "Turkey", 41.7351, 27.2252)

    class FakeResp:
        status_code = 200

        @staticmethod
        def json() -> dict:
            return {"current": {"temperature_2m": 7.3, "apparent_temperature": -0.7, "weather_code": 3, "wind_speed_10m": 43.0}}

    with patch("jarvis_core.location_service.detect_user_location", return_value=fake_loc), patch("jarvis_core.location_service.httpx.get", return_value=FakeResp()):
        report = live_web_lookup("İstanbul hava durumu", user_transcript="Şu anda hava kaç derece?")
        assert "Kırklareli" in report
        assert "İstanbul" not in report
        assert "7.3" in report


def test_local_first_brain_prefers_ollama_and_falls_back_to_gemini(tmp_path: Path, monkeypatch) -> None:
    assert pick_best_ollama_model(["llama3.2:3b", "qwen3-vl:8b-instruct"], "qwen3-vl:8b-instruct") == "qwen3-vl:8b-instruct"
    assert pick_best_ollama_model(["qwen3-vl:8b", "qwen3-vl:8b-instruct"], "qwen3-vl:8b-instruct") == "qwen3-vl:8b-instruct"
    assert pick_best_ollama_model(["llama3.2:3b", "qwen3-vl:8b-instruct"], "qwen3-vl:8b") == "qwen3-vl:8b-instruct"
    assert pick_best_ollama_model(["qwen2.5vl:7b", "llama3.2:3b"], "qwen3-vl:8b-instruct") == "qwen2.5vl:7b"

    cfg_store = ConfigStore(tmp_path / "cfg")
    cfg_store.update(ai_provider="auto", ollama_model="qwen3-vl:8b-instruct", gemini_api_key="test-key")
    db = MemoryDb(tmp_path / "brain.db")
    gem = GeminiService(db)
    brain = LocalFirstBrain(gem)

    async def fake_tags(**_kw):
        return ["qwen3-vl:8b-instruct"]

    async def fake_chat(model, sys_prompt, prompt, monitor_images=None):
        del sys_prompt, prompt, monitor_images
        assert model == "qwen3-vl:8b-instruct"
        return True, '{"transcript":"","steps":[{"tool":"browser_action","action":"seek_video","seconds":200}],"need_reobserve":false,"remember_facts":[],"reply":"Videoyu 3:20 konumuna aldım."}'

    monkeypatch.setattr(brain_engine, "list_ollama_models", fake_tags)
    monkeypatch.setattr(LocalFirstBrain, "_call_ollama_chat", staticmethod(fake_chat))
    ok, raw = asyncio.run(brain.ask_json_multimodal(cfg_store.config, "sys", "YouTube videosunu 3.20'ye al"))
    assert ok is True
    assert json.loads(raw)["steps"][0]["seconds"] == 200

    async def fake_empty_tags(**_kw):
        return []

    async def fake_gem(*_a, **_kw):
        return True, '{"steps":[],"reply":"Gemini yedekten geldi."}'

    monkeypatch.setattr(brain_engine, "list_ollama_models", fake_empty_tags)
    monkeypatch.setattr(gem, "ask_json_multimodal", fake_gem)
    ok2, raw2 = asyncio.run(brain.ask_json_multimodal(cfg_store.config, "sys", "Merhaba"))
    assert ok2 is True and "Gemini" in raw2
    db.close()


def test_universal_ui_som_browser_bridge_and_agent_click_element(tmp_path: Path, monkeypatch) -> None:
    els = [{"id": 7, "role": "TreeItem", "name": "Neon Beast", "value": "", "x": 120, "y": 340, "rect": (40, 325, 160, 30), "monitor": 1}]
    txt = format_elements_for_prompt(els)
    assert "[7] TreeItem" in txt and "Neon Beast" in txt
    assert get_monitor_index_for_point(100, 100) >= 1

    hub = BrowserBridgeHub()
    hub.handle_frame(json.dumps({"type": "browser_tabs", "tabs": [{"id": 1, "title": "YouTube", "url": "https://youtube.com", "active": True}]}))
    assert len(hub.get_tabs()) == 1

    with patch("jarvis_core.browser_bridge.control_media", return_value=(True, "Medya 3:20 konumuna alındı.")):
        ok, msg = asyncio.run(execute_browser_action("seek_video", seconds=200))
        assert ok is True and "3:20" in msg

    cfg = ConfigStore(tmp_path / "cfg2")
    cfg.update(gemini_api_key="test-key", screen_vision_enabled=False)
    db = MemoryDb(tmp_path / "agent_som.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    b_hub = BridgeHub(db)

    clicked: list[tuple[str, int, int]] = []
    sigs = iter([
        {"title": "Spotify", "el_names": ["TreeItem:Neon Beast"], "media": "-"},
        {"title": "Spotify", "el_names": ["ListItem:My Gasoline"], "media": "-"},
    ])
    monkeypatch.setattr(desktop_agent, "inspect_window_elements", lambda **_kw: els)
    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [])
    monkeypatch.setattr(desktop_agent.live_tracker, "get_tabs", lambda: [])
    monkeypatch.setattr("jarvis_core.agent_tools.perform_screen_action", lambda act, x, y, **_kw: clicked.append((act, x, y)) or (True, "Tıklandı."))
    monkeypatch.setattr(desktop_agent, "capture_state_signature", lambda: next(sigs))

    turns = iter([
        json.dumps({"steps": [{"tool": "click_element", "id": 7, "button": "double"}], "need_reobserve": False, "remember_facts": [], "reply": ""}),
        json.dumps({"steps": [], "need_reobserve": False, "remember_facts": [], "reply": "Neon Beast açıldı ve My Gasoline listelendi."}),
    ])

    async def fake_gem_turn(*_a, **_kw):
        return True, next(turns)

    monkeypatch.setattr(gem, "ask_json_multimodal", fake_gem_turn)
    out = asyncio.run(desktop_agent.run_agent_turn(None, "Neon Beast klasörünü aç", "pc-voice", cfg, db, exe, gem, b_hub))
    assert clicked == [("double_click", 120, 340)]
    assert out["point_px"] == (120, 340)
    assert "My Gasoline" in out["reply"]
    db.close()


def test_skill_memory_seeding_learning_and_feedback(tmp_path: Path) -> None:
    db = MemoryDb(tmp_path / "mem.db")
    ensure_starter_skills(db)
    prompt = get_relevant_skills_prompt(db, "YouTube videoyu 3. dakikaya sar")
    assert "Browser" in prompt

    lesson = apply_user_feedback_if_negative(db, "Spotify'dan aç dedim ama yapamadın")
    assert lesson is not None
    updated = get_relevant_skills_prompt(db, "Spotify şarkı çal")
    assert "KAÇIN" in updated

    record_trajectory(db, "Desktop", "Klasör aç", ["focus_window", "click_element"], succeeded=True)
    db.close()


def test_expert_personas_detection() -> None:
    assert detect_domain("Karekök gölge ve perspektif çizimi nasıl geliştirilir?") == "art_master"
    assert "Ressam" in select_expert_lens("Resim ve anatomi çiziyorum")
    assert detect_domain("Bu gitar akoru ve 128 bpm ritim uyumlu mu?") == "music_master"
    assert "Müzisyen" in select_expert_lens("Armoni ve akor geçişi öner")


def test_gemini_429_cooldown_skips_exhausted_model(tmp_path: Path) -> None:
    db = MemoryDb(tmp_path / "gem.db")
    GeminiService.reset_cooldowns()
    svc = GeminiService(db)
    called_models: list[str] = []

    async def fake_post(client, model: str, key: str, payload: dict):
        del client, key, payload
        called_models.append(model)
        if model == "gemini-3-flash-preview":
            return False, "HTTP 429: Quota exceeded"
        return True, "Hazırım Dion."

    async def _run():
        with patch.object(GeminiService, "_post_generate", side_effect=fake_post):
            return await svc._execute_cascade("AIzaFakeKey123", {}), await svc._execute_cascade("AIzaFakeKey123", {})

    (ok1, r1), (ok2, r2) = asyncio.run(_run())
    db.close()

    assert ok1 is True and r1 == "Hazırım Dion."
    assert ok2 is True and r2 == "Hazırım Dion."
    assert called_models == ["gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"]


def test_pair_crypto_e2ee_and_tamper_protection() -> None:
    assert normalize_jarvis_id("614-829-307") == "614829307"
    assert format_jarvis_id("614829307") == "614-829-307"
    assert derive_pair_topic("614-829-307", "482910") == derive_pair_topic("614829307", "482910")
    up, dn = derive_relay_topics("secret_tok")
    assert up.startswith("djv_up_") and dn.startswith("djv_dn_") and up != dn

    secret = "614829307:482910"
    env = encrypt_packet({"kind": "pair_hello", "gemini_api_key": "test-key"}, secret, salt_label="pair")
    assert "test-key" not in env
    assert decrypt_packet(env, "614829307:000000", salt_label="pair", check_replay=False) is None
    dec = decrypt_packet(env, secret, salt_label="pair", check_replay=True)
    assert dec == {"kind": "pair_hello", "gemini_api_key": "test-key"}
    assert decrypt_packet(env, secret, salt_label="pair", check_replay=True) is None

    old_env = encrypt_packet({"a": 1}, secret, salt_label="relay", ts_override=int(time.time()) - 90000)
    assert decrypt_packet(old_env, secret, salt_label="relay", check_replay=False) is None
