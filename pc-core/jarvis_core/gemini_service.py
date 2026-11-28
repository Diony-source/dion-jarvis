"""Async Gemini Flash client injected with shared PC/Phone SQLite memory."""

from __future__ import annotations

import httpx

from jarvis_core.memory_db import MemoryDb


class GeminiService:
    """Calls Gemini Flash REST API using the user's own free API key."""

    def __init__(self, memory_db: MemoryDb) -> None:
        self.memory_db = memory_db

    async def ask(self, api_key: str, user_name: str, prompt: str) -> str:
        key = api_key.strip()
        if not key or key == "BURAYA_GEMINI_API_KEY_YAZIN":
            return "Gemini API anahtarı ayarlı değil. PC panelindeki Ayarlar'dan ücretsiz anahtarını ekle."

        context_summary = self.memory_db.build_context_summary()
        system_prompt = (
            f"Sen {user_name} adlı kullanıcının evdeki Windows bilgisayarı ve Android telefonunu "
            "ortak yöneten Tony Stark tarzı Türkçe kişisel asistanı Jarvis'sin. "
            "Yanıtların kısa, net, doğal Türkçe, sesli okunmaya uygun, markdown ve emoji içermeyen en fazla 2-3 cümle olsun."
        )
        if context_summary:
            system_prompt += f"\n\nOrtak Hafıza Özeti:\n{context_summary}"

        models = ["gemini-2.5-flash", "gemini-2.0-flash"]
        last_error = "Gemini sunucusuna ulaşılamadı."
        async with httpx.AsyncClient(timeout=18.0) as client:
            for model in models:
                ok, text = await self._call_model(client, model, key, system_prompt, prompt)
                if ok:
                    return text
                last_error = text
                if "404" not in text:
                    break
        return last_error

    async def test_connection(self, api_key: str) -> tuple[bool, str]:
        key = api_key.strip()
        if not key or key == "BURAYA_GEMINI_API_KEY_YAZIN":
            return False, "Önce geçerli bir Gemini API anahtarı girin."
        async with httpx.AsyncClient(timeout=15.0) as client:
            return await self._call_model(
                client,
                "gemini-2.5-flash",
                key,
                "Sen kısa test yanıtı veren asistansın.",
                "Sadece 'Bağlantı başarılı, PC Jarvis hazır.' yaz.",
            )

    @staticmethod
    async def _call_model(
        client: httpx.AsyncClient,
        model: str,
        key: str,
        system_prompt: str,
        user_prompt: str,
    ) -> tuple[bool, str]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 220},
        }
        try:
            resp = await client.post(url, json=payload)
            if resp.status_code >= 400:
                data = resp.json() if resp.text else {}
                msg = data.get("error", {}).get("message", f"HTTP {resp.status_code}")
                return False, f"HTTP {resp.status_code}: {msg}"
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return False, "Gemini boş yanıt döndürdü."
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts).replace("*", "").replace("#", "").strip()
            return (True, text) if text else (False, "Gemini boş metin döndürdü.")
        except httpx.HTTPError as exc:
            return False, f"Ağ hatası: {type(exc).__name__}"
