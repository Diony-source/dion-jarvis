"""Authenticated WebSocket + Cloud Relay hub bridging Windows PC Core and Android Phone."""

from __future__ import annotations

import asyncio
import hmac
import json
import uuid
from typing import Any, Awaitable, Callable

from fastapi import WebSocket

from jarvis_core.memory_db import MemoryDb


class BridgeHub:
    """Manages active Android phone WebSocket + E2EE Cloud Relay connections and HUD listeners."""

    def __init__(self, memory_db: MemoryDb) -> None:
        self.memory_db = memory_db
        self.phone_sockets: dict[str, WebSocket] = {}
        self.hud_sockets: set[WebSocket] = set()
        self.pending_phone_rpcs: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._relay_sender: Callable[[dict[str, Any]], Awaitable[bool]] | None = None
        self._relay_status: Callable[[], tuple[bool, str]] = lambda: (False, "")

    def attach_relay(
        self,
        sender: Callable[[dict[str, Any]], Awaitable[bool]],
        status_fn: Callable[[], tuple[bool, str]],
    ) -> None:
        self._relay_sender = sender
        self._relay_status = status_fn

    @staticmethod
    def verify_token(provided: str, expected: str) -> bool:
        if not provided or not expected:
            return False
        return hmac.compare_digest(provided.strip(), expected.strip())

    def is_phone_connected(self) -> bool:
        relay_ok, _ = self._relay_status()
        return len(self.phone_sockets) > 0 or relay_ok

    def connected_devices(self) -> list[str]:
        devs = list(self.phone_sockets.keys())
        relay_ok, relay_dev = self._relay_status()
        if relay_ok:
            label = f"{relay_dev or 'android'} (bulut)"
            if label not in devs:
                devs.append(label)
        return devs

    def resolve_phone_rpc(self, data: dict[str, Any]) -> None:
        req_id = str(data.get("request_id", ""))
        fut = self.pending_phone_rpcs.get(req_id)
        if fut and not fut.done():
            fut.set_result(data)

    async def register_phone(self, device_id: str, ws: WebSocket) -> None:
        self.phone_sockets[device_id] = ws
        await self.broadcast_hud({"type": "status_changed", "phone_connected": True})

    async def unregister_phone(self, device_id: str) -> None:
        self.phone_sockets.pop(device_id, None)
        await self.broadcast_hud({"type": "status_changed", "phone_connected": self.is_phone_connected()})

    async def broadcast_hud(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        raw = json.dumps(payload, ensure_ascii=False)
        for ws in list(self.hud_sockets):
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.hud_sockets.discard(ws)

    async def send_phone_action(self, action: str, payload: dict[str, Any], timeout: float = 14.0) -> str:
        req_id = uuid.uuid4().hex[:10]
        frame = {"type": "phone_action", "request_id": req_id, "action": action, "payload": payload}
        loop = asyncio.get_running_loop()

        if self.phone_sockets:
            device_id, ws = next(iter(self.phone_sockets.items()))
            fut: asyncio.Future[dict[str, Any]] = loop.create_future()
            self.pending_phone_rpcs[req_id] = fut
            try:
                await ws.send_text(json.dumps(frame, ensure_ascii=False))
                result = await asyncio.wait_for(fut, timeout=timeout)
                return str(result.get("reply") or "Telefon komutu işledi.")
            except asyncio.TimeoutError:
                return "Telefon yanıt vermekte gecikti."
            except Exception as exc:
                await self.unregister_phone(device_id)
                return f"Telefon bağlantısı kesildi: {type(exc).__name__}"
            finally:
                self.pending_phone_rpcs.pop(req_id, None)

        if self._relay_sender is not None:
            fut = loop.create_future()
            self.pending_phone_rpcs[req_id] = fut
            try:
                sent = await self._relay_sender(frame)
                if sent:
                    result = await asyncio.wait_for(fut, timeout=timeout)
                    return str(result.get("reply") or "Telefon komutu işledi.")
            except asyncio.TimeoutError:
                return "Telefon yanıt vermedi; telefondaki Jarvis uygulamasının açık olduğundan emin ol."
            except Exception:
                pass
            finally:
                self.pending_phone_rpcs.pop(req_id, None)

        return "Telefon şu an bağlı değil. Telefondaki Jarvis uygulamasında Eşleştirme & Kalkanın açık olduğundan emin ol."

    async def handle_phone_frame(
        self,
        device_id: str,
        ws: WebSocket,
        raw_text: str,
        on_pc_command: Callable[[str, str], Awaitable[dict[str, Any]]],
    ) -> None:
        data = json.loads(raw_text)
        msg_type = data.get("type")

        if msg_type == "sync_memory":
            count = self._ingest_sync_items(data.get("items", []), source=f"phone:{device_id}")
            await ws.send_text(json.dumps({"type": "sync_ack", "count": count}))
            await self.broadcast_hud({"type": "memory_updated"})
            return

        if msg_type == "phone_action_result":
            self.resolve_phone_rpc(data)
            return

        if msg_type == "pc_command":
            req_id = str(data.get("request_id", ""))
            text = str(data.get("text", "")).strip()
            outcome = await on_pc_command(text, f"phone:{device_id}")
            await ws.send_text(
                json.dumps(
                    {"type": "pc_command_result", "request_id": req_id, **outcome},
                    ensure_ascii=False,
                )
            )
            await self.broadcast_hud({"type": "memory_updated"})

    def _ingest_sync_items(self, items: list[dict[str, Any]], source: str) -> int:
        saved = 0
        for item in items:
            kind = item.get("kind")
            ts = int(item.get("timestamp", 0) or 0) or None
            if kind == "note" and item.get("text"):
                self.memory_db.add_note(str(item["text"]), source=source, created_at=ts)
                saved += 1
            elif kind == "task" and item.get("text"):
                self.memory_db.add_task(str(item["text"]), source=source, created_at=ts)
                saved += 1
            elif kind == "log" and item.get("text"):
                self.memory_db.log_conversation(
                    source=source,
                    user_text=str(item.get("text", "")),
                    jarvis_reply=str(item.get("reply", "")),
                    created_at=ts,
                )
                saved += 1
        return saved
