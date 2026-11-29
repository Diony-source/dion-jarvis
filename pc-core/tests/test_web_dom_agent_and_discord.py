"""Tests for v0.23.0-beta: multi-step Web DOM agent (X/Twitter), multi-tab YouTube seek & Discord verification."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from jarvis_core import fast_dispatcher, web_dom_agent, win_automation
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor


def test_web_dom_agent_multistep_twitter_like_and_retweet(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg_dom").update(ai_provider="local")
    db = MemoryDb(tmp_path / "dom.db")
    gem = GeminiService(db)

    state = {"liked": False, "menu": False, "retweeted": False}
    rpc_calls: list[dict] = []

    monkeypatch.setattr(web_dom_agent.browser_bridge, "is_connected", lambda: True)
    monkeypatch.setattr(web_dom_agent.browser_bridge, "get_tabs", lambda: [])

    async def fake_rpc(payload: dict, timeout: float = 6.0) -> dict:
        rpc_calls.append(payload)
        act = payload.get("action")
        if act == "open_url":
            return {"ok": True, "message": "x.com açıldı"}
        if act == "inspect_dom":
            els = [
                {"id": 12, "tag": "button", "role": "button", "text": "", "aria": "Like", "testid": ("unlike" if state["liked"] else "like"), "card": "Post#1:Dion test"},
                {"id": 13, "tag": "button", "role": "button", "text": "", "aria": "Repost", "testid": ("unretweet" if state["retweeted"] else "retweet"), "card": "Post#1:Dion test"},
            ]
            if state["menu"]:
                els.append({"id": 4, "tag": "div", "role": "menuitem", "text": "Repost", "aria": "", "testid": "retweetConfirm", "card": ""})
            return {"ok": True, "page": {"title": "Home / X", "url": "https://x.com/home"}, "elements": els}
        if act == "dom_click":
            tid = int(payload.get("target_id") or 0)
            if tid == 12:
                state["liked"] = True
            elif tid == 13:
                state["menu"] = True
            elif tid == 4:
                state["retweeted"] = True
                state["menu"] = False
            return {"ok": True, "message": f"Clicked {tid}"}
        return {"ok": False, "message": "unknown"}

    monkeypatch.setattr(web_dom_agent.browser_bridge, "call_rpc_raw", fake_rpc)

    turns = iter([
        json.dumps({"action": "dom_click", "target_id": 12, "reply": ""}),
        json.dumps({"action": "dom_click", "target_id": 13, "reply": ""}),
        json.dumps({"action": "dom_click", "target_id": 4, "reply": ""}),
        json.dumps({"action": "done", "reply": "İlk X gönderisi beğenildi ve retweet edildi."}),
    ])

    async def fake_llm(_self, *_a, **_kw):
        return True, next(turns)

    monkeypatch.setattr(web_dom_agent.LocalFirstBrain, "ask_fast_text_json", fake_llm)
    ok, reply = asyncio.run(web_dom_agent.run_web_dom_agent("Twitter'da ilk postu beğen ve retweet et", "https://x.com", "", cfg, gem))
    assert ok is True
    assert state == {"liked": True, "menu": False, "retweeted": True}
    assert [c["target_id"] for c in rpc_calls if c.get("action") == "dom_click"] == [12, 13, 4]
    assert "beğenildi" in reply.lower()
    db.close()


def test_targeted_youtube_tab_seek_dispatch(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg_yt")
    cfg.update(ai_provider="local")
    db = MemoryDb(tmp_path / "yt.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)

    seen: list[tuple[str, str, float | None]] = []

    async def fake_browser(act: str, tab_query: str = "", seconds: float | None = None, **_kw):
        seen.append((act, tab_query, seconds))
        return True, f"'{tab_query}' videosu 2:15 konumuna alındı."

    async def fake_llm(_self, *_a, **_kw):
        return True, json.dumps({"tool": "browser_control", "args": {"action": "seek_video", "tab_query": "Mabel Matiz", "seconds": 135}, "reply": ""})

    monkeypatch.setattr(fast_dispatcher, "execute_browser_action", fake_browser)
    monkeypatch.setattr(fast_dispatcher.LocalFirstBrain, "ask_fast_text_json", fake_llm)

    res = asyncio.run(fast_dispatcher.dispatch_fast_command("YouTube'da Mabel Matiz sekmesindeki videoyu 2 dakika 15 saniyeye getir", "pc-voice", cfg, db, exe, gem, hub))
    assert seen == [("seek_video", "Mabel Matiz", 135.0)]
    assert "2:15" in res["reply"]
    db.close()


def test_discord_recipient_title_verification(monkeypatch) -> None:
    typed: list[tuple[str, bool]] = []
    monkeypatch.setattr(win_automation, "focus_window", lambda _q: (True, "Discord odaklandı"))
    monkeypatch.setattr(win_automation, "send_vk_chord", lambda _k: None)
    monkeypatch.setattr(win_automation, "type_unicode_text", lambda t, press_enter=False: typed.append((t, press_enter)) or "OK")
    monkeypatch.setattr(win_automation.time, "sleep", lambda _s: None)

    monkeypatch.setattr(win_automation, "get_active_window_title", lambda: "@BaşkaBiri - Discord")
    msg_fail = win_automation.send_discord_message("OlmayanKisi", "selamlar")
    assert "doğrulanamadı" in msg_fail.lower()
    assert typed == [("OlmayanKisi", False), ("olm", False)]

    typed.clear()
    monkeypatch.setattr(win_automation, "get_active_window_title", lambda: "(2) @Ahmet - Discord")
    msg_ok = win_automation.send_discord_message("Ahmet", "selamlar")
    assert "gönderildi" in msg_ok.lower()
    assert typed == [("Ahmet", False), ("selamlar", True)]
