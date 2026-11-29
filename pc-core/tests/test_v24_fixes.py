"""Tests for v0.24.0-beta: Get-StartApps launcher, multi-action plans, Discord active/handle, continuous scroll."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from jarvis_core import app_launcher, browser_bridge, fast_dispatcher, watcher_service, win_automation
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor


def test_app_launcher_discovers_msix_whatsapp(monkeypatch) -> None:
    launched: list[str] = []
    monkeypatch.setattr(app_launcher, "focus_window", lambda _q: (False, "Yok"))
    monkeypatch.setattr(
        app_launcher,
        "get_installed_start_apps",
        lambda **_kw: [
            {"Name": "WhatsApp", "AppID": "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"},
            {"Name": "Brave", "AppID": "Brave"},
        ],
    )
    monkeypatch.setattr(app_launcher.os, "startfile", lambda target: launched.append(target))

    ok, msg = app_launcher.launch_installed_app("Whatsapp açar mısın?")
    assert ok is True and "WhatsApp" in msg
    assert launched == [r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"]

    ok2, msg2 = app_launcher.launch_installed_app("VarOlmayanUygulamaXYZ")
    assert ok2 is False and "bulunamadı" in msg2.lower()


def test_fast_dispatcher_multi_action_and_never_leaks_json(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg_v24")
    cfg.update(ai_provider="local")
    db = MemoryDb(tmp_path / "v24.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)

    closed_tabs: list[str] = []

    async def fake_browser(act: str, tab_query: str = "", **_kw):
        closed_tabs.append(f"{act}:{tab_query}")
        return True, f"'{tab_query}' sekmesi kapatıldı."

    async def _noop_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr(fast_dispatcher, "execute_browser_action", fake_browser)
    monkeypatch.setattr(fast_dispatcher.asyncio, "sleep", _noop_sleep)

    async def fake_array_llm(_self, *_a, **_kw):
        return True, json.dumps({
            "actions": [
                {"tool": "browser_control", "args": {"action": "close_tab", "tab_query": "Kick"}},
                {"tool": "browser_control", "args": {"action": "close_tab", "tab_query": "Twitch"}},
            ],
            "reply": "",
        })

    monkeypatch.setattr(fast_dispatcher.LocalFirstBrain, "ask_fast_text_json", fake_array_llm)
    out = asyncio.run(fast_dispatcher.dispatch_fast_command("Kick ve Twitch'i kapat", "pc-voice", cfg, db, exe, gem, hub))
    assert closed_tabs == ["close_tab:Kick", "close_tab:Twitch"]
    assert "Kick" in out["reply"] and "Twitch" in out["reply"]

    async def fake_broken_llm(_self, *_a, **_kw):
        return True, '[{"tool": "youtube_play", "args": {"query": "broken"'

    monkeypatch.setattr(fast_dispatcher.LocalFirstBrain, "ask_fast_text_json", fake_broken_llm)
    out_broken = asyncio.run(fast_dispatcher.dispatch_fast_command("İngilizce ve Türkçe şarkı aç", "pc-voice", cfg, db, exe, gem, hub))
    assert "{" not in out_broken["reply"] and "tool" not in out_broken["reply"].lower()
    db.close()


def test_discord_active_chat_and_stylized_handle(monkeypatch) -> None:
    typed: list[tuple[str, bool]] = []
    chords: list[list[int]] = []
    monkeypatch.setattr(win_automation, "focus_window", lambda _q: (True, "Discord"))
    monkeypatch.setattr(win_automation, "send_vk_chord", lambda k: chords.append(list(k)))
    monkeypatch.setattr(win_automation, "type_unicode_text", lambda t, press_enter=False: typed.append((t, press_enter)) or "OK")
    monkeypatch.setattr(win_automation.time, "sleep", lambda _s: None)

    monkeypatch.setattr(win_automation, "get_active_window_title", lambda: "@Bera'tUtq - Discord")
    msg1 = win_automation.send_discord_message("active", "Overwatch oynar mıyız?")
    assert "Bera'tUtq" in msg1 and [0x11, 0x4B] not in chords
    assert typed == [("Overwatch oynar mıyız?", True)]

    typed.clear()
    chords.clear()
    titles = iter(["Arkadaşlar - Discord", "@Bera'tUtq - Discord"])
    monkeypatch.setattr(win_automation, "get_active_window_title", lambda: next(titles))
    msg2 = win_automation.send_discord_message("Berat Utku", "merhaba")
    assert "Bera'tUtq" in msg2 and "gönderildi" in msg2.lower()
    assert typed == [("Berat Utku", False), ("ber", False), ("merhaba", True)]


def test_continuous_scroll_cancels_cleanly(monkeypatch) -> None:
    scrolls: list[int] = []
    monkeypatch.setattr(watcher_service, "capture_cursor_monitor", lambda **_kw: (None, None))
    monkeypatch.setattr(
        watcher_service,
        "perform_screen_action",
        lambda act, _x, _y, scroll_delta=-150, **_kw: scrolls.append(scroll_delta) or (True, "ok"),
    )
    msg = watcher_service.watcher_service.start_continuous_scroll("down")
    assert "yavaş kaydırma" in msg.lower()
    cancel_msg = watcher_service.watcher_service.cancel_watch()
    assert "iptal" in cancel_msg.lower()


def test_whatsapp_desktop_routing_set_volume_and_pause_guard(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg_v25")
    cfg.update(ai_provider="local")
    db = MemoryDb(tmp_path / "v25.db")
    exe, gem, hub = PcExecutor(), GeminiService(db), BridgeHub(db)

    wa_calls: list[tuple[str, str]] = []
    vol_calls: list[tuple[str, str, int | None]] = []

    monkeypatch.setattr(fast_dispatcher, "send_whatsapp_desktop_message", lambda r, m: wa_calls.append((r, m)) or (True, f"WA ok: {m}"))

    async def fake_vol(act: str, tab_query: str = "", volume_percent: int | None = None, **_kw):
        vol_calls.append((act, tab_query, volume_percent))
        return True, f"'{tab_query}' ses %{volume_percent}"

    monkeypatch.setattr(fast_dispatcher, "execute_browser_action", fake_vol)
    answers = iter([
        json.dumps({"actions": [{"tool": "whatsapp_send", "args": {"recipient": "kendime", "message": "selam"}}], "reply": ""}),
        json.dumps({"actions": [{"tool": "browser_control", "args": {"action": "set_volume", "tab_query": "Kick", "volume_percent": 5}}], "reply": ""}),
    ])

    async def fake_llm(_self, *_a, **_kw):
        return True, next(answers)

    monkeypatch.setattr(fast_dispatcher.LocalFirstBrain, "ask_fast_text_json", fake_llm)
    r_wa = asyncio.run(fast_dispatcher.dispatch_fast_command("WhatsApp'ta kendime selam diye yaz", "pc-voice", cfg, db, exe, gem, hub))
    r_vol = asyncio.run(fast_dispatcher.dispatch_fast_command("Kick'in ses seviyesini %5 yap", "pc-voice", cfg, db, exe, gem, hub))
    assert wa_calls == [("kendime", "selam")] and "selam" in r_wa["reply"]
    assert vol_calls == [("set_volume", "Kick", 5)] and "%5" in r_vol["reply"]

    monkeypatch.setattr(browser_bridge.browser_bridge, "is_connected", lambda: True)

    async def fake_rpc_fail(*_a, **_kw):
        return False, "Tarayıcıda şu an oynatılan aktif bir video bulunamadı."

    monkeypatch.setattr(browser_bridge.browser_bridge, "call_rpc", fake_rpc_fail)
    monkeypatch.setattr(browser_bridge, "get_active_media_sessions", lambda: [{"app": "Brave", "status": "paused"}])
    ok_p, msg_p = asyncio.run(browser_bridge.execute_browser_action("pause_video", tab_query="YouTube"))
    assert ok_p is False and "bulunamadı" in msg_p.lower()
    db.close()
