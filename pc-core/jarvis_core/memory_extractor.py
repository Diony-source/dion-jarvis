"""Background cognitive memory extractor saving user preferences, thoughts, and actions."""

from __future__ import annotations

import json
import logging
import threading
from typing import Any

import httpx

from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb

logger = logging.getLogger("jarvis.memextract")


def _build_extract_prompt(user_name: str, user_text: str, reply: str, actions_log: list[str]) -> str:
    actions = ", ".join(actions_log) if actions_log else "yok"
    return (
        f"Kullanıcı adı: {user_name}\n"
        f"Söylediği: {user_text}\n"
        f"Yapılan hamleler: {actions}\n"
        f"Verilen yanıt: {reply}\n\n"
        "Eğer kullanıcının arkadaş/kişi bilgisi (ör: Discord/telefon kişisi), ilgi alanı, sevdiği şarkı/video, "
        "düşüncesi, projesi, alışkanlığı veya hatırlanmaya değer kalıcı bir tercihi varsa "
        'SADECE JSON dizisi döndür: [{"key":"kisa_anahtar","value":"net Türkçe özet"}]. '
        "Önemsiz tek seferlik saat/selamlaşma ise [] döndür."
    )


def schedule_memory_extraction(
    memory_db: MemoryDb,
    gemini: GeminiService,
    api_key: str,
    user_name: str,
    user_text: str,
    reply: str,
    actions_log: list[str] | None = None,
) -> None:
    logs = actions_log or []
    if logs:
        memory_db.upsert_facts([{"key": "son_hamle", "value": f"{user_text[:60]} -> {logs[-1][:90]}"}])
    key = api_key.strip()
    if not key or key == "BURAYA_GEMINI_API_KEY_YAZIN" or len(user_text.strip()) < 6:
        return

    def _worker() -> None:
        try:
            prompt = _build_extract_prompt(user_name, user_text, reply, logs)
            payload: dict[str, Any] = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "maxOutputTokens": 240, "responseMimeType": "application/json"},
            }
            for model in ("gemini-3.5-flash-lite", "gemini-flash-lite-latest"):
                resp = httpx.post(
                    f"{gemini.BASE_URL}/models/{model}:generateContent",
                    json=payload,
                    headers={"x-goog-api-key": key},
                    timeout=5.0,
                )
                if resp.status_code == 200:
                    raw = gemini._extract_text(resp.json())
                    arr = json.loads(raw) if raw else []
                    if isinstance(arr, list) and arr:
                        memory_db.upsert_facts(arr)
                    return
        except Exception as exc:
            logger.debug("Async memory extraction skipped: %s", exc)

    threading.Thread(target=_worker, daemon=True).start()
