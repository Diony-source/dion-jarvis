"""Token-frugal cognitive memory extractor with anti-poisoning truth filtering."""

from __future__ import annotations

import json
import logging
import re
import threading
from typing import Any

import httpx

from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.truth_guard import sanitize_candidate_facts, verify_text_truth

logger = logging.getLogger("jarvis.memextract")

_PERSONAL_CUE_RE = re.compile(
    r"(?i)\b(benim|severim|sevdiğim|sevdigim|hoşlanırım|arkadaşım|arkadasim|abim|kardeşim|"
    r"klasörüm|klasorum|listem|projem|düşünüyorum|dusunuyorum|adım|adim|favorim|sevmediğim|"
    r"çalışıyorum|calisiyorum|yaşıyorum|yasiyorum|discord'?da|spotify'?da)\b"
)


def _build_extract_prompt(user_name: str, user_text: str, reply: str, actions_log: list[str]) -> str:
    actions = ", ".join(actions_log) if actions_log else "yok"
    return (
        f"Kullanıcı adı: {user_name}\n"
        f"Söylediği: {user_text}\n"
        f"Yapılan hamleler: {actions}\n"
        f"Verilen yanıt: {reply}\n\n"
        "Yalnızca kullanıcının KİŞİSEL tercihi/arkadaşı/projesi/düşüncesi varsa JSON dizisi döndür: "
        '[{"key":"kisa_anahtar","value":"net Türkçe özet"}]. '
        "Nesnel yanlışları ('2+2=5' gibi) veya sıradan saat/hava sorularını ASLA kaydetme; yoksa [] döndür."
    )


def schedule_memory_extraction(
    memory_db: MemoryDb,
    gemini: GeminiService,
    api_key: str,
    user_name: str,
    user_text: str,
    reply: str,
    actions_log: list[str] | None = None,
    already_extracted: bool = False,
) -> None:
    logs = actions_log or []
    if logs:
        memory_db.upsert_facts([{"key": "son_hamle", "value": f"{user_text[:60]} -> {logs[-1][:90]}"}])
    if already_extracted or verify_text_truth(user_text).is_false_claim:
        return
    if not _PERSONAL_CUE_RE.search(user_text or ""):
        return
    key = api_key.strip()
    if not key or key == "BURAYA_GEMINI_API_KEY_YAZIN" or len(user_text.strip()) < 8:
        return

    def _worker() -> None:
        try:
            prompt = _build_extract_prompt(user_name, user_text, reply, logs)
            payload: dict[str, Any] = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "maxOutputTokens": 200, "responseMimeType": "application/json"},
            }
            for model in ("gemini-3.5-flash-lite", "gemini-flash-lite-latest"):
                if GeminiService.is_model_in_cooldown(model):
                    continue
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
                        clean = sanitize_candidate_facts(arr, user_text=user_text)
                        if clean:
                            memory_db.upsert_facts(clean)
                    return
        except Exception as exc:
            logger.debug("Async memory extraction skipped: %s", exc)

    threading.Thread(target=_worker, daemon=True).start()
