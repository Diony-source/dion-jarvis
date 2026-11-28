"""Zero-install LAN UDP discovery + bidirectional E2EE Cloud Relay (phone <-> PC link)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import socket
import threading
import time
from typing import Any, Awaitable, Callable

import httpx
import websockets

from jarvis_core.config_store import ConfigStore
from jarvis_core.pair_crypto import decrypt_packet, derive_pair_topic, derive_relay_topics, encrypt_packet, format_jarvis_id
from jarvis_core.screen_vision import capture_monitor_by_index

logger = logging.getLogger("jarvis.pairrelay")
UDP_DISCOVERY_PORT = 8766


class PairRelayService:
    """Runs LAN UDP discovery, E2EE pairing rendezvous, and bidirectional E2EE cloud relay bridge."""

    def __init__(
        self,
        config_store: ConfigStore,
        bridge: Any,
        on_pc_command: Callable[[str, str], Awaitable[dict[str, Any]]],
    ) -> None:
        self.config_store = config_store
        self.bridge = bridge
        self.on_pc_command = on_pc_command
        self._stop = False
        self._pair_restart = False
        self._udp_sock: socket.socket | None = None
        self._fail_timestamps: list[float] = []
        self._tasks: list[asyncio.Task[Any]] = []
        self._last_relay_seen: float = 0.0
        self._relay_device: str = ""
        self.bridge.attach_relay(self.send_to_phone_via_relay, self.relay_status)

    def is_relay_active(self) -> bool:
        return (time.monotonic() - self._last_relay_seen) < 180.0

    def relay_status(self) -> tuple[bool, str]:
        return self.is_relay_active(), self._relay_device

    def notify_pin_rotated(self) -> None:
        self._pair_restart = True

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._stop = False
        threading.Thread(target=self._run_udp_discovery, daemon=True).start()
        self._tasks = [
            loop.create_task(self._run_pairing_ws_loop()),
            loop.create_task(self._run_device_relay_loop()),
        ]

    def stop(self) -> None:
        self._stop = True
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()
        if self._udp_sock:
            try:
                self._udp_sock.close()
            except OSError:
                pass

    def build_welcome_bundle(self, phone_api_key: str = "") -> dict[str, Any]:
        cfg = self.config_store.config
        if not cfg.gemini_api_key and phone_api_key.strip() and phone_api_key.strip() != "BURAYA_GEMINI_API_KEY_YAZIN":
            cfg = self.config_store.update(gemini_api_key=phone_api_key.strip())
        return {
            "kind": "pair_welcome",
            "user_name": cfg.user_name,
            "gemini_api_key": cfg.gemini_api_key,
            "pc_jarvis_id": cfg.jarvis_id,
            "pc_lan_host": self.config_store.detect_lan_ip(),
            "pc_tailscale_host": self.config_store.detect_tailscale_ip(),
            "pc_port": cfg.port,
            "pair_token": cfg.pair_token,
        }

    def handle_pair_claim_envelope(self, raw_envelope: str) -> str | None:
        now = time.monotonic()
        self._fail_timestamps = [t for t in self._fail_timestamps if (now - t) < 60.0]
        if len(self._fail_timestamps) >= 5:
            return None
        cfg = self.config_store.config
        secret = f"{cfg.jarvis_id}:{cfg.pair_pin}"
        obj = decrypt_packet(raw_envelope, secret, salt_label="pair")
        if not obj or obj.get("kind") != "pair_hello":
            self._fail_timestamps.append(now)
            return None
        self._last_relay_seen = time.monotonic()
        self._relay_device = str(obj.get("device_id", "android"))
        bundle = self.build_welcome_bundle(str(obj.get("gemini_api_key", "")))
        return encrypt_packet(bundle, secret, salt_label="pair")

    async def send_to_phone_via_relay(self, frame: dict[str, Any]) -> bool:
        cfg = self.config_store.config
        if not cfg.pair_token:
            return False
        _, dn_topic = derive_relay_topics(cfg.pair_token)
        env = encrypt_packet(frame, cfg.pair_token, "relay")
        try:
            await self._post_ntfy(dn_topic, env, as_blob=len(env) > 3500)
            return True
        except Exception as exc:
            logger.debug("Cloud phone send skipped: %s", exc)
            return False

    def _run_udp_discovery(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", UDP_DISCOVERY_PORT))
            sock.settimeout(1.2)
            self._udp_sock = sock
        except OSError as exc:
            logger.debug("UDP discovery bind skipped: %s", exc)
            return

        while not self._stop:
            try:
                data, addr = sock.recvfrom(512)
                if data.decode("utf-8", errors="ignore").strip() == "JARVIS_DISCOVER_V1":
                    cfg = self.config_store.config
                    reply = json.dumps({
                        "jarvis_id": format_jarvis_id(cfg.jarvis_id),
                        "lan_host": self.config_store.detect_lan_ip(),
                        "port": cfg.port,
                        "pc_name": socket.gethostname(),
                    })
                    sock.sendto(reply.encode("utf-8"), addr)
            except socket.timeout:
                continue
            except OSError:
                break

    async def _post_ntfy(self, topic: str, data: str, as_blob: bool = False) -> None:
        headers = {"Filename": "jarvis.enc"} if as_blob else {}
        async with httpx.AsyncClient(timeout=6.0) as client:
            await client.post(f"https://ntfy.sh/{topic}", content=data.encode("utf-8"), headers=headers)

    async def _run_pairing_ws_loop(self) -> None:
        while not self._stop:
            cfg = self.config_store.config
            topic = derive_pair_topic(cfg.jarvis_id, cfg.pair_pin)
            self._pair_restart = False
            try:
                async with websockets.connect(f"wss://ntfy.sh/{topic}/ws", ping_interval=25, open_timeout=6) as ws:
                    while not self._stop and not self._pair_restart:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=1.5)
                        except asyncio.TimeoutError:
                            continue
                        evt = json.loads(raw)
                        if evt.get("event") != "message":
                            continue
                        msg = str(evt.get("message", "")).strip()
                        if not msg:
                            continue
                        resp_env = self.handle_pair_claim_envelope(msg)
                        if resp_env:
                            await self._post_ntfy(topic, resp_env)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Cloud pairing ws retry: %s", exc)
                await asyncio.sleep(3.5)

    async def _run_device_relay_loop(self) -> None:
        while not self._stop:
            cfg = self.config_store.config
            up_topic, dn_topic = derive_relay_topics(cfg.pair_token)
            try:
                async with websockets.connect(f"wss://ntfy.sh/{up_topic}/ws", ping_interval=25, open_timeout=6) as ws:
                    while not self._stop:
                        raw = await ws.recv()
                        evt = json.loads(raw)
                        if evt.get("event") != "message":
                            continue
                        msg = str(evt.get("message", "")).strip()
                        if not msg:
                            continue
                        obj = decrypt_packet(msg, cfg.pair_token, salt_label="relay")
                        if not obj:
                            continue
                        self._last_relay_seen = time.monotonic()
                        await self._handle_relay_payload(obj, cfg.pair_token, dn_topic)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Cloud device relay retry: %s", exc)
                await asyncio.sleep(4.0)

    async def _handle_relay_payload(self, obj: dict[str, Any], token: str, dn_topic: str) -> None:
        mtype = obj.get("type")
        req_id = str(obj.get("request_id", ""))
        if mtype == "phone_heartbeat":
            self._relay_device = str(obj.get("device_id", self._relay_device or "android"))
            await self.bridge.broadcast_hud({"type": "status_changed", "phone_connected": True})
        elif mtype == "phone_action_result":
            self.bridge.resolve_phone_rpc(obj)
        elif mtype == "sync_memory":
            cnt = self.bridge._ingest_sync_items(obj.get("items", []), source="phone:relay")
            env = encrypt_packet({"type": "sync_ack", "request_id": req_id, "count": cnt}, token, "relay")
            await self._post_ntfy(dn_topic, env)
            await self.bridge.broadcast_hud({"type": "memory_updated"})
        elif mtype == "pc_command":
            res = await self.on_pc_command(str(obj.get("text", "")), "phone:relay")
            env = encrypt_packet({"type": "pc_command_result", "request_id": req_id, **res}, token, "relay")
            await self._post_ntfy(dn_topic, env)
            await self.bridge.broadcast_hud({"type": "memory_updated"})
        elif mtype == "pc_screen_peek":
            mon = int(obj.get("monitor", 1) or 1)
            jpeg, _ = capture_monitor_by_index(mon, max_width=800, quality=58)
            b64 = base64.b64encode(jpeg).decode("ascii") if jpeg else ""
            env = encrypt_packet({"type": "pc_screen_peek_result", "request_id": req_id, "monitor": mon, "jpeg_b64": b64}, token, "relay")
            await self._post_ntfy(dn_topic, env, as_blob=len(env) > 3500)
