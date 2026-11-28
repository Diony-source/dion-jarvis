"""Sub-second Gemini Flash client with structured tools, auto-memory, and Ollama fallback."""

from __future__ import annotations

import base64
import json
import logging
from typing import Any

import httpx

from jarvis_core.memory_db import MemoryDb
from jarvis_core.ollama_fallback import try_local_ollama

logger = logging.getLogger("jarvis.gemini")


class GeminiService:
    """Calls Gemini Flash REST API with fast cascade, cognitive memory, and local Ollama backup."""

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
        active_window: str = "",
    ) -> dict[str, Any]:
        return await self._ask_structured_impl(
            api_key=api_key,
            user_name=user_name,
            prompt="Ses kaydını çözümle ve JSON yanıtı ver.",
            wav_bytes=wav_bytes,
            screenshot_jpeg=screenshot_jpeg,
            active_window=active_window,
        )

    async def ask_structured(
        self,
        api_key: str,
        user_name: str,
        prompt: str,
        screenshot_jpeg: bytes | None = None,
        active_window: str = "",
    ) -> dict[str, Any]:
        return await self._ask_structured_impl(
            api_key=api_key,
            user_name=user_name,
            prompt=prompt,
            wav_bytes=None,
            screenshot_jpeg=screenshot_jpeg,
            active_window=active_window,
        )

    async def _ask_structured_impl(
        self,
        api_key: str,
        user_name: str,
        prompt: str,
        wav_bytes: bytes | None,
        screenshot_jpeg: bytes | None,
        active_window: str,
    ) -> dict[str, Any]:
        key = api_key.strip()
        if not key or key == "BURAYA_GEMINI_API_KEY_YAZIN":
            local_reply = await try_local_ollama(user_name, prompt)
            return self._empty_result(local_reply or "Gemini API anahtarı ayarlı değil.")

        ctx = self.memory_db.build_context_summary(prompt)
        win_line = f"\nAktif Pencere: {active_window}" if active_window else ""
        sys_prompt = (
            f"Sen {user_name} adlı kullanıcının Windows PC ve Android telefonunu yöneten Tony Stark tarzı Türkçe asistanı Jarvis'sin. "
            "SADECE şu JSON şemasında dön:\n"
            '{"transcript":"","route_commands":[],"screen_action":"none","point_norm":null,"remember_facts":[],"reply":""}\n'
            "- transcript: ses varsa kullanıcının söylediği Türkçe cümle, yoksa boş.\n"
            "- route_commands: 0..3 arası kesin eylem komutu ('spotify\\'dan <şarkı> çal', 'youtube\\'dan <video> aç', "
            "'müziği durdur', 'sonraki şarkı', 'Not al ...', 'Görev ekle ...', '<kişi> hoparlörde ara', "
            "'son WhatsApp mesajını oku', 'WhatsApp\\'tan cevap yaz ...', 'bilgisayarda <uygulama> aç', 'brifing ver').\n"
            "- screen_action & point_norm: Kullanıcı ekranındaki bir öğeyi/videoyu açmanı veya tıklamanı istiyorsa "
            "görüntüdeki merkezini [x, y] (0..1000) bul, screen_action='click' (masaüstü simgesi ise 'double_click') yaz ve route_commands'ı boş bırak. "
            "Sadece yer göster diyorsa screen_action='point' yap.\n"
            "- remember_facts: Kullanıcının paylaştığı fikir, düşünce, tercih, alışkanlık, proje veya hedef varsa "
            '[{"key":"kisa_konu","value":"net Türkçe özet"}] olarak OTOMATİK çıkar.\n'
            "- reply: markdown ve emoji içermeyen 1-2 cümle doğal Türkçe yanıt."
        ) + win_line
        if ctx:
            sys_prompt += f"\n\nİkinci Beyin (Ortak Hafıza):\n{ctx}"

        parts: list[dict[str, Any]] = []
        if wav_bytes:
            parts.append({"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav_bytes).decode("ascii")}})
        if screenshot_jpeg:
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(screenshot_jpeg).decode("ascii")}})
        parts.append({"text": prompt})

        payload = {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": 0.25, "maxOutputTokens": 512, "responseMimeType": "application/json"},
        }
        ok, raw = await self._execute_cascade(key, payload)
        if not ok:
            local_reply = await try_local_ollama(user_name, prompt) if wav_bytes is None else ""
            return self._empty_result(local_reply or raw)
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
            ctx = self.memory_db.build_context_summary(prompt)
            if ctx:
                sys_prompt += f"\n\nOrtak Hafıza Özeti:\n{ctx}"

        payload = {
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 512},
        }
        ok, text = await self._execute_cascade(key, payload)
        if not ok and include_memory:
            local_reply = await try_local_ollama(user_name, prompt)
            if local_reply:
                return True, local_reply
        return ok, text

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
    def _empty_result(reply: str) -> dict[str, Any]:
        return {
            "transcript": "",
            "route_command": "",
            "route_commands": [],
            "screen_action": "none",
            "point_norm": None,
            "remember_facts": [],
            "reply": reply,
        }

    @staticmethod
    def _parse_voice_json(raw: str) -> dict[str, Any]:
        try:
            obj = json.loads(raw)
            point = obj.get("point_norm")
            valid_pt = point if isinstance(point, list) and len(point) == 2 else None
            cmds = [str(c).strip() for c in (obj.get("route_commands") or []) if str(c).strip()]
            single = str(obj.get("route_command", "")).strip()
            if single and not cmds:
                cmds = [single]
            facts = [f for f in (obj.get("remember_facts") or []) if isinstance(f, dict)]
            return {
                "transcript": str(obj.get("transcript", "")).strip(),
                "route_command": cmds[0] if cmds else "",
                "route_commands": cmds,
                "screen_action": str(obj.get("screen_action", "none")).strip().lower(),
                "point_norm": valid_pt,
                "remember_facts": facts,
                "reply": str(obj.get("reply", "")).strip() or "Anlayamadım.",
            }
        except (ValueError, TypeError):
            return GeminiService._empty_result(raw)
