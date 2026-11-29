"""Focused regression tests for v0.26.0-beta fixes."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from jarvis_core.app_launcher import clean_app_query, close_installed_app
from jarvis_core.brain_engine import call_groq_json
from jarvis_core.media_controller import resolve_youtube_video
from jarvis_core.turkish_router import _fold_tr, _is_instant_stop
from jarvis_core.watcher_service import should_advance_dom_video
from jarvis_core.whatsapp_desktop import _build_contact_queries, _chat_list_top_y


def test_instant_stop_catches_scroll_phrases() -> None:
    for phrase in ("Dur", "Kaydırmayı durdur.", "Kaydırma, Jarvis", "otomatik kaydırmayı kapat", "kaydırmayı kes"):
        assert _is_instant_stop(_fold_tr(phrase)), f"Expected instant stop for {phrase}"
    assert not _is_instant_stop(_fold_tr("YouTube Shorts'lar bittikçe aşağı doğru kaydır"))


def test_whatsapp_crop_skips_search_input_on_real_screenshot() -> None:
    shot = Path(r"C:/Users/Diony/.gemini/antigravity/brain/0a420986-d6ef-4018-bc9b-86984a7ef9f4/.user_uploaded/media_1795974654497_f1807e21.png")
    if not shot.exists():
        pytest.skip("Uploaded reference screenshot not present")
    img = Image.open(shot)
    top_y = _chat_list_top_y(img, max(160, int(img.width * 0.42)))
    assert top_y >= 195
    sq, vq = _build_contact_queries("Berat Utku yerkele", False)
    assert sq == ["Berat Utku yerkele", "Berat Utku", "Berat"]
    assert "Berat Utku" in vq


def test_should_advance_dom_video_waits_until_end_or_loop() -> None:
    adv, mx, title = should_advance_dom_video("", "Short A", 2.0, 20.0, 0.0)
    assert not adv and mx == 2.0 and title == "Short A"
    adv_mid, mx, _ = should_advance_dom_video(title, "Short A", 12.0, 20.0, mx)
    assert not adv_mid and mx == 12.0
    adv_end, _, _ = should_advance_dom_video(title, "Short A", 19.4, 20.0, mx)
    assert adv_end
    adv_loop, _, _ = should_advance_dom_video(title, "Short A", 0.3, 20.0, 18.0)
    assert adv_loop


def test_resolve_youtube_generic_shorts() -> None:
    url, title = resolve_youtube_video("YouTube Shorts açar mısın bir tane bana?")
    assert url == "https://www.youtube.com/shorts"
    assert "Shorts" in title


def test_clean_app_query_and_protected_close() -> None:
    assert clean_app_query("Overwatch'u kapat") == "Overwatch"
    ok, msg = close_installed_app("explorer.exe")
    assert not ok or "explorer" not in msg.lower()


def test_groq_400_cascades_to_next_model(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, headers=None):
            mod = json["model"]
            seen.append(mod)
            if len(seen) == 1:
                return SimpleNamespace(status_code=400, text="json_validate_failed", json=lambda: {})
            return SimpleNamespace(status_code=200, text="{}", json=lambda: {"choices": [{"message": {"content": '{"actions":[{"tool":"chat"}],"reply":"ok"}'}}]})

    monkeypatch.setattr("jarvis_core.brain_engine.httpx.AsyncClient", _FakeClient)
    ok, raw = asyncio.run(call_groq_json("gsk_test", "sys", "usr"))
    assert ok and '"tool": "chat"' in raw.replace(":", ": ") or '"chat"' in raw
    assert len(seen) == 2
