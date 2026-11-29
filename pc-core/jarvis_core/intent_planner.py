"""Deterministic Turkish command intent classifier & anti-hallucination / anti-lecture guards."""

from __future__ import annotations

import re

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")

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

_FAKE_COMPLETION_CUES: tuple[str, ...] = (
    "hedef tamamlandı",
    "zaten çalınıyor",
    "zaten oynatılıyor",
    "oynatılıyor",
    "çalınıyor",
    "başlatıldı",
    "açıldı",
    "gönderildi",
    "kapatıldı",
    "doğrulanmıştır",
)

_ACTION_VERBS = (
    "ac", "kapat", "baslat", "durdur", "oynat", "cal", "gec", "git", "tikla", "sec",
    "yaz", "yolla", "gonder", "kaydir", "sar", "al", "ara", "bul", "yukle", "indir",
    "uye ol", "kayit ol", "sustur", "degistir", "ekle", "sil", "temizle", "odakla",
)
_PURE_CHAT_CUES = (
    "nasilsin", "naber", "kimsin", "adin ne", "saat kac", "hava kac derece", "hava nasil",
    "benim hakkimda", "ne biliyorsun", "kac eder", "nedir", "anlatir misin",
)


def is_passive_lecture(reply: str) -> bool:
    low = (reply or "").strip().lower()
    return bool(low) and any(pat in low for pat in PASSIVE_LECTURE_PATTERNS)


def is_unexecuted_completion_claim(reply: str) -> bool:
    low = (reply or "").strip().lower()
    return bool(low) and any(cue in low for cue in _FAKE_COMPLETION_CUES)


def classify_command_intent(transcript: str) -> str:
    """Fast <0.1ms classifier: returns 'chat' only for pure Q&A without PC action verbs, else 'act'."""
    folded = re.sub(r"\s+", " ", (transcript or "").strip().translate(_TR_FOLD).lower())
    if not folded:
        return "chat"
    words = set(re.findall(r"[a-z0-9]+", folded))
    has_action_verb = any(v in words for v in _ACTION_VERBS) or any(p in folded for p in ("uye ol", "kayit ol", "mesaj at", "devam et"))
    if has_action_verb:
        return "act"
    if any(cue in folded for cue in _PURE_CHAT_CUES) or re.fullmatch(r"[0-9\s+\-*/=.?]+", folded):
        return "chat"
    return "act"


def needs_playing_check(transcript: str) -> bool:
    low = re.sub(r"\s+", " ", (transcript or "").strip().translate(_TR_FOLD).lower())
    return (
        any(k in low for k in ("sarki", "muzik", "parca", "listesi", "playlist"))
        and any(k in low for k in ("ac", "cal", "oynat", "baslat"))
        and not any(k in low for k in ("durdur", "duraklat", "kapat"))
    )
