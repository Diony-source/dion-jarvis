"""Tests for v0.22.0-beta: 2026 Spotify PKCE/API (/items), radio, app isolation & <1s fast dispatcher."""

from __future__ import annotations

import asyncio
import json
import time
import urllib.parse
from pathlib import Path

from jarvis_core import fast_dispatcher, media_session, spotify_api
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.turkish_router import TurkishRouter


class _FakeResp:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text or json.dumps(self._payload)

    def json(self) -> dict:
        return self._payload


def test_spotify_pkce_playlist_items_and_song_radio(tmp_path: Path, monkeypatch) -> None:
    spotify_api._PLAYLIST_CACHE = (0.0, [])
    url = spotify_api.create_pkce_auth_url(tmp_path, "cid_demo_123")
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert qs["redirect_uri"] == ["http://127.0.0.1:8765/api/spotify/callback"]
    assert qs["code_challenge_method"] == ["S256"]

    monkeypatch.setattr(
        "jarvis_core.spotify_oauth.httpx.post",
        lambda *_a, **_kw: _FakeResp(200, {"access_token": "tok_abc", "refresh_token": "ref_xyz", "expires_in": 3600}),
    )
    ok_ex, _ = spotify_api.exchange_pkce_code(tmp_path, "cid_demo_123", "auth_code_1")
    assert ok_ex is True and spotify_api.is_spotify_connected(tmp_path, "cid_demo_123") is True

    calls: list[tuple[str, str, dict]] = []

    class _FakeClient:
        def __init__(self, **_kw) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def get(self, url: str, params: dict | None = None, **_kw):
            calls.append(("GET", url, params or {}))
            if url.endswith("/me/player/devices"):
                return _FakeResp(200, {"devices": [{"id": "pc_dev_1", "type": "Computer", "is_active": True, "is_restricted": False}]})
            if url.endswith("/me/playlists"):
                return _FakeResp(200, {"items": [{"id": "pl_neon", "name": "Neon Beats", "uri": "spotify:playlist:pl_neon"}]})
            if url.endswith("/playlists/pl_neon/items"):
                return _FakeResp(200, {"items": [{"item": {"uri": "spotify:track:gas_1", "name": "My Gasoline", "artists": [{"name": "Maddix"}]}}]})
            if url.endswith("/search"):
                q = str((params or {}).get("q", "")).lower()
                if "totem" in q:
                    return _FakeResp(200, {"playlists": {"items": []}, "tracks": {"items": [{"uri": "spotify:track:totem_1", "name": "Totem of the Grizzly Mouth", "artists": [{"name": "Grizzly Band"}]}]}})
                return _FakeResp(200, {"tracks": {"items": [{"uri": "spotify:track:seed_2", "name": "Grizzly Roar"}]}})
            return _FakeResp(404)

        def put(self, url: str, params: dict | None = None, json: dict | None = None, **_kw):
            calls.append(("PUT", url, {"params": params or {}, "json": json or {}}))
            return _FakeResp(204)

    monkeypatch.setattr("jarvis_core.spotify_api.httpx.Client", _FakeClient)

    t0 = time.perf_counter()
    ok1, msg1 = spotify_api.spotify_api_play(tmp_path, "cid_demo_123", query="My Gasoline", playlist="Neon Beast")
    assert ok1 is True and (time.perf_counter() - t0) < 0.25
    assert "Neon Beats" in msg1 and "My Gasoline" in msg1
    play_call = [c for c in calls if c[0] == "PUT" and c[1].endswith("/me/player/play")][-1]
    assert play_call[2]["json"] == {"context_uri": "spotify:playlist:pl_neon", "offset": {"uri": "spotify:track:gas_1"}, "position_ms": 0}

    ok2, msg2 = spotify_api.spotify_api_play(tmp_path, "cid_demo_123", query="Totem of the Grizzly Mouth", radio=True)
    assert ok2 is True and "radyosu" in msg2.lower()
    search_calls = [c for c in calls if c[0] == "GET" and c[1].endswith("/search")]
    assert all(c[2].get("limit", 0) <= 10 for c in search_calls)
    radio_play = [c for c in calls if c[0] == "PUT" and c[1].endswith("/me/player/play")][-1]
    assert radio_play[2]["json"]["uris"][0] == "spotify:track:totem_1"


