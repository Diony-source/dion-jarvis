"""REST endpoints for TeamViewer-style pairing, PIN rotation, and optional live PC screen peek."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.pair_relay import PairRelayService
from jarvis_core.screen_vision import capture_monitor_by_index


class PairClaimBody(BaseModel):
    envelope: str


def create_pair_router(config_store: ConfigStore, bridge: BridgeHub, relay: PairRelayService) -> APIRouter:
    router = APIRouter()

    @router.post("/api/pair/claim")
    async def pair_claim(body: PairClaimBody) -> dict[str, Any]:
        resp_env = relay.handle_pair_claim_envelope(body.envelope)
        if not resp_env:
            raise HTTPException(status_code=403, detail="Jarvis ID veya 6 haneli şifre hatalı.")
        return {"ok": True, "envelope": resp_env}

    @router.post("/api/pair/rotate-pin")
    async def rotate_pin() -> dict[str, Any]:
        pin = config_store.rotate_pair_pin()
        relay.notify_pin_rotated()
        await bridge.broadcast_hud({"type": "status_changed"})
        return {"ok": True, "jarvis_id": config_store.formatted_jarvis_id(), "pair_pin": pin}

    @router.get("/api/screen/peek")
    async def screen_peek(
        monitor: int = Query(default=1, ge=1, le=4),
        authorization: str | None = Header(default=None),
    ) -> Response:
        token = (authorization or "").replace("Bearer ", "").strip()
        if not bridge.verify_token(token, config_store.config.pair_token):
            raise HTTPException(status_code=401, detail="Yetkisiz erişim.")
        jpeg, _ = capture_monitor_by_index(monitor, max_width=960, quality=68)
        if not jpeg:
            raise HTTPException(status_code=503, detail="Ekran görüntüsü alınamadı.")
        return Response(content=jpeg, media_type="image/jpeg")

    return router
