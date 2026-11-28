"""Tests for standalone 'Jarvis' wake extraction, TTS barge-in echo guard, Second Brain, and OTA/media."""

from pathlib import Path

from fastapi.testclient import TestClient

from jarvis_core.barge_in import _normalize_bilingual, extract_wake_command, has_stop_word, is_tts_self_echo
from jarvis_core.media_controller import clean_media_query
from jarvis_core.memory_db import MemoryDb
from jarvis_core.server import app


def test_extract_wake_command_modes_and_bilingual_rescue() -> None:
    assert extract_wake_command("Jarvis", wake_mode="jarvis") == (True, "")
    assert extract_wake_command("Hey Jarvis hava nasıl", wake_mode="jarvis") == (True, "hava nasıl")
    assert extract_wake_command("Hey Jarvis hava nasıl", wake_mode="hey_jarvis") == (True, "hava nasıl")
    assert extract_wake_command("Jarvis hava nasıl", wake_mode="hey_jarvis") == (False, "")
    assert extract_wake_command("Hey Jarvis aç", wake_mode="both") == (True, "aç")
    assert extract_wake_command("Jarvis aç", wake_mode="both") == (True, "aç")

    matched, tail = extract_wake_command("Jarvis Spotify'dan Duman Senden Daha Güzel aç", wake_mode="jarvis")
    assert matched is True
    assert "Duman Senden Daha Güzel" in tail

    assert _normalize_bilingual("servis discord'a geç", "jarvis go to discord").startswith("jarvis ")
    assert is_tts_self_echo("şu dosyaları masaüstünde buldum", "Şu dosyaları masaüstünde buldum Dion.") is True
    assert is_tts_self_echo("Jarvis dur lütfen", "Şu dosyaları masaüstünde buldum Dion.") is False
    assert has_stop_word("tamam sus bekle") is True


def test_second_brain_facts_and_markdown_export(tmp_path: Path) -> None:
    db = MemoryDb(tmp_path / "brain.db")
    count = db.upsert_facts([{"key": "muzik_zevki", "value": "Duman ve rock müzik sever"}, {"key": "", "value": "skip"}])
    assert count == 1
    db.add_note("Akşam 8'de toplantı", source="pc")
    ctx = db.build_context_summary("müzik öner")
    assert "muzik_zevki=Duman ve rock müzik sever" in ctx
    md = (tmp_path / "ikinci_beyin.md").read_text(encoding="utf-8")
    assert "Duman ve rock müzik sever" in md
    assert "Akşam 8'de toplantı" in md
    db.close()


def test_clean_media_query_and_ota_endpoint() -> None:
    assert clean_media_query("Hey Jarvis spotifydan Duman Senden Daha Güzel müziğini aç") == "Duman Senden Daha Güzel"
    assert clean_media_query("bilgisayarda YouTube aç") == ""
    client = TestClient(app)
    resp = client.get("/api/apk/latest")
    assert resp.status_code == 200
    data = resp.json()
    assert data["versionCode"] >= 9
    assert "versionName" in data
