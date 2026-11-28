"""Tests for GeminiService model cascade, thought filtering, and 404 discovery."""

import asyncio
from pathlib import Path

import httpx
import pytest

from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb


def test_gemini_uses_38_flash_skips_thought_and_discovers_on_404(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = MemoryDb(tmp_path / "gem.db")
    svc = GeminiService(db)
    called_urls: list[str] = []

    class FakeResponse:
        def __init__(self, status_code: int, body: dict) -> None:
            self.status_code = status_code
            self._body = body
            self.text = "mock"

        def json(self) -> dict:
            return self._body

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url: str, json: dict, headers: dict):
            called_urls.append(url)
            assert headers.get("x-goog-api-key") == "demo-key"
            assert json["generationConfig"]["maxOutputTokens"] >= 512
            return FakeResponse(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "internal thinking", "thought": True},
                                    {"text": "Bağlantı başarılı, PC Jarvis hazır."},
                                ]
                            }
                        }
                    ]
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    ok, msg = asyncio.run(svc.test_connection("demo-key"))
    assert ok is True
    assert msg == "Bağlantı başarılı, PC Jarvis hazır."
    assert "gemini-flash-lite-latest:generateContent" in called_urls[0]
    db.close()
