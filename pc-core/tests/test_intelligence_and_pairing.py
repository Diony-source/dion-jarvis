"""Tests for real location weather, truth guard, Spotify skill, learned skills, personas, 429 cooldown, and E2EE pairing."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from unittest.mock import patch

import httpx

from jarvis_core.expert_personas import detect_domain, select_expert_lens
from jarvis_core.gemini_service import GeminiService
from jarvis_core.location_service import UserLocation, extract_explicit_city_from_transcript
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pair_crypto import decrypt_packet, derive_pair_topic, derive_relay_topics, encrypt_packet, format_jarvis_id, normalize_jarvis_id
from jarvis_core.skill_memory import apply_user_feedback_if_negative, ensure_starter_skills, get_relevant_skills_prompt, record_trajectory
from jarvis_core.spotify_skill import expand_spotify_queries, parse_spotify_request
from jarvis_core.truth_guard import sanitize_candidate_facts, verify_text_truth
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
        # Even if LLM guessed "İstanbul hava durumu", user_transcript wins!
        report = live_web_lookup("İstanbul hava durumu", user_transcript="Şu anda hava kaç derece?")
        assert "Kırklareli" in report
        assert "İstanbul" not in report
        assert "7.3" in report


def test_spotify_phonetic_and_playlist_parsing() -> None:
    with patch("jarvis_core.spotify_skill.httpx.get", side_effect=httpx.ConnectError("offline")):
        variants = expand_spotify_queries("my gazolin")
    assert "my gasoline" in [v.lower() for v in variants]

    pl_intent = parse_spotify_request("Spotify'da neon beat adında bir klasörüm var. Bu klasörün içinde my gazolin diye bir şarkı var onu çalar mısın?")
    assert pl_intent.mode == "playlist_track"
    assert pl_intent.playlist == "neon beat"
    assert "gazolin" in pl_intent.song

    search_intent = parse_spotify_request("Spotify'da Blinding Lights aratır mısın?")
    assert search_intent.mode == "search_only"


def test_skill_memory_seeding_learning_and_feedback(tmp_path: Path) -> None:
    db = MemoryDb(tmp_path / "mem.db")
    ensure_starter_skills(db)
    prompt = get_relevant_skills_prompt(db, "Spotify neon beat klasörümden şarkı aç")
    assert "Spotify" in prompt

    lesson = apply_user_feedback_if_negative(db, "Spotify'dan aç dedim ama yapamadın önceki şarkıyı başlattı")
    assert lesson is not None
    updated = get_relevant_skills_prompt(db, "Spotify şarkı çal")
    assert "DİKKAT/KAÇIN" in updated

    record_trajectory(db, "Discord", "Berat'a mesaj at", ["focus_window", "press_hotkey", "type_text"], succeeded=True)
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
    # First turn tries preview -> 429 -> flash-lite; second turn skips preview immediately!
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

    # Wrong PIN fails
    assert decrypt_packet(env, "614829307:000000", salt_label="pair", check_replay=False) is None
    # Valid decrypt succeeds once, replay rejected on second attempt
    dec = decrypt_packet(env, secret, salt_label="pair", check_replay=True)
    assert dec == {"kind": "pair_hello", "gemini_api_key": "test-key"}
    assert decrypt_packet(env, secret, salt_label="pair", check_replay=True) is None

    # Expired packet rejected (> 24h default tolerance)
    old_env = encrypt_packet({"a": 1}, secret, salt_label="relay", ts_override=int(time.time()) - 90000)
    assert decrypt_packet(old_env, secret, salt_label="relay", check_replay=False) is None
