"""FastAPI router for Windows microphone and speaker discovery, selection, and audio test."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from jarvis_core.audio_io import list_input_devices, list_output_devices


class AudioSelectBody(BaseModel):
    input_device: int | None = None
    output_device: int | None = None


def create_audio_router(config_store: Any, voice_engine: Any) -> APIRouter:
    router = APIRouter(prefix="/api/audio", tags=["audio"])

    @router.get("/devices")
    async def get_devices() -> dict[str, Any]:
        return {
            "inputs": list_input_devices(),
            "outputs": list_output_devices(),
            "selected_input": config_store.config.input_device,
            "selected_output": config_store.config.output_device,
        }

    @router.post("/select")
    async def select_devices(body: AudioSelectBody) -> dict[str, Any]:
        cfg = config_store.update(input_device=body.input_device, output_device=body.output_device)
        return {"ok": True, "input_device": cfg.input_device, "output_device": cfg.output_device}

    @router.post("/test")
    async def test_audio() -> dict[str, Any]:
        voice_engine.speak_async(f"Merhaba {config_store.config.user_name}, ses ve mikrofon bağlantım aktif.")
        return {"ok": True}

    return router
