"""2026-compliant Spotify OAuth 2.0 PKCE token exchange & refresh helper."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger("jarvis.spotify_oauth")

REDIRECT_URI = "http://127.0.0.1:8765/api/spotify/callback"
SCOPES = (
    "user-read-playback-state user-modify-playback-state "
    "user-read-currently-playing playlist-read-private "
    "playlist-read-collaborative user-library-read"
)
_AUTH_URL = "https://accounts.spotify.com/authorize"
_TOKEN_URL = "https://accounts.spotify.com/api/token"


def _tokens_path(data_dir: Path) -> Path:
    return data_dir / "spotify_tokens.json"


def _read_tokens(data_dir: Path) -> dict[str, Any]:
    p = _tokens_path(data_dir)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.debug("Token read skipped: %s", exc)
        return {}


def _write_tokens(data_dir: Path, data: dict[str, Any]) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    _tokens_path(data_dir).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def is_spotify_connected(data_dir: Path, client_id: str) -> bool:
    if not client_id.strip():
        return False
    tok = _read_tokens(data_dir)
    if str(tok.get("refresh_token") or "").strip():
        return True
    return bool(str(tok.get("access_token") or "").strip() and float(tok.get("expires_at") or 0.0) > time.time() + 30)


def create_pkce_auth_url(data_dir: Path, client_id: str, redirect_uri: str = REDIRECT_URI) -> str:
    verifier = secrets.token_urlsafe(48)[:64]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    tok = _read_tokens(data_dir)
    tok["pending_verifier"] = verifier
    _write_tokens(data_dir, tok)
    params = urllib.parse.urlencode({
        "client_id": client_id.strip(), "response_type": "code", "redirect_uri": redirect_uri,
        "code_challenge_method": "S256", "code_challenge": challenge, "scope": SCOPES,
    })
    return f"{_AUTH_URL}?{params}"


def exchange_pkce_code(data_dir: Path, client_id: str, code: str, redirect_uri: str = REDIRECT_URI) -> tuple[bool, str]:
    tok = _read_tokens(data_dir)
    verifier = str(tok.get("pending_verifier") or "").strip()
    if not verifier:
        return False, "PKCE oturumu bulunamadı; giriş bağlantısını yeniden açın."
    try:
        resp = httpx.post(_TOKEN_URL, data={
            "client_id": client_id.strip(), "grant_type": "authorization_code",
            "code": code.strip(), "redirect_uri": redirect_uri, "code_verifier": verifier,
        }, timeout=8.0)
        if resp.status_code >= 400:
            return False, f"Spotify token hatası ({resp.status_code}): {resp.text[:160]}"
        payload = resp.json()
        new_tok = {
            "access_token": str(payload.get("access_token") or ""),
            "refresh_token": str(payload.get("refresh_token") or tok.get("refresh_token") or ""),
            "expires_at": time.time() + max(60, int(payload.get("expires_in", 3600))),
        }
        _write_tokens(data_dir, new_tok)
        return bool(new_tok["access_token"]), "Spotify bağlantısı tamamlandı."
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Spotify PKCE exchange failed: %s", exc)
        return False, f"Spotify bağlantı hatası: {exc}"


def get_valid_access_token(data_dir: Path, client_id: str) -> str:
    if not client_id.strip():
        return ""
    tok = _read_tokens(data_dir)
    access = str(tok.get("access_token") or "").strip()
    if access and float(tok.get("expires_at") or 0.0) - 60.0 > time.time():
        return access
    refresh = str(tok.get("refresh_token") or "").strip()
    if not refresh:
        return ""
    try:
        resp = httpx.post(_TOKEN_URL, data={
            "client_id": client_id.strip(), "grant_type": "refresh_token", "refresh_token": refresh,
        }, timeout=8.0)
        if resp.status_code >= 400:
            logger.warning("Spotify refresh HTTP %s: %s", resp.status_code, resp.text[:140])
            return ""
        payload = resp.json()
        access = str(payload.get("access_token") or "").strip()
        if access:
            tok["access_token"] = access
            tok["expires_at"] = time.time() + max(60, int(payload.get("expires_in", 3600)))
            if payload.get("refresh_token"):
                tok["refresh_token"] = str(payload["refresh_token"])
            _write_tokens(data_dir, tok)
        return access
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Spotify token refresh skipped: %s", exc)
        return ""
