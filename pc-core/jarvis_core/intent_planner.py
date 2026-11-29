"""Two-stage Turkish intent planner & anti-chatbot passive-lecture detector."""

from __future__ import annotations

import json
import logging
from typing import Any

from jarvis_core.brain_engine import LocalFirstBrain
from jarvis_core.config_store import PcConfig

logger = logging.getLogger("jarvis.planner")

PASSIVE_LECTURE_PATTERNS: tuple[str, ...] = (
    "tıklamanız yeterli",
    "basmanız yeterli",
    "tıklamalısınız",
    "yapabilirsiniz",
    "açmam gerekiyor",
    "tıklamayı dene",
    "ayarlamak istiyorsan",
    "üzerinden yapabilirsin",
    "gönder' butonuna",
    "enter'a basmanız",
)

_PLANNER_SYS = (
    "Sen Türkçe sesli komutları bilgisayar eylem planına çeviren hızlı niyet ayıklayıcısın.\n"
    'SADECE şu JSON şemasını döndür: {"mode":"act|watch|chat","goal":"","text_to_type":"","done_check":""}\n'
    "Kurallar:\n"
    "1) Kullanıcı ekranda bir şey açmak, tıklamak, sekme değiştirmek, kaydırmak, mesaj yazmak, şarkı/video çalmak, "
    "karıştır/akıllı mix aç-kapa yapmak veya siteye üye olmak istiyorsa mode KESİNLİKLE 'act' olmalı (asla 'chat' değil).\n"
    "2) 'video bitince / bittikten sonra / X saniye sonra şunu yap' gibi şartlı veya beklemeli isteklerde mode='watch' yap.\n"
    "3) Sadece sohbet/soru ('nasılsın', '2+2 kaç') ise mode='chat' yap.\n"
    "4) '... diyerekten yazıp yollar mısın / mesajını at' gibi isteklerde text_to_type içine YALNIZCA yazılacak ham mesajı çıkar "
    "(asla 'diyerekten', 'yazar mısın', 'şu anda açık olan' kelimelerini koyma).\n"
    "5) Kullanıcı 'Google'da' veya 'internette' derse bunu açık olan tarayıcı penceresi (Brave/Chrome/Edge) olarak yorumla.\n"
    "6) done_check: Hedefin ekranda ne değişince tamamlanmış sayılacağını 1 kısa cümleyle yaz "
    "(ör. 'Karıştır butonu Durum:Kapalı olmalı' veya 'Kayıt formu açılmalı')."
)


def is_passive_lecture(reply: str) -> bool:
    low = (reply or "").strip().lower()
    return bool(low) and any(pat in low for pat in PASSIVE_LECTURE_PATTERNS)


async def build_goal_plan(
    cfg: PcConfig,
    brain: LocalFirstBrain,
    transcript: str,
    active_win: str,
    wins_text: str,
    tabs_text: str,
    media_text: str,
) -> dict[str, Any]:
    """Converts messy/colloquial Turkish into a crisp goal, extracted message payload & done_check."""
    fallback = {"mode": "act", "goal": transcript, "text_to_type": "", "done_check": "Hedeflenen ekran/medya değişikliği doğrulanmalı."}
    if not transcript.strip():
        return fallback

    prompt = (
        f"Kullanıcı komutu: {transcript}\n"
        f"Aktif Pencere: {active_win or '-'}\n"
        f"Açık Pencereler: {wins_text or '-'}\n"
        f"Tarayıcı Sekmeleri: {tabs_text or '-'}\n"
        f"Medya: {media_text or '-'}"
    )
    ok, raw = await brain.ask_fast_text_json(cfg, _PLANNER_SYS, prompt)
    if not ok:
        return fallback
    try:
        obj = json.loads(raw)
        mode = str(obj.get("mode", "act")).strip().lower()
        if mode not in ("act", "watch", "chat"):
            mode = "act"
        return {
            "mode": mode,
            "goal": str(obj.get("goal") or transcript).strip(),
            "text_to_type": str(obj.get("text_to_type") or "").strip(),
            "done_check": str(obj.get("done_check") or fallback["done_check"]).strip(),
        }
    except (ValueError, TypeError) as exc:
        logger.debug("Goal plan parse skipped: %s", exc)
        return fallback
