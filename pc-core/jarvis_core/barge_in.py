"""Standalone 'Jarvis' wake matching, voice barge-in echo guard, and fast TR STT."""

from __future__ import annotations

import logging
import re

import numpy as np
import speech_recognition as sr

logger = logging.getLogger("jarvis.barge")

WAKE_ALIASES = ("hey jarvis", "jarvis", "carvis", "jarviz", "carviz", "charvis")
STOP_WORDS = ("dur", "sus", "bekle", "kes", "iptal", "yeter", "tamam dur")

_TR_MAP = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")


def _fold_tr(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().translate(_TR_MAP).lower())


def extract_wake_command(text: str) -> tuple[bool, str]:
    folded = _fold_tr(text)
    if not folded:
        return False, ""
    words = re.findall(r"[a-z0-9]+", folded)
    if not words:
        return False, ""
    if "hey" in words:
        idx = words.index("hey")
        if idx + 1 < len(words) and words[idx + 1] in ("jarvis", "carvis", "jarviz", "carviz", "charvis"):
            m = re.search(r"(?i)\bhey\s+(?:jarvis|carvis|jarviz|carviz|charvis)\b", text.translate(_TR_MAP))
            tail = text[m.end() :].strip(" ,.:;!-") if m else ""
            return True, tail
    for alias in ("jarvis", "carvis", "jarviz", "carviz", "charvis"):
        if alias in words:
            m = re.search(rf"(?i)\b{alias}\b", text.translate(_TR_MAP))
            tail = text[m.end() :].strip(" ,.:;!-") if m else ""
            return True, tail
    return False, ""


def has_stop_word(text: str) -> bool:
    words = set(re.findall(r"[a-z0-9]+", _fold_tr(text)))
    folded = _fold_tr(text)
    return any(sw in words for sw in ("dur", "sus", "bekle", "kes", "iptal", "yeter")) or "tamam dur" in folded


def is_tts_self_echo(heard_text: str, current_tts: str) -> bool:
    matched, _ = extract_wake_command(heard_text)
    if matched or has_stop_word(heard_text):
        return False
    heard_words = re.findall(r"[a-z0-9]+", _fold_tr(heard_text))
    tts_words = set(re.findall(r"[a-z0-9]+", _fold_tr(current_tts)))
    if not heard_words or not tts_words:
        return False
    overlap = sum(1 for w in heard_words if w in tts_words)
    return (overlap / len(heard_words)) >= 0.6


def recognize_tr_utterance(pcm_16k: np.ndarray) -> str:
    if len(pcm_16k) < 3200:
        return ""
    try:
        recognizer = sr.Recognizer()
        audio = sr.AudioData(pcm_16k.astype(np.int16).tobytes(), 16000, 2)
        return str(recognizer.recognize_google(audio, language="tr-TR") or "").strip()
    except Exception as exc:
        logger.debug("Fast TR STT skipped: %s", exc)
        return ""
