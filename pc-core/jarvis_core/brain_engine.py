"""Local-first multimodal reasoning engine (Ollama qwen3-vl:8b-instruct -> optional Gemini cloud fallback)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx

from jarvis_core.config_store import PcConfig
from jarvis_core.gemini_service import GeminiService

logger = logging.getLogger("jarvis.brain")

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
_PREFERRED_VISION_TAGS = ("qwen3-vl:8b-instruct", "qwen3-vl", "qwen2.5vl", "qwen2.5-vl", "gemma3", "llama3.2-vision", "minicpm-v")


def _extract_json_block(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def _find_ollama_exe() -> str:
    local_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    if local_exe.exists():
        return str(local_exe)
    return shutil.which("ollama") or ""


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
    except OSError as exc:
        logger.debug("Failed to launch ollama serve: %s", exc)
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
    try:
        async with httpx.AsyncClient(timeout=1.2) as client:
            resp = await client.get(f"{base_url}/api/tags")
            if resp.status_code == 200:
                return [str(m.get("name", "")).strip() for m in (resp.json().get("models") or []) if m.get("name")]
    except httpx.HTTPError as exc:
        logger.debug("Initial Ollama tags probe skipped: %s", exc)

    if auto_start and await ensure_ollama_running(base_url):
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(f"{base_url}/api/tags")
                if resp.status_code == 200:
                    return [str(m.get("name", "")).strip() for m in (resp.json().get("models") or []) if m.get("name")]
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


class LocalFirstBrain:
    """Routes reasoning through local Ollama VLM first, falling back to Gemini only when configured."""

    def __init__(self, gemini: GeminiService) -> None:
        self.gemini = gemini

    async def ask_json_multimodal(
        self, cfg: PcConfig, sys_prompt: str, prompt: str, wav_bytes: bytes | None = None, monitor_images: list[tuple[int, bytes, Any]] | None = None,
    ) -> tuple[bool, str]:
        provider = (cfg.ai_provider or "auto").strip().lower()
        has_gemini_key = bool(cfg.gemini_api_key.strip() and cfg.gemini_api_key.strip() != "BURAYA_GEMINI_API_KEY_YAZIN")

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

        if has_gemini_key and provider in ("auto", "gemini"):
            return await self.gemini.ask_json_multimodal(cfg.gemini_api_key, sys_prompt, prompt, wav_bytes=wav_bytes, monitor_images=monitor_images)
        return False, "Yerel Ollama modeli yanıt vermedi ve geçerli bir Gemini API anahtarı ayarlı değil."

    @staticmethod
    async def _call_ollama_chat(model: str, sys_prompt: str, prompt: str, monitor_images: list[tuple[int, bytes, Any]] | None = None) -> tuple[bool, str]:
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
            "options": {"temperature": 0.1, "num_ctx": 6144, "num_predict": 450},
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
            return False, f"Ollama hatası: {type(exc).__name__}: {exc}"
