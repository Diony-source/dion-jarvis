"""PC Core configuration, hardware Jarvis ID, Pairing PIN, local AI + optional free Groq settings."""

from __future__ import annotations

import json
import secrets
import socket
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from jarvis_core.pair_crypto import compute_pc_jarvis_id, format_jarvis_id, normalize_jarvis_id


def _new_pin() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def _mask_secret(val: str) -> str:
    key = val.strip()
    if not key:
        return "Ayarlı değil"
    return "••••" if len(key) <= 8 else f"{key[:4]}••••{key[-4:]}"


@dataclass
class PcConfig:
    user_name: str = "Dion"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    spotify_client_id: str = ""
    cloud_proxy_url: str = ""
    ai_provider: str = "auto"
    ollama_model: str = "qwen3-vl:8b-instruct"
    stt_model: str = "large-v3-turbo"
    port: int = 8765
    pair_token: str = ""
    device_salt: str = ""
    jarvis_id: str = ""
    pair_pin: str = ""
    wake_word_threshold: float = 0.18
    pc_voice_enabled: bool = True
    phone_bridge_enabled: bool = False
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
        dirty = False
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                salt = str(raw.get("device_salt", "")).strip() or secrets.token_hex(8)
                jid = normalize_jarvis_id(str(raw.get("jarvis_id", ""))) or compute_pc_jarvis_id(salt)
                pin = str(raw.get("pair_pin", "")).strip() or _new_pin()
                tok = str(raw.get("pair_token", "")).strip() or secrets.token_hex(32)
                if not raw.get("device_salt") or not raw.get("jarvis_id") or not raw.get("pair_pin") or not raw.get("pair_token"):
                    dirty = True
                provider = str(raw.get("ai_provider", "auto")).strip().lower()
                if provider not in ("auto", "local", "gemini"):
                    provider = "auto"
                raw_ollama = str(raw.get("ollama_model", "qwen3-vl:8b-instruct")).strip() or "qwen3-vl:8b-instruct"
                if raw_ollama == "qwen3-vl:8b":
                    raw_ollama, dirty = "qwen3-vl:8b-instruct", True
                raw_stt = str(raw.get("stt_model", "large-v3-turbo")).strip() or "large-v3-turbo"
                if raw_stt == "small":
                    raw_stt, dirty = "large-v3-turbo", True
                cfg = PcConfig(
                    user_name=str(raw.get("user_name", "Dion")).strip() or "Dion",
                    gemini_api_key=str(raw.get("gemini_api_key", "")).strip(),
                    groq_api_key=str(raw.get("groq_api_key", "")).strip(),
                    spotify_client_id=str(raw.get("spotify_client_id", "")).strip(),
                    cloud_proxy_url=str(raw.get("cloud_proxy_url", "")).strip(),
                    ai_provider=provider,
                    ollama_model=raw_ollama,
                    stt_model=raw_stt,
                    port=int(raw.get("port", 8765)),
                    pair_token=tok,
                    device_salt=salt,
                    jarvis_id=jid,
                    pair_pin=pin,
                    wake_word_threshold=float(raw.get("wake_word_threshold", 0.18)),
                    pc_voice_enabled=bool(raw.get("pc_voice_enabled", True)),
                    phone_bridge_enabled=bool(raw.get("phone_bridge_enabled", False)),
                    input_device=raw.get("input_device"),
                    output_device=raw.get("output_device"),
                    orb_size=str(raw.get("orb_size", "normal")) if raw.get("orb_size") in ("normal", "small", "mini") else "normal",
                    screen_vision_enabled=bool(raw.get("screen_vision_enabled", True)),
                    wake_mode=str(raw.get("wake_mode", "jarvis")) if raw.get("wake_mode") in ("jarvis", "hey_jarvis", "both") else "jarvis",
                    speech_pause_seconds=max(1.5, min(6.0, float(raw.get("speech_pause_seconds", 3.4)))),
                )
                if dirty:
                    self._save(cfg)
                return cfg
            except (OSError, ValueError, TypeError) as exc:
                print(f"Config reload warning: {exc}")

        salt = secrets.token_hex(8)
        cfg = PcConfig(pair_token=secrets.token_hex(32), device_salt=salt, jarvis_id=compute_pc_jarvis_id(salt), pair_pin=_new_pin())
        self._save(cfg)
        return cfg

    def _save(self, cfg: PcConfig) -> None:
        self.config_path.write_text(json.dumps(asdict(cfg), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def rotate_pair_pin(self) -> str:
        pin = _new_pin()
        self.update(pair_pin=pin)
        return pin

    def formatted_jarvis_id(self) -> str:
        return format_jarvis_id(self.config.jarvis_id)

    def update(self, **kwargs: Any) -> PcConfig:
        data = asdict(self.config)
        for key, value in kwargs.items():
            if key in data and (value is not None or key in ("input_device", "output_device")):
                data[key] = value
        data["user_name"] = str(data["user_name"]).strip() or "Dion"
        data["gemini_api_key"] = str(data["gemini_api_key"]).strip()
        data["groq_api_key"] = str(data.get("groq_api_key", "")).strip()
        data["spotify_client_id"] = str(data.get("spotify_client_id", "")).strip()
        data["cloud_proxy_url"] = str(data.get("cloud_proxy_url", "")).strip()
        if str(data.get("ai_provider", "auto")).strip().lower() not in ("auto", "local", "gemini"):
            data["ai_provider"] = "auto"
        data["ollama_model"] = str(data.get("ollama_model") or "qwen3-vl:8b-instruct").strip() or "qwen3-vl:8b-instruct"
        data["stt_model"] = str(data.get("stt_model") or "large-v3-turbo").strip() or "large-v3-turbo"
        data["wake_word_threshold"] = max(0.05, min(0.70, float(data["wake_word_threshold"])))
        data["speech_pause_seconds"] = max(1.5, min(6.0, float(data.get("speech_pause_seconds", 3.4))))
        if data.get("wake_mode") not in ("jarvis", "hey_jarvis", "both"):
            data["wake_mode"] = "jarvis"
        if data["orb_size"] not in ("normal", "small", "mini"):
            data["orb_size"] = "normal"
        if not str(data["pair_token"]).strip():
            data["pair_token"] = secrets.token_hex(32)
        if not str(data.get("device_salt", "")).strip():
            data["device_salt"] = secrets.token_hex(8)
        if not normalize_jarvis_id(str(data.get("jarvis_id", ""))):
            data["jarvis_id"] = compute_pc_jarvis_id(data["device_salt"])
        if not str(data.get("pair_pin", "")).strip():
            data["pair_pin"] = _new_pin()
        self.config = PcConfig(**data)
        self._save(self.config)
        return self.config

    def masked_key(self) -> str:
        return _mask_secret(self.config.gemini_api_key)

    def masked_groq_key(self) -> str:
        return _mask_secret(self.config.groq_api_key)

    def masked_spotify_id(self) -> str:
        return _mask_secret(self.config.spotify_client_id)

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
            "pc_jarvis_id": self.config.jarvis_id,
            "pc_tailscale_host": self.detect_tailscale_ip(),
            "pc_lan_host": self.detect_lan_ip(),
            "pc_port": self.config.port,
            "pair_token": self.config.pair_token,
            "wake_word_threshold": self.config.wake_word_threshold,
            "announce_incoming_calls": True,
            "announce_whatsapp_sender": True,
            "listen_on_lock_screen": True,
        }