def test_strict_media_app_isolation(monkeypatch) -> None:
    sent_keys: list[str] = []
    monkeypatch.setattr("jarvis_core.media_controller.send_media_key", lambda act: sent_keys.append(act) or "KEY")
    monkeypatch.setattr(media_session, "_run_in_worker", lambda *_a, **_kw: (False, "'spotify' için aktif medya oturumu bulunamadı."))
    ok, msg = media_session.control_media("pause", app_hint="spotify")
    assert ok is False and "spotify" in msg.lower()
    assert sent_keys == []


def test_fast_dispatcher_zero_screenshot_routing_and_vision_fallback(tmp_path: Path, monkeypatch) -> None:
    cfg = ConfigStore(tmp_path / "cfg_fast")
    cfg.update(ai_provider="local", screen_vision_enabled=True)
    db = MemoryDb(tmp_path / "fast.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)
    router = TurkishRouter(cfg, db, exe, gem, hub)

    opened_yt: list[str] = []
    spotify_ctrl: list[str] = []
    monkeypatch.setattr(fast_dispatcher, "play_youtube_video", lambda q: opened_yt.append(q) or f"YouTube'da '{q}' açıldı.")
    monkeypatch.setattr(fast_dispatcher, "live_web_lookup", lambda *_a, **_kw: "Hava 11 derece açık.")
    monkeypatch.setattr(fast_dispatcher, "build_hardware_briefing", lambda _db: "İşlemci yüzde 12.")
    monkeypatch.setattr(fast_dispatcher, "get_active_media_sessions", lambda: [])
    monkeypatch.setattr(fast_dispatcher, "_fallback_spotify_shuffle", lambda act: spotify_ctrl.append(act) or (True, "Akıllı Mix kapatıldı."))

    async def fake_fast_llm(_self, _cfg, _sys, user_text: str):
        low = user_text.lower()
        if "youtube" in low:
            return True, json.dumps({"tool": "youtube_play", "args": {"query": "The Weeknd Blinding Lights"}, "reply": ""})
        if "günlük rapor" in low:
            return True, json.dumps({"tool": "daily_briefing", "args": {}, "reply": ""})
        if "akıllı mix" in low:
            return True, json.dumps({"tool": "spotify_control", "args": {"action": "smart_mix_off"}, "reply": ""})
        return True, json.dumps({"tool": "chat", "args": {}, "reply": "Buradayım."})

    monkeypatch.setattr(fast_dispatcher.LocalFirstBrain, "ask_fast_text_json", fake_fast_llm)

    vision_called: list[str] = []

    async def fake_vision(_wav, text, *_a, **_kw):
        vision_called.append(text)
        return {"transcript": text, "reply": "Ekranda hata yok.", "pending": None, "point_px": None, "actions_log": []}

    monkeypatch.setattr("jarvis_core.turkish_router.run_agent_turn", fake_vision)

    t0 = time.perf_counter()
    r1 = asyncio.run(router.handle("YouTube'da The Weeknd Blinding Lights aç", source="pc-voice"))
    r2 = asyncio.run(router.handle("Günlük raporumu ver", source="pc-voice"))
    r3 = asyncio.run(router.handle("Spotify'da Akıllı Mix'i kapat", source="pc-voice"))
    assert (time.perf_counter() - t0) < 0.25
    assert opened_yt == ["The Weeknd Blinding Lights"] and "Blinding Lights" in r1["reply"]
    assert "11 derece" in r2["reply"]
    assert spotify_ctrl == ["smart_mix_off"] and "kapatıldı" in r3["reply"].lower()
    assert vision_called == []

    r4 = asyncio.run(router.handle("Ekranıma bak bu hatada ne yazıyor?", source="pc-voice"))
    assert len(vision_called) == 1 and "hata yok" in r4["reply"].lower()
    db.close()
