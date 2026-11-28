"""Sub-second Gemini Flash client supporting text and multimodal audio+screen."""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx

from jarvis_core.memory_db import MemoryDb


class GeminiService:
    """Calls Gemini Flash REST API with fast-first cascade and multimodal voice."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
    DEFAULT_MODELS = ("gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.8-flash")

    def __init__(self, memory_db: MemoryDb) -> None:
        self.memory_db = memory_db

    async def ask(self, api_key: str, user_name: str, prompt: str) -> str:
        _, text = await self._ask_with_status(api_key, user_name, prompt)
        return text

    async def test_connection(self, api_key: str) -> tuple[bool, str]:
        return await self._ask_with_status(
            api_key=api_key,
            user_name="Kullanıcı",
            prompt="Sadece 'Bağlantı başarılı, PC Jarvis hazır.' yaz.",
            include_memory=False,
        )

    async def ask_multimodal_voice(
        self,
        api_key: str,
        user_name: str,
        wav_bytes: bytes,
        screenshot_jpeg: bytes | None = None,
    ) -> dict[str, Any]:
        key = api_key.strip()
        if not key or key == "BURAYA_GEMINI_API_KEY_YAZIN":
            return {"transcript": "", "route_command": "", "point_norm": None, "reply": "Gemini API anahtarı ayarlı değil."}

        context_summary = self.memory_db.build_context_summary()
        sys_prompt = (
            f"Sen {user_name} adlı kullanıcının masasındaki Tony Stark tarzı Türkçe asistanı Jarvis'sin. "
            "Kullanıcının sesini dinle, varsa ekran görüntüsüne (mavi imleç halkası kullanıcının baktığı yeri gösterir) bak "
            "ve SADECE şu JSON şemasında dön:\n"
            '{"transcript":"kullanıcının Türkçe sözü","route_command":"","point_norm":null,"reply":"doğal 1-2 cümle Türkçe yanıt"}\n'
            "- Eğer kullanıcı şunlardan birini istiyorsa route_command alanını birebir Türkçe komut olarak doldur, değilse boş bırak:\n"
            "  * Not/Görev: 'Not al ...', 'Görev ekle ...', 'notlarımı oku', 'görevlerimi oku'\n"
            "  * Telefon/WhatsApp: '<kişi> hoparlörde ara', 'son WhatsApp mesajını oku', 'WhatsApp\\'tan cevap yaz ...'\n"
            "  * PC/Güvenlik: 'bilgisayarda <uygulama> aç', 'dosya ara ...', 'bilgisayarı X dakika sonra kapat', 'komut çalıştır ...', 'sistem durumu', 'onayla', 'iptal'\n"
            "- Eğer kullanıcı ekranda bir düğme/yer soruyorsa ('nereye tıklayayım', 'göster') point_norm alanına [x, y] (0..1000 arası) yaz.\n"
            "- reply alanına markdown/emoji koyma, sesli okunacak net cümleler yaz."
        )
        if context_summary:
            sys_prompt += f"\n\nOrtak Hafıza:\n{context_summary}"

        parts: list[dict[str, Any]] = [
            {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav_bytes).decode("ascii")}},
        ]
        if screenshot_jpeg:
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(screenshot_jpeg).decode("ascii")}})
        parts.append({"text": "Ses kaydını çözümle ve JSON yanıtı ver."})

        payload = {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": 0.25, "maxOutputTokens": 420, "responseMimeType": "application/json"},
        }
        ok, raw = await self._execute_cascade(key, payload)
        if not ok:
            return {"transcript": "", "route_command": "", "point_norm": None, "reply": raw}
        return self._parse_voice_json(raw)

    async def _ask_with_status(
        self,
        api_key: str,
        user_name: str,
        prompt: str,
        include_memory: bool = True,
    ) -> tuple[bool, str]:
        key = api_key.strip()
        if not key or key == "BURAYA_GEMINI_API_KEY_YAZIN":
            return False, "Gemini API anahtarı ayarlı değil. Ayarlar'dan ücretsiz anahtarını ekle."

        sys_prompt = (
            f"Sen {user_name} adlı kullanıcının evdeki Windows bilgisayarı ve Android telefonunu "
            "ortak yöneten Türkçe kişisel asistanı Jarvis'sin. Yanıtların kısa, net, markdown ve emoji içermeyen 1-3 cümle olsun."
        )
        if include_memory:
            ctx = self.memory_db.build_context_summary()
            if ctx:
                sys_prompt += f"\n\nOrtak Hafıza Özeti:\n{ctx}"

        payload = {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 512},
        }
        return await self._execute_cascade(key, payload)

    async def _execute_cascade(self, key: str, payload: dict[str, Any]) -> tuple[bool, str]:
        last_error = "Gemini sunucusuna ulaşılamadı."
        async with httpx.AsyncClient(timeout=8.5) as client:
            for model in self.DEFAULT_MODELS:
                ok, text = await self._post_generate(client, model, key, payload)
                if ok:
                    return True, text
                last_error = text
                if not any(code in text for code in ("404", "429", "503", "Timeout", "timeout")):
                    return False, last_error
            for discovered in await self._discover_flash_models(client, key):
                if discovered in self.DEFAULT_MODELS:
                    continue
                ok, text = await self._post_generate(client, discovered, key, payload)
                if ok:
                    return True, text
                last_error = text
        return False, last_error

    @classmethod
    async def _post_generate(cls, client: httpx.AsyncClient, model: str, key: str, payload: dict[str, Any]) -> tuple[bool, str]:
        try:
            resp = await client.post(
                f"{cls.BASE_URL}/models/{model}:generateContent",
                json=payload,
                headers={"x-goog-api-key": key},
            )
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
            out: list[str] = []
            for m in resp.json().get("models", []):
                name = str(m.get("name", "")).removeprefix("models/")
                if "flash" in name.lower() and "generateContent" in m.get("supportedGenerationMethods", []):
                    out.append(name)
            return out
        except httpx.HTTPError:
            return []

    @staticmethod
    def _extract_text(data: dict[str, Any]) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(str(p.get("text", "")) for p in parts if not p.get("thought", False))
        return text.replace("*", "").replace("#", "").strip()

    @staticmethod
    def _parse_voice_json(raw: str) -> dict[str, Any]:
        try:
            obj = json.loads(raw)
            point = obj.get("point_norm")
            valid_pt = point if isinstance(point, list) and len(point) == 2 else None
            return {
                "transcript": str(obj.get("transcript", "")).strip(),
                "route_command": str(obj.get("route_command", "")).strip(),
                "point_norm": valid_pt,
                "reply": str(obj.get("reply", "")).strip() or "Anlayamadım.",
            }
        except (ValueError, TypeError):
            return {"transcript": "", "route_command": "", "point_norm": None, "reply": raw}
