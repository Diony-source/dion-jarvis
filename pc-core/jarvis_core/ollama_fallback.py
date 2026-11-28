"""Lightweight local Ollama fallback when Gemini API key is unset or unreachable."""

from __future__ import annotations

import logging

import httpx

logger = logging.getLogger("jarvis.ollama")


async def try_local_ollama(user_name: str, prompt: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=3.5) as client:
            tags = await client.get("http://127.0.0.1:11434/api/tags")
            if tags.status_code != 200:
                return ""
            models = [m.get("name", "") for m in tags.json().get("models", []) if m.get("name")]
            model = next((m for m in models if "qwen" in m.lower()), models[0] if models else "")
            if not model:
                return ""
            resp = await client.post(
                "http://127.0.0.1:11434/api/generate",
                json={"model": model, "prompt": f"Kullanıcı {user_name}. Kısa Türkçe yanıtla: {prompt}", "stream": False},
            )
            return str(resp.json().get("response", "")).strip()
    except Exception as exc:
        logger.debug("Local Ollama skipped: %s", exc)
        return ""
