"""Standalone 'Jarvis' wake matching, phonetic bilingual STT, and voice barge-in echo guard."""

from __future__ import annotations

import concurrent.futures
import logging
import re

import numpy as np
import speech_recognition as sr

logger = logging.getLogger("jarvis.barge")

WAKE_ALIASES = (
    "jarvis",
    "carvis",
    "jarviz",
    "carviz",
    "charvis",
    "cavis",
    "cervis",
    "jarvıs",
    "carvıs",
    "yarvis",
    "darvis",
    "garvis",
)
STOP_WORDS = ("dur", "sus", "bekle", "kes", "iptal", "yeter", "tamam dur")
_TR_MAP = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
_RESCUE_FIRST_WORDS = {"servis", "yavuz", "ceviz", "tarvis", "harvis", "marvis"}


def _fold_tr(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().translate(_TR_MAP).lower())


def extract_wake_command(text: str, wake_mode: str = "jarvis") -> tuple[bool, str]:
    folded = _fold_tr(text)
    if not folded:
        return False, ""
    words = re.findall(r"[a-z0-9]+", folded)
    if not words:
        return False, ""
    alias_pat = "|".join(re.escape(_fold_tr(a)) for a in WAKE_ALIASES)

    hey_m = re.search(rf"(?i)\bhey\s+(?:{alias_pat})\b", text.translate(_TR_MAP))
    if hey_m:
        if wake_mode in ("hey_jarvis", "both"):
            return True, text[hey_m.end() :].strip(" ,.:;!-")
        if wake_mode == "jarvis":
            return False, ""

    if wake_mode in ("jarvis", "both"):
        for alias in WAKE_ALIASES:
            folded_alias = _fold_tr(alias)
            if folded_alias in words:
                m = re.search(rf"(?i)\b{re.escape(folded_alias)}\b", text.translate(_TR_MAP))
                tail = text[m.end() :].strip(" ,.:;!-") if m else ""
                return True, tail
    return False, ""


def has_stop_word(text: str) -> bool:
    folded = _fold_tr(text)
    words = set(re.findall(r"[a-z0-9]+", folded))
    return any(sw in words for sw in ("dur", "sus", "bekle", "kes", "iptal", "yeter")) or "tamam dur" in folded


def is_tts_self_echo(heard_text: str, current_tts: str) -> bool:
    matched, _ = extract_wake_command(heard_text, wake_mode="both")
    if matched or has_stop_word(heard_text):
        return False
    heard_words = re.findall(r"[a-z0-9]+", _fold_tr(heard_text))
    tts_words = set(re.findall(r"[a-z0-9]+", _fold_tr(current_tts)))
    if not heard_words or not tts_words:
        return False
    overlap = sum(1 for w in heard_words if w in tts_words)
    return (overlap / len(heard_words)) >= 0.6


def _extract_en_hyps(raw: object) -> str:
    if isinstance(raw, dict):
        alts = raw.get("alternative") or []
        return " | ".join(str(a.get("transcript", "")) for a in alts if isinstance(a, dict)).lower()
    return str(raw or "").lower()


def _normalize_bilingual(tr_text: str, en_hyps: str) -> str:
    en_has_jarvis = any(tok in en_hyps for tok in ("jarvis", "hey jarvis", "jarvice", "jarvas"))
    if tr_text:
        words = _fold_tr(tr_text).split()
        if en_has_jarvis and words and words[0] in _RESCUE_FIRST_WORDS:
            parts = tr_text.split(None, 1)
            prefix = "hey jarvis" if "hey" in en_hyps else "jarvis"
            return f"{prefix} {parts[1]}" if len(parts) > 1 else prefix
        if not tr_text.lower().startswith("jarvis") and en_has_jarvis and len(words) <= 2:
            return "hey jarvis" if "hey jarvis" in en_hyps else "jarvis"
        return tr_text
    if "hey jarvis" in en_hyps:
        return "hey jarvis"
    if any(tok in en_hyps for tok in ("jarvis", "jarvice", "jarvas")):
        return "jarvis"
    if any(tok in en_hyps for tok in ("stop", "wait", "quiet")):
        return "dur"
    return ""


def recognize_wake_or_barge(pcm_16k: np.ndarray) -> tuple[str, str]:
    if len(pcm_16k) < 2400:
        return "", ""
    audio = sr.AudioData(pcm_16k.astype(np.int16).tobytes(), 16000, 2)

    def _call_tr() -> str:
        try:
            return str(sr.Recognizer().recognize_google(audio, language="tr-TR") or "").strip()
        except Exception as exc:
            logger.debug("TR wake STT skipped: %s", exc)
            return ""

    def _call_en() -> str:
        try:
            raw = sr.Recognizer().recognize_google(audio, language="en-US", show_all=True)
            return _extract_en_hyps(raw)
        except Exception as exc:
            logger.debug("EN wake STT skipped: %s", exc)
            return ""

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_tr = pool.submit(_call_tr)
        f_en = pool.submit(_call_en)
        tr_text = f_tr.result()
        en_hyps = f_en.result()
    return _normalize_bilingual(tr_text, en_hyps), en_hyps


def recognize_tr_utterance(pcm_16k: np.ndarray) -> str:
    text, _ = recognize_wake_or_barge(pcm_16k)
    return text
