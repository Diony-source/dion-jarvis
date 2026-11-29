"""Tests for v0.21.0-beta: native Windows screen OCR, single-step click splitting & honest failure replies."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from jarvis_core import agent_tools, desktop_agent
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.screen_ocr import ocr_image_matches


def _load_test_font(size: int = 20):
    for p in (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def test_ocr_finds_leftmost_and_fuzzy_on_dark_playlist_ui() -> None:
    img = Image.new("RGB", (1280, 720), color=(18, 18, 18))
    draw = ImageDraw.Draw(img)
    font = _load_test_font(22)
    draw.text((80, 240), "Neon Beats", fill=(235, 235, 235), font=font)
    draw.text((360, 380), "My Gasoline", fill=(235, 235, 235), font=font)
    draw.text((740, 380), "My Gasoline", fill=(180, 180, 180), font=font)
    # Simulate masked own-orb caption box containing transcript words
    draw.rectangle((520, 100, 760, 170), fill=(12, 12, 12))

    neon = ocr_image_matches(img, "Neon Beast", min_score=0.68)
    assert neon and neon[0]["x"] < 260 and neon[0]["score"] >= 0.85

    gas1 = ocr_image_matches(img, "My Gasoline", min_score=0.68)
    assert gas1 and gas1[0]["x"] < 550

    gas2 = ocr_image_matches(img, "Mike Gasoline", min_score=0.68)
    assert gas2 and gas2[0]["x"] < 550


def test_agent_splits_batched_clicks_and_never_lies_on_failure(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg_v21")
    cfg.update(ai_provider="local", screen_vision_enabled=False)
    exe = PcExecutor()
    hub = BridgeHub(MemoryDb(tmp_path / "hub.db"))

    monkeypatch.setattr(desktop_agent, "list_open_windows", lambda: [{"hwnd": 101, "process": "Spotify.exe", "title": "Spotify", "monitor": 1, "rect": (0, 0, 1920, 1080)}])
    monkeypatch.setattr(desktop_agent, "inspect_window_elements", lambda **_kw: [])
    monkeypatch.setattr(desktop_agent.live_tracker, "get_tabs", lambda: [])
    monkeypatch.setattr(desktop_agent.live_tracker, "resolve_target_hwnd", lambda *_a: 101)
    monkeypatch.setattr(agent_tools.live_tracker, "resolve_active_user_hwnd", lambda: 101)
    monkeypatch.setattr(desktop_agent, "get_active_window_title", lambda: "Spotify")
    monkeypatch.setattr(agent_tools, "get_active_window_title", lambda: "Spotify")
    monkeypatch.setattr(desktop_agent, "capture_state_signature", lambda: {"title": "Spotify", "el_names": [], "media": "-"})
    monkeypatch.setattr(desktop_agent, "format_state_diff", lambda _b, _a: (True, "Pencere güncellendi"))
    monkeypatch.setattr(desktop_agent, "get_active_media_sessions", lambda: [{"app": "Spotify", "title": "My Gasoline", "status": "playing", "position_sec": 1.0, "duration_sec": 200.0}])
    monkeypatch.setattr(agent_tools, "get_active_media_sessions", lambda: [{"app": "Spotify", "title": "My Gasoline", "status": "playing", "position_sec": 1.0, "duration_sec": 200.0}])

    # Subtest A: Failing navigation step must stop batch AND override lying Step-0 reply
    db_a = MemoryDb(tmp_path / "a.db")
    gem_a = GeminiService(db_a)
    calls_a: list[str] = []

    def fail_find(q: str, **_kw):
        calls_a.append(q)
        return None

    monkeypatch.setattr(agent_tools, "find_best_ui_element_by_text", fail_find)

    async def fake_fail_llm(*_a, **_kw):
        return True, json.dumps({
            "steps": [
                {"tool": "click_ui_text", "text": "Olmayan Liste", "button": "left"},
                {"tool": "click_ui_text", "text": "My Gasoline", "button": "double"},
            ],
            "need_reobserve": False,
            "reply": "Şarkıyı başarıyla açtım.",
        })

    monkeypatch.setattr(gem_a, "ask_json_multimodal", fake_fail_llm)
    out_a = asyncio.run(desktop_agent.run_agent_turn(None, "Spotify'da Olmayan Liste aç", "pc-voice", cfg, db_a, exe, gem_a, hub))
    assert calls_a.count("My Gasoline") == 0
    assert "başarıyla açtım" not in out_a["reply"].lower()
    assert "işlem tamamlanamadı" in out_a["reply"].lower() or "görünmüyor" in out_a["reply"].lower()
    db_a.close()

    # Subtest B: Batched Neon Beast + My Gasoline is split across Step 0 -> Step 1 re-observe
    db_b = MemoryDb(tmp_path / "b.db")
    gem_b = GeminiService(db_b)
    view = {"playlist": "eclipsed"}
    clicked: list[tuple[str, int, int]] = []

    def stateful_find(q: str, **_kw):
        if "neon" in q.lower() and view["playlist"] == "eclipsed":
            return {"id": 0, "role": "OCRText", "name": "Neon Beats", "x": 85, "y": 245, "rect": (60, 240, 60, 12), "monitor": 1, "score": 0.90}
        if "gasoline" in q.lower() and view["playlist"] == "neon":
            return {"id": 0, "role": "OCRText", "name": "My Gasoline", "x": 390, "y": 410, "rect": (360, 404, 65, 12), "monitor": 1, "score": 1.0}
        return None

    def fake_action(act: str, x: int, y: int, **_kw):
        clicked.append((act, x, y))
        if x < 150:
            view["playlist"] = "neon"
        return True, "OK"

    monkeypatch.setattr(agent_tools, "find_best_ui_element_by_text", stateful_find)
    monkeypatch.setattr(agent_tools, "perform_screen_action", fake_action)

    turns = iter([
        json.dumps({"steps": [{"tool": "click_ui_text", "text": "Neon Beast", "button": "left"}, {"tool": "click_ui_text", "text": "My Gasoline", "button": "double"}], "need_reobserve": False, "reply": "Şarkıyı açtım."}),
        json.dumps({"steps": [{"tool": "click_ui_text", "text": "My Gasoline", "button": "double"}], "need_reobserve": True, "reply": ""}),
        json.dumps({"steps": [], "need_reobserve": False, "reply": "Neon Beats listesinden My Gasoline çalınıyor."}),
    ])

    async def fake_split_llm(*_a, **_kw):
        return True, next(turns)

    monkeypatch.setattr(gem_b, "ask_json_multimodal", fake_split_llm)
    out_b = asyncio.run(desktop_agent.run_agent_turn(None, "Spotify'da Neon Beast listesinde My Gasoline aç", "pc-voice", cfg, db_b, exe, gem_b, hub))
    assert view["playlist"] == "neon"
    assert any(x < 150 for _, x, _ in clicked)
    assert any(x > 250 for _, x, _ in clicked)
    assert "my gasoline" in out_b["reply"].lower()
    db_b.close()
    hub.memory_db.close() if hasattr(hub, "memory_db") else None
