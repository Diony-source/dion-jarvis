"""Tests for multi-step desktop GUI agent, non-blocking TTS barge-in, and memory extraction."""

import asyncio
import json
import threading
import time
from pathlib import Path

import pytest

from jarvis_core import desktop_agent
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.memory_extractor import schedule_memory_extraction
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.voice_engine import PcVoiceEngine


def test_desktop_agent_compound_steps_and_reobserve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg")
    cfg.update(gemini_api_key="test-key", screen_vision_enabled=False)
    db = MemoryDb(tmp_path / "agent.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)

    calls: list[tuple] = []
    monkeypatch.setattr(desktop_agent, "send_discord_message", lambda r, m: calls.append(("discord", r, m)) or f"Discord'da {r} gönderildi")
    monkeypatch.setattr(desktop_agent, "control_browser_tab", lambda t, a, ret=False: calls.append(("tab", t, a)) or f"{t} durduruldu")
    monkeypatch.setattr(desktop_agent, "live_web_lookup", lambda q: "İstanbul: 14°C, parçalı bulutlu.")
    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [{"process": "Discord.exe", "title": "Discord", "monitor": 1}])
    monkeypatch.setattr(desktop_agent, "list_open_browser_tabs", lambda: ["The Weeknd - YouTube"])

    turn_responses = iter([
        json.dumps({
            "transcript": "Discord'da Jacky Boy'a naber yaz ve YouTube sekmesini durdur",
            "steps": [
                {"tool": "send_discord_message", "recipient": "Jacky Boy", "message": "naber"},
                {"tool": "browser_tab", "tab_query": "YouTube", "action": "pause_video"},
            ],
            "need_reobserve": False,
            "remember_facts": [{"key": "arkadas_jacky", "value": "Discord üzerinden mesajlaşır"}],
            "reply": "Jacky Boy'a mesajı attım ve YouTube videosunu durdurdum.",
        }),
        json.dumps({
            "transcript": "Hava kaç derece?",
            "steps": [{"tool": "web_lookup", "query": "İstanbul hava"}],
            "need_reobserve": True,
            "remember_facts": [],
            "reply": "",
        }),
        json.dumps({
            "transcript": "Hava kaç derece?",
            "steps": [],
            "need_reobserve": False,
            "remember_facts": [],
            "reply": "İstanbul şu an 14 derece ve parçalı bulutlu.",
        }),
    ])

    async def fake_ask_json(*_args, **_kwargs):
        return True, next(turn_responses)

    monkeypatch.setattr(gem, "ask_json_multimodal", fake_ask_json)
    res1 = asyncio.run(desktop_agent.run_agent_turn(None, "Discord'da Jacky Boy'a naber yaz", "pc-voice", cfg, db, exe, gem, hub))
    assert ("discord", "Jacky Boy", "naber") in calls
    assert ("tab", "YouTube", "pause_video") in calls
    assert any(f["key"] == "arkadas_jacky" for f in db.list_facts())
    assert "Jacky Boy" in res1["reply"]

    res2 = asyncio.run(desktop_agent.run_agent_turn(None, "Hava kaç derece?", "pc-voice", cfg, db, exe, gem, hub))
    assert "14 derece" in res2["reply"]
    db.close()


def test_barge_in_cancels_tts_without_busy_lock_deadlock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg")
    db = MemoryDb(tmp_path / "voice.db")
    gem = GeminiService(db)
    engine = PcVoiceEngine(tmp_path, cfg, db, gem, lambda c, s: asyncio.sleep(0))

    speaking_started = threading.Event()
    vad_called = threading.Event()

    def fake_speak(text: str) -> None:
        del text
        engine.tts.is_speaking = True
        speaking_started.set()
        for _ in range(40):
            if not engine.tts.is_speaking:
                break
            time.sleep(0.02)

    monkeypatch.setattr(engine.tts, "speak_blocking", fake_speak)
    monkeypatch.setattr(engine, "_vad_capture_and_process", lambda: vad_called.set())

    t = threading.Thread(target=engine._speak_turn_result, args=({"reply": "Uzun bir anlatım"},), daemon=True)
    t.start()
    assert speaking_started.wait(timeout=1.0)
    assert engine._busy_lock.locked() is False
    engine._on_barge_in("")
    assert engine.tts.is_speaking is False
    assert vad_called.wait(timeout=1.0)
    schedule_memory_extraction(db, gem, "", "Dion", "Discord testi", "Tamam", ["send_discord_message: OK"])
    assert any(f["key"] == "son_hamle" for f in db.list_facts())
    db.close()
