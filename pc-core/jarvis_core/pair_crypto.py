"""Zero-dependency 256-bit E2EE framing (PBKDF2-HMAC-SHA256 + CTR-HMAC + Encrypt-then-MAC) & hardware Jarvis ID."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import uuid
from collections import deque
from typing import Any

_NONCE_LOCK = threading.Lock()
_SEEN_NONCES: deque[str] = deque(maxlen=256)


def normalize_jarvis_id(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    return digits[:9]


def format_jarvis_id(raw: str) -> str:
    d = normalize_jarvis_id(raw)
    if len(d) != 9:
        return d
    return f"{d[:3]}-{d[3:6]}-{d[6:9]}"


def _read_machine_guid() -> str:
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                val, _ = winreg.QueryValueEx(key, "MachineGuid")
                if val:
                    return str(val).strip()
        except OSError:
            pass
    return f"{uuid.getnode():012x}"


def compute_pc_jarvis_id(device_salt: str) -> str:
    seed = f"{_read_machine_guid()}:{device_salt}".encode("utf-8")
    digest = hashlib.sha256(seed).digest()
    num = (int.from_bytes(digest[:8], "big") % 900_000_000) + 100_000_000
    return str(num)


def derive_keys(secret: str, salt_label: str = "relay") -> tuple[bytes, bytes]:
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        secret.encode("utf-8"),
        f"dion-jarvis-v1:{salt_label}".encode("utf-8"),
        60_000,
        dklen=64,
    )
    return dk[:32], dk[32:]


def derive_pair_topic(jarvis_id: str, pin: str) -> str:
    norm_id = normalize_jarvis_id(jarvis_id)
    mac = hmac.new(pin.strip().encode("utf-8"), norm_id.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"djv_pair_{mac[:24]}"


def derive_relay_topics(pair_token: str) -> tuple[str, str]:
    tok = pair_token.strip().encode("utf-8")
    up = hashlib.sha256(b"up:" + tok).hexdigest()[:26]
    dn = hashlib.sha256(b"dn:" + tok).hexdigest()[:26]
    return f"djv_up_{up}", f"djv_dn_{dn}"


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(txt: str) -> bytes:
    pad = "=" * ((4 - (len(txt) % 4)) % 4)
    return base64.urlsafe_b64decode((txt + pad).encode("ascii"))


def _xor_keystream(k_enc: bytes, nonce: bytes, length: int) -> bytes:
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        block = hmac.new(k_enc, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        blocks.extend(block)
        counter += 1
    return bytes(blocks[:length])


def encrypt_packet(payload: dict[str, Any], secret: str, salt_label: str = "relay", ts_override: int | None = None) -> str:
    k_enc, k_mac = derive_keys(secret, salt_label)
    nonce = secrets.token_bytes(12)
    nonce_hex = nonce.hex()
    ts = int(time.time()) if ts_override is None else int(ts_override)
    plain = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stream = _xor_keystream(k_enc, nonce, len(plain))
    ct = bytes(a ^ b for a, b in zip(plain, stream))
    ct_b64 = _b64u_encode(ct)
    mac_input = f"1:{ts}:{nonce_hex}:{ct_b64}".encode("utf-8")
    mac_hex = hmac.new(k_mac, mac_input, hashlib.sha256).hexdigest()
    envelope = {"v": 1, "ts": ts, "n": nonce_hex, "ct": ct_b64, "mac": mac_hex}
    return _b64u_encode(json.dumps(envelope, separators=(",", ":")).encode("utf-8"))


def decrypt_packet(
    token_str: str,
    secret: str,
    salt_label: str = "relay",
    max_skew_sec: int = 86400,
    check_replay: bool = True,
) -> dict[str, Any] | None:
    try:
        raw_env = _b64u_decode(token_str.strip())
        env = json.loads(raw_env.decode("utf-8"))
        if int(env.get("v", 0)) != 1:
            return None
        ts = int(env["ts"])
        nonce_hex = str(env["n"])
        ct_b64 = str(env["ct"])
        mac_hex = str(env["mac"])
    except Exception:
        return None

    now = int(time.time())
    if abs(now - ts) > max_skew_sec:
        return None

    k_enc, k_mac = derive_keys(secret, salt_label)
    mac_input = f"1:{ts}:{nonce_hex}:{ct_b64}".encode("utf-8")
    expected_mac = hmac.new(k_mac, mac_input, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac_hex, expected_mac):
        return None

    if check_replay:
        replay_key = f"{salt_label}:{nonce_hex}"
        with _NONCE_LOCK:
            if replay_key in _SEEN_NONCES:
                return None
            _SEEN_NONCES.append(replay_key)

    try:
        nonce = bytes.fromhex(nonce_hex)
        ct = _b64u_decode(ct_b64)
        stream = _xor_keystream(k_enc, nonce, len(ct))
        plain = bytes(a ^ b for a, b in zip(ct, stream))
        obj = json.loads(plain.decode("utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None
