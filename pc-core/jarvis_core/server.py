"""FastAPI server exposing the Obsidian PC HUD, REST endpoints, WS Bridge & Browser Bridge."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from jarvis_core.audio_routes import create_audio_router
from jarvis_core.brain_engine import warm_up_local_brain
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_bridge import browser_bridge
from jarvis_core.config_store import ConfigStore
from jarvis_core.desktop_agent import run_agent_turn, set_ui_progress_hook
from jarvis_core.gemini_service import GeminiService
from jarvis_core.live_tracker import live_tracker
from jarvis_core.local_stt import transcribe_wav_bytes
from jarvis_core.memory_db import MemoryDb
from jarvis_core.ota_routes import create_ota_router
from jarvis_core.pair_relay import PairRelayService
from jarvis_core.pair_routes import create_pair_router
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.spotify_api import is_spotify_connected
from jarvis_core.spotify_routes import create_spotify_router
from jarvis_core.turkish_router import TurkishRouter
from jarvis_core.voice_engine import PcVoiceEngine
from jarvis_core.watcher_service import watcher_service

logger = logging.getLogger("jarvis.server")
PC_CORE_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PC_CORE_ROOT / "web"
ASSETS_DIR = PC_CORE_ROOT.parent / "app" / "src" / "main" / "assets"

config_store = ConfigStore(PC_CORE_ROOT / "data")
memory_db = MemoryDb(PC_CORE_ROOT / "data" / "jarvis_memory.db")
executor = PcExecutor()
gemini = GeminiService(memory_db)
bridge = BridgeHub(memory_db)
router = TurkishRouter(config_store, memory_db, executor, gemini, bridge)
pair_relay = PairRelayService(config_store, bridge, lambda txt, src: router.handle(txt, source=src))
ui_event_hook = None


async def _handle_routed_voice(cmd: str, source: str) -> dict[str, Any]:
    res = await router.handle(cmd, source=source)
    await bridge.broadcast_hud({"type": "memory_updated"})
    return res


async def run_voice_agent_turn(wav_bytes: bytes | None, prefilled_text: str) -> dict[str, Any]:
    txt = prefilled_text.strip()
    if not txt and wav_bytes:
        txt = transcribe_wav_bytes(wav_bytes, model_name=config_store.config.stt_model)
    res = await (router.handle(txt, source="pc-voice") if txt else run_agent_turn(wav_bytes, "", "pc-voice", config_store, memory_db, executor, gemini, bridge))
    await bridge.broadcast_hud({"type": "memory_updated"})
    return {**res, "transcript": txt or str(res.get("transcript") or "")}


def _dispatch_ui_event(payload: dict[str, Any]) -> None:
    if ui_event_hook is not None:
        ui_event_hook(payload)


voice_engine = PcVoiceEngine(
    assets_dir=ASSETS_DIR, config_store=config_store, memory_db=memory_db,
    gemini=gemini, on_route_command=_handle_routed_voice, on_ui_event=_dispatch_ui_event,
)
set_ui_progress_hook(_dispatch_ui_event)
watcher_service.set_notifier(lambda msg: _dispatch_ui_event({"phase": "idle", "status": "Hazır", "reply": msg}))


@asynccontextmanager
async def lifespan(_: FastAPI):
    loop = asyncio.get_running_loop()
    voice_engine.bind_loop(loop)
    if config_store.config.pc_voice_enabled:
        voice_engine.start(loop)
    live_tracker.start()
    if config_store.config.phone_bridge_enabled:
        pair_relay.start(loop)
    asyncio.create_task(warm_up_local_brain(config_store.config))
    yield
    watcher_service.cancel_watch()
    pair_relay.stop()
    live_tracker.stop()
    voice_engine.stop()
    memory_db.close()


app = FastAPI(title="Dion Jarvis PC Core", version="0.22.0-beta", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
app.include_router(create_audio_router(config_store, voice_engine))
app.include_router(create_ota_router(PC_CORE_ROOT.parent))
app.include_router(create_pair_router(config_store, bridge, pair_relay))
app.include_router(create_spotify_router(config_store))


class CommandBody(BaseModel):
    text: str
    source: str = "pc-hud"


class SettingsBody(BaseModel):
    user_name: str | None = None; gemini_api_key: str | None = None; groq_api_key: str | None = None; spotify_client_id: str | None = None
    ai_provider: str | None = None; ollama_model: str | None = None; stt_model: str | None = None
    wake_word_threshold: float | None = None; pc_voice_enabled: bool | None = None
    screen_vision_enabled: bool | None = None; wake_mode: str | None = None; speech_pause_seconds: float | None = None


class TestGeminiBody(BaseModel):
    gemini_api_key: str


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    cfg = config_store.config
    return {
        "user_name": cfg.user_name, "masked_api_key": config_store.masked_key(), "has_api_key": bool(cfg.gemini_api_key),
        "masked_groq_key": config_store.masked_groq_key(), "has_groq_key": bool(cfg.groq_api_key),
        "masked_spotify_id": config_store.masked_spotify_id(), "has_spotify": is_spotify_connected(config_store.data_dir, cfg.spotify_client_id),
        "ai_provider": cfg.ai_provider, "ollama_model": cfg.ollama_model, "stt_model": cfg.stt_model,
        "tailscale_ip": config_store.detect_tailscale_ip(), "lan_ip": config_store.detect_lan_ip(), "port": cfg.port,
        "pair_token": cfg.pair_token, "jarvis_id": config_store.formatted_jarvis_id(), "pair_pin": cfg.pair_pin,
        "phone_connected": bridge.is_phone_connected() or pair_relay.is_relay_active(),
        "browser_bridge_connected": browser_bridge.is_connected(), "connected_devices": bridge.connected_devices(),
        "voice_running": voice_engine.running, "voice_status": voice_engine.status,
        "wake_word_threshold": cfg.wake_word_threshold, "screen_vision_enabled": cfg.screen_vision_enabled,
        "wake_mode": cfg.wake_mode, "speech_pause_seconds": cfg.speech_pause_seconds,
        "pending_action": router._pending_dict(), "notes": memory_db.list_notes(limit=20),
        "tasks": memory_db.list_tasks(include_done=True, limit=25), "facts": memory_db.list_facts(limit=30),
        "history": memory_db.recent_conversations(limit=20),
    }


@app.post("/api/command")
async def run_command(body: CommandBody) -> dict[str, Any]:
    result = await router.handle(body.text, source=body.source)
    await bridge.broadcast_hud({"type": "memory_updated"})
    return result


@app.post("/api/confirm/{action_id}")
async def confirm_action(action_id: str) -> dict[str, Any]:
    reply = executor.confirm_pending(action_id)
    memory_db.log_conversation("pc-hud", f"Onay ({action_id})", reply)
    await bridge.broadcast_hud({"type": "memory_updated"})
    return {"reply": reply, "pending": router._pending_dict()}

@app.post("/api/cancel/{action_id}")
async def cancel_action(action_id: str) -> dict[str, Any]:
    reply = executor.cancel_pending()
    memory_db.log_conversation("pc-hud", f"İptal ({action_id})", reply)
    await bridge.broadcast_hud({"type": "memory_updated"})
    return {"reply": reply, "pending": router._pending_dict()}

@app.post("/api/tasks/{task_id}/complete")
async def complete_task(task_id: int) -> dict[str, Any]:
    ok = memory_db.complete_task(task_id)
    await bridge.broadcast_hud({"type": "memory_updated"})
    return {"ok": ok}

@app.post("/api/settings")
async def update_settings(body: SettingsBody) -> dict[str, Any]:
    cfg = config_store.update(**body.model_dump(exclude_none=True))
    return {"ok": True, "user_name": cfg.user_name, "ai_provider": cfg.ai_provider, "ollama_model": cfg.ollama_model, "masked_api_key": config_store.masked_key(), "masked_groq_key": config_store.masked_groq_key(), "masked_spotify_id": config_store.masked_spotify_id()}

@app.post("/api/test-gemini")
async def test_gemini(body: TestGeminiBody) -> dict[str, Any]:
    ok, message = await gemini.test_connection(body.gemini_api_key)
    return {"ok": ok, "message": message}

@app.get("/api/export-phone-config")
async def export_phone_config() -> JSONResponse:
    return JSONResponse(content=config_store.export_phone_config(), headers={"Content-Disposition": 'attachment; filename="jarvis-config.json"'})

@app.post("/api/voice/toggle")
async def toggle_voice() -> dict[str, Any]:
    if voice_engine.running:
        voice_engine.stop()
        config_store.update(pc_voice_enabled=False)
        return {"running": False, "status": voice_engine.status}
    ok, status = voice_engine.start(asyncio.get_running_loop())
    config_store.update(pc_voice_enabled=ok)
    return {"running": ok, "status": status}

@app.post("/api/voice/listen")
async def listen_now() -> dict[str, Any]:
    voice_engine.bind_loop(asyncio.get_running_loop())
    voice_engine.listen_once_async()
    return {"ok": True}


@app.websocket("/ws/hud")
async def hud_ws(ws: WebSocket) -> None:
    await ws.accept()
    bridge.hud_sockets.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        bridge.hud_sockets.discard(ws)


@app.websocket("/ws/browser")
async def browser_ws(ws: WebSocket) -> None:
    origin = (ws.headers.get("origin") or "").lower()
    if origin and not (origin.startswith("chrome-extension://") or origin.startswith("moz-extension://") or "127.0.0.1" in origin or "localhost" in origin):
        await ws.close(code=4403)
        return
    await ws.accept()
    await browser_bridge.register(ws)
    try:
        while True:
            browser_bridge.handle_frame(await ws.receive_text())
    except (WebSocketDisconnect, Exception) as exc:
        logger.debug("Browser bridge disconnected: %s", exc)
    finally:
        browser_bridge.unregister(ws)


@app.websocket("/ws/device")
async def device_ws(ws: WebSocket, authorization: str | None = Header(default=None), device_id: str = "android-phone") -> None:
    token = (authorization or "").replace("Bearer ", "").strip() or ws.query_params.get("token", "")
    if not bridge.verify_token(token, config_store.config.pair_token):
        await ws.close(code=4401)
        return
    await ws.accept()
    await bridge.register_phone(device_id, ws)
    try:
        while True:
            raw = await ws.receive_text()
            await bridge.handle_phone_frame(device_id=device_id, ws=ws, raw_text=raw, on_pc_command=lambda txt, src: router.handle(txt, source=src))
    except (WebSocketDisconnect, Exception) as exc:
        logger.debug("Phone bridge disconnected: %s", exc)
        await bridge.unregister_phone(device_id)
