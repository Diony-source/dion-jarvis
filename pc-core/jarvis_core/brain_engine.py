"""Local-first multimodal reasoning engine (Ollama qwen3-vl:8b-instruct + optional free Groq 70B & Gemini)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

from jarvis_core.config_store import PcConfig
from jarvis_core.gemini_service import GeminiService

logger = logging.getLogger("jarvis.brain")

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
_PREFERRED_VISION_TAGS = ("qwen3-vl:8b-instruct", "qwen3-vl", "qwen2.5vl", "qwen2.5-vl", "gemma3", "llama3.2-vision", "minicpm-v")
_TAGS_CACHE: tuple[float, list[str]] = (0.0, [])


def _extract_json_block(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    lb, rb = cleaned.find("["), cleaned.rfind("]")
    if lb != -1 and rb > lb and (start == -1 or lb < start):
        return f'{{"actions": {cleaned[lb : rb + 1]}}}'
    return cleaned[start : end + 1] if (start != -1 and end > start) else cleaned


def _find_ollama_exe() -> str:
    local_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(local_exe) if local_exe.exists() else (shutil.which("ollama") or "")

async def ensure_ollama_running(base_url: str = OLLAMA_BASE_URL) -> bool:
    try:
        async with httpx.AsyncClient(timeout=0.8) as client:
            if (await client.get(f"{base_url}/api/tags")).status_code == 200:
                return True
    except httpx.HTTPError as exc:
        logger.debug("Ollama not yet responding: %s", exc)
    exe = _find_ollama_exe()
    if not exe:
        return False
    try:
        subprocess.Popen([exe, "serve"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    for _ in range(12):
        await asyncio.sleep(0.4)
        try:
            async with httpx.AsyncClient(timeout=0.8) as client:
                if (await client.get(f"{base_url}/api/tags")).status_code == 200:
                    return True
        except httpx.HTTPError:
            continue
    return False


async def list_ollama_models(base_url: str = OLLAMA_BASE_URL, auto_start: bool = True) -> list[str]:
    global _TAGS_CACHE
    now = time.monotonic()
    if now - _TAGS_CACHE[0] < 60.0 and _TAGS_CACHE[1]:
        return list(_TAGS_CACHE[1])
    try:
        async with httpx.AsyncClient(timeout=1.2) as client:
            resp = await client.get(f"{base_url}/api/tags")
            if resp.status_code == 200:
                models = [str(m.get("name", "")).strip() for m in (resp.json().get("models") or []) if m.get("name")]
                if models:
                    _TAGS_CACHE = (time.monotonic(), models)
                return models
    except httpx.HTTPError as exc:
        logger.debug("Initial Ollama tags probe skipped: %s", exc)

    if auto_start and await ensure_ollama_running(base_url):
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(f"{base_url}/api/tags")
                if resp.status_code == 200:
                    models = [str(m.get("name", "")).strip() for m in (resp.json().get("models") or []) if m.get("name")]
                    if models:
                        _TAGS_CACHE = (time.monotonic(), models)
                    return models
        except httpx.HTTPError as exc:
            logger.debug("Post-start Ollama tags probe failed: %s", exc)
    return []


def pick_best_ollama_model(installed: list[str], configured: str = "qwen3-vl:8b-instruct") -> str:
    if not installed:
        return ""
    cfg_low = configured.strip().lower()
    for name in installed:
        if name.lower() == cfg_low:
            return name
    for name in installed:
        low = name.lower()
        if "instruct" in low and any(v in low for v in ("qwen3-vl", "qwen2.5vl", "gemma3")):
            return name
    for name in installed:
        if cfg_low and cfg_low.split(":")[0] in name.lower():
            return name
    for pref in _PREFERRED_VISION_TAGS:
        for name in installed:
            if pref in name.lower():
                return name
    return installed[0]


async def warm_up_local_brain(cfg: PcConfig) -> None:
    if (cfg.ai_provider or "auto").strip().lower() == "gemini":
        return
    installed = await list_ollama_models(auto_start=True)
    model = pick_best_ollama_model(installed, cfg.ollama_model)
    if not model:
        return
    payload = {"model": model, "messages": [{"role": "user", "content": "ping"}], "think": False, "stream": False, "keep_alive": "60m", "options": {"num_predict": 1}}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            await client.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload)
            logger.info("Local Ollama model '%s' pre-warmed in VRAM.", model)
    except httpx.HTTPError as exc:
        logger.debug("Local brain warm-up skipped: %s", exc)


_GROQ_MODELS = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b")


async def call_groq_json(api_key: str, sys_prompt: str, user_prompt: str, model: str = "", proxy_url: str = "") -> tuple[bool, str]:
    models = (model,) if model and model != "llama-3.3-70b-versatile" else _GROQ_MODELS
    endpoint = proxy_url.strip() or GROQ_CHAT_URL
    headers = {"Authorization": f"Bearer {api_key.strip()}"} if api_key.strip() else {}
    last_err = "Groq yanıt vermedi."
    for mod in models:
        payload = {"model": mod, "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}], "response_format": {"type": "json_object"}, "temperature": 0.1, "max_tokens": 500}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(endpoint, json=payload, headers=headers)
                if resp.status_code in (404, 429) or resp.status_code >= 500:
                    last_err = f"Groq HTTP {resp.status_code} ({mod})"; continue
                if resp.status_code >= 400:
                    return False, f"Groq HTTP {resp.status_code}: {resp.text[:160]}"
                extracted = _extract_json_block(str((resp.json().get("choices") or [{}])[0].get("message", {}).get("content", "")).strip())
                json.loads(extracted)
                return True, extracted
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            last_err = f"Groq hatası: {type(exc).__name__}: {exc}"
    return False, last_err


class LocalFirstBrain:
    """Routes vision+action reasoning via local Ollama first; uses optional free Groq/proxy for fast text planning."""

    def __init__(self, gemini: GeminiService) -> None:
        self.gemini = gemini

    async def ask_fast_text_json(self, cfg: PcConfig, sys_prompt: str, user_prompt: str) -> tuple[bool, str]:
        provider = (cfg.ai_provider or "auto").strip().lower()
        proxy = str(getattr(cfg, "cloud_proxy_url", "") or "").strip()
        if (cfg.groq_api_key.strip() or proxy) and provider != "local":
            ok, raw = await call_groq_json(cfg.groq_api_key.strip(), sys_prompt, user_prompt, proxy_url=proxy)
            if ok:
                return True, raw
        has_gem = bool(cfg.gemini_api_key.strip() and cfg.gemini_api_key.strip() != "BURAYA_GEMINI_API_KEY_YAZIN")
        if has_gem and provider in ("auto", "gemini"):
            ok, raw = await self.gemini.ask_json_multimodal(cfg.gemini_api_key, sys_prompt, user_prompt)
            if ok:
                return True, raw
        model = pick_best_ollama_model(await list_ollama_models(auto_start=True), cfg.ollama_model)
        return await self._call_ollama_chat(model, sys_prompt, user_prompt, num_predict=220, num_ctx=2048) if model else (False, "Yerel metin modeli hazır değil.")

    async def ask_json_multimodal(
        self, cfg: PcConfig, sys_prompt: str, prompt: str, wav_bytes: bytes | None = None, monitor_images: list[tuple[int, bytes, Any]] | None = None,
    ) -> tuple[bool, str]:
        provider = (cfg.ai_provider or "auto").strip().lower()
        has_gemini = bool(cfg.gemini_api_key.strip() and cfg.gemini_api_key.strip() != "BURAYA_GEMINI_API_KEY_YAZIN")
        groq_key = cfg.groq_api_key.strip()

        if not monitor_images and groq_key and provider != "local":
            ok, raw = await call_groq_json(groq_key, sys_prompt, prompt)
            if ok:
                return True, raw

        if provider != "gemini":
            installed = await list_ollama_models(auto_start=True)
            model = pick_best_ollama_model(installed, cfg.ollama_model)
            if model:
                ok, raw = await self._call_ollama_chat(model, sys_prompt, prompt, monitor_images)
                if ok:
                    return True, raw
                logger.warning("Local Ollama call failed (%s); checking fallback.", raw)
            elif provider == "local":
                return False, f"Yerel Ollama veya vision modeli hazır değil. '{cfg.ollama_model}' indirili olduğundan emin ol."

        if has_gemini and provider in ("auto", "gemini"):
            return await self.gemini.ask_json_multimodal(cfg.gemini_api_key, sys_prompt, prompt, wav_bytes=wav_bytes, monitor_images=monitor_images)
        return False, "Yerel Ollama modeli yanıt vermedi ve geçerli bir Gemini API anahtarı ayarlı değil."

    @staticmethod
    async def _call_ollama_chat(
        model: str, sys_prompt: str, prompt: str, monitor_images: list[tuple[int, bytes, Any]] | None = None, num_predict: int = 450, num_ctx: int = 6144,
    ) -> tuple[bool, str]:
        images_b64: list[str] = []
        screen_notes: list[str] = []
        if monitor_images:
            for idx, img_bytes, rect in monitor_images[:2]:
                images_b64.append(base64.b64encode(img_bytes).decode("ascii"))
                screen_notes.append(f"Görsel {len(images_b64)} = Ekran {idx} ({rect.width}x{rect.height})")

        user_text = (("\n".join(screen_notes) + "\n\n") if screen_notes else "") + prompt
        user_msg: dict[str, Any] = {"role": "user", "content": user_text}
        if images_b64:
            user_msg["images"] = images_b64

        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": sys_prompt}, user_msg],
            "format": "json",
            "think": False,
            "stream": False,
            "keep_alive": "60m",
            "options": {"temperature": 0.1, "num_ctx": num_ctx, "num_predict": num_predict},
        }
        try:
            async with httpx.AsyncClient(timeout=40.0) as client:
                resp = await client.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload)
                if resp.status_code >= 400:
                    return False, f"Ollama HTTP {resp.status_code}: {resp.text[:160]}"
                content = str((resp.json().get("message") or {}).get("content", "")).strip()
                if not content:
                    return False, "Ollama boş yanıt döndürdü."
                extracted = _extract_json_block(content)
                json.loads(extracted)
                return True, extracted
        except (httpx.HTTPError, ValueError) as exc:
            global _TAGS_CACHE
            _TAGS_CACHE = (0.0, [])
            return False, f"Ollama hatası: {type(exc).__name__}: {exc}"
