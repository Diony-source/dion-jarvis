"""PC Core configuration, Tailscale/LAN IP detection, and phone export."""

from __future__ import annotations

import json
import secrets
import socket
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class PcConfig:
    user_name: str = "Dion"
    gemini_api_key: str = ""
    port: int = 8765
    pair_token: str = ""
    wake_word_threshold: float = 0.18
    pc_voice_enabled: bool = True
    input_device: int | None = None
    output_device: int | None = None
    orb_size: str = "normal"
    screen_vision_enabled: bool = True
    wake_mode: str = "jarvis"
    speech_pause_seconds: float = 3.4


class ConfigStore:
    """Manages local PC configuration without leaking secrets to git."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.data_dir / "pc_config.json"
        self.config = self._load_or_create()

    def _load_or_create(self) -> PcConfig:
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                cfg = PcConfig(
                    user_name=str(raw.get("user_name", "Dion")).strip() or "Dion",
                    gemini_api_key=str(raw.get("gemini_api_key", "")).strip(),
                    port=int(raw.get("port", 8765)),
                    pair_token=str(raw.get("pair_token", "")).strip(),
                    wake_word_threshold=float(raw.get("wake_word_threshold", 0.18)),
                    pc_voice_enabled=bool(raw.get("pc_voice_enabled", True)),
                    input_device=raw.get("input_device"),
                    output_device=raw.get("output_device"),
                    orb_size=str(raw.get("orb_size", "normal")) if raw.get("orb_size") in ("normal", "small", "mini") else "normal",
                    screen_vision_enabled=bool(raw.get("screen_vision_enabled", True)),
                    wake_mode=str(raw.get("wake_mode", "jarvis")) if raw.get("wake_mode") in ("jarvis", "hey_jarvis", "both") else "jarvis",
                    speech_pause_seconds=max(1.5, min(6.0, float(raw.get("speech_pause_seconds", 3.4)))),
                )
                if not cfg.pair_token:
                    cfg.pair_token = secrets.token_hex(32)
                    self._save(cfg)
                return cfg
            except (OSError, ValueError, TypeError) as exc:
                print(f"Config reload warning: {exc}")
        cfg = PcConfig(pair_token=secrets.token_hex(32))
        self._save(cfg)
        return cfg

    def _save(self, cfg: PcConfig) -> None:
        self.config_path.write_text(
            json.dumps(asdict(cfg), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def update(self, **kwargs: Any) -> PcConfig:
        data = asdict(self.config)
        for key, value in kwargs.items():
            if key in data and (value is not None or key in ("input_device", "output_device")):
                data[key] = value
        data["user_name"] = str(data["user_name"]).strip() or "Dion"
        data["gemini_api_key"] = str(data["gemini_api_key"]).strip()
        data["wake_word_threshold"] = max(0.05, min(0.70, float(data["wake_word_threshold"])))
        data["speech_pause_seconds"] = max(1.5, min(6.0, float(data.get("speech_pause_seconds", 3.4))))
        if data.get("wake_mode") not in ("jarvis", "hey_jarvis", "both"):
            data["wake_mode"] = "jarvis"
        if data["orb_size"] not in ("normal", "small", "mini"):
            data["orb_size"] = "normal"
        if not str(data["pair_token"]).strip():
            data["pair_token"] = secrets.token_hex(32)
        self.config = PcConfig(**data)
        self._save(self.config)
        return self.config

    def masked_key(self) -> str:
        key = self.config.gemini_api_key
        if not key:
            return "Ayarlı değil"
        if len(key) <= 8:
            return "••••"
        return f"{key[:4]}••••{key[-4:]}"

    @staticmethod
    def detect_lan_ip() -> str:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            return str(sock.getsockname()[0])
        except OSError:
            return "127.0.0.1"
        finally:
            sock.close()

    @staticmethod
    def detect_tailscale_ip() -> str:
        for binary in ("tailscale", r"C:\Program Files\Tailscale\tailscale.exe"):
            try:
                proc = subprocess.run([binary, "ip", "-4"], capture_output=True, text=True, timeout=2, check=False)
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout.strip().splitlines()[0].strip()
            except (OSError, subprocess.SubprocessError):
                continue
        return ""

    def export_phone_config(self) -> dict[str, Any]:
        return {
            "user_name": self.config.user_name,
            "gemini_api_key": self.config.gemini_api_key or "BURAYA_GEMINI_API_KEY_YAZIN",
            "pc_tailscale_host": self.detect_tailscale_ip(),
            "pc_lan_host": self.detect_lan_ip(),
            "pc_port": self.config.port,
            "pair_token": self.config.pair_token,
            "wake_word_threshold": self.config.wake_word_threshold,
            "announce_incoming_calls": True,
            "announce_whatsapp_sender": True,
            "listen_on_lock_screen": True,
        }
