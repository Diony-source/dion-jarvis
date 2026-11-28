"""Tests for bidirectional phone-PC bridge, live tracker telemetry, locked transcript, and clear_notes."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from jarvis_core import desktop_agent
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.live_tracker import LiveDesktopTracker
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.turkish_router import TurkishRouter


def test_bridge_hub_full_duplex_cloud_relay_rpc(tmp_path: Path) -> None:
    db = MemoryDb(tmp_path / "bridge.db")
    hub = BridgeHub(db)
    sent_frames: list[dict] = []

    async def _run() -> str:
        async def fake_relay_send(frame: dict) -> bool:
            sent_frames.append(frame)
            hub.resolve_phone_rpc({"request_id": frame["request_id"], "reply": "Telefonda Spotify açılıyor."})
            return True

        hub.attach_relay(fake_relay_send, lambda: (True, "Redmi-Note-13"))
        assert hub.is_phone_connected() is True
        assert "Redmi-Note-13 (bulut)" in hub.connected_devices()
        return await hub.send_phone_action("utterance", {"text": "Spotify aç"}, timeout=2.0)

    reply = asyncio.run(_run())
    db.close()
    assert reply == "Telefonda Spotify açılıyor."
    assert len(sent_frames) == 1 and sent_frames[0]["action"] == "utterance"


def test_desktop_agent_locks_transcript_on_reobserve(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg")
    cfg.update(gemini_api_key="test-key", screen_vision_enabled=False)
    db = MemoryDb(tmp_path / "lock.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)

    monkeypatch.setattr(desktop_agent, "live_web_lookup", lambda q: "Kırklareli 7.2°C")
    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [])
    monkeypatch.setattr(desktop_agent.live_tracker, "get_tabs", lambda: [])

    turns = iter([
        json.dumps({
            "transcript": "Kullanıcının asıl sorusu",
            "steps": [{"tool": "web_lookup", "query": "hava"}],
            "need_reobserve": True,
            "remember_facts": [],
            "reply": "",
        }),
        json.dumps({
            "transcript": "BURAYA YAZILAN SAHTE TRANSCRIPT YOK SAYILMALI",
            "steps": [],
            "need_reobserve": False,
            "remember_facts": [],
            "reply": "Hava 7.2 derece.",
        }),
    ])

    async def fake_ask(*_args, **_kwargs):
        return True, next(turns)

    monkeypatch.setattr(gem, "ask_json_multimodal", fake_ask)
    out = asyncio.run(desktop_agent.run_agent_turn(b"WAV", "", "pc-voice", cfg, db, exe, gem, hub))
    db.close()
    assert out["transcript"] == "Kullanıcının asıl sorusu"
    assert out["reply"] == "Hava 7.2 derece."


def test_clear_notes_router_and_memory(tmp_path: Path) -> None:
    cfg = ConfigStore(tmp_path / "cfg")
    db = MemoryDb(tmp_path / "notes.db")
    db.add_note("Test not 1", "pc")
    db.add_note("Test not 2", "pc")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)
    router = TurkishRouter(cfg, db, exe, gem, hub)

    res = asyncio.run(router.handle("Notlarımı temizle", source="pc-voice"))
    assert "2 not temizlendi" in res["reply"]
    assert db.list_notes() == []
    db.close()


def test_live_tracker_telemetry_format() -> None:
    tr = LiveDesktopTracker()
    txt = tr.build_telemetry_block(True, ["Redmi (bulut)"])
    assert "Telefon Köprüsü: BAĞLI" in txt
    assert "Canlı Fare & Odak:" in txt
