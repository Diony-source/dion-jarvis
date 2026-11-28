"""Async Gemini Flash client injected with shared PC/Phone SQLite memory."""

from __future__ import annotations

import httpx

from jarvis_core.memory_db import MemoryDb


class GeminiService:
    """Calls Gemini Flash REST API using the user's own free API key."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
    DEFAULT_MODELS = ("gemini-3.8-flash", "gemini-flash-latest", "gemini-2.5-flash")

    def __init__(self, memory_db: MemoryDb) -> None:
        self.memory_db = memory_db

    async def ask(self, api_key: str, user_name: str, prompt: str) -> str:
        ok, text = await self._ask_with_status(api_key, user_name, prompt)
        return text if ok else text

    async def test_connection(self, api_key: str) -> tuple[bool, str]:
        return await self._ask_with_status(
            api_key=api_key,
            user_name="Kullanıcı",
            prompt="Sadece 'Bağlantı başarılı, PC Jarvis hazır.' yaz.",
            include_memory=False,
        )

    async def _ask_with_status(
        self,
        api_key: str,
        user_name: str,
        prompt: str,
        include_memory: bool = True,
    ) -> tuple[bool, str]:
        key = api_key.strip()
        if not key or key == "BURAYA_GEMINI_API_KEY_YAZIN":
            return False, "Gemini API anahtarı ayarlı değil. PC panelindeki Ayarlar'dan ücretsiz anahtarını ekle."

        system_prompt = (
            f"Sen {user_name} adlı kullanıcının evdeki Windows bilgisayarı ve Android telefonunu "
            "ortak yöneten Tony Stark tarzı Türkçe kişisel asistanı Jarvis'sin. "
            "Yanıtların kısa, net, doğal Türkçe, sesli okunmaya uygun, markdown ve emoji içermeyen en fazla 2-3 cümle olsun."
        )
        if include_memory:
            context_summary = self.memory_db.build_context_summary()
            if context_summary:
                system_prompt += f"\n\nOrtak Hafıza Özeti:\n{context_summary}"

        last_error = "Gemini sunucusuna ulaşılamadı."
        async with httpx.AsyncClient(timeout=18.0) as client:
            for model in self.DEFAULT_MODELS:
                ok, text = await self._call_model(client, model, key, system_prompt, prompt)
                if ok:
                    return True, text
                last_error = text
                if not any(code in text for code in ("404", "429", "503", "Timeout", "timeout")):
                    return False, last_error

            for discovered in await self._discover_flash_models(client, key):
                if discovered in self.DEFAULT_MODELS:
                    continue
                ok, text = await self._call_model(client, discovered, key, system_prompt, prompt)
                if ok:
                    return True, text
                last_error = text
        return False, last_error

    @classmethod
    async def _call_model(
        cls,
        client: httpx.AsyncClient,
        model: str,
        key: str,
        system_prompt: str,
        user_prompt: str,
    ) -> tuple[bool, str]:
        url = f"{cls.BASE_URL}/models/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 1024},
        }
        try:
            resp = await client.post(url, json=payload, headers={"x-goog-api-key": key})
            if resp.status_code >= 400:
                data = resp.json() if resp.text else {}
                msg = data.get("error", {}).get("message", f"HTTP {resp.status_code}")
                return False, f"HTTP {resp.status_code}: {msg}"
            text = cls._extract_text(resp.json())
            return (True, text) if text else (False, "Gemini boş yanıt döndürdü.")
        except httpx.HTTPError as exc:
            return False, f"Ağ hatası: {type(exc).__name__}"

    @classmethod
    async def _discover_flash_models(cls, client: httpx.AsyncClient, key: str) -> list[str]:
        try:
            resp = await client.get(f"{cls.BASE_URL}/models", headers={"x-goog-api-key": key})
            if resp.status_code >= 400:
                return []
            models = resp.json().get("models", [])
            found: list[str] = []
            for m in models:
                name = str(m.get("name", "")).removeprefix("models/")
                methods = m.get("supportedGenerationMethods", [])
                if "flash" in name.lower() and "generateContent" in methods:
                    found.append(name)
            return found
        except httpx.HTTPError:
            return []

    @staticmethod
    def _extract_text(data: dict) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(
            str(p.get("text", ""))
            for p in parts
            if not p.get("thought", False)
        )
        return text.replace("*", "").replace("#", "").strip()
