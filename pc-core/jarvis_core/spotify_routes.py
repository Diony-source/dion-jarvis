"""FastAPI router for 2026 Spotify PKCE OAuth (/api/spotify/status, /login, /callback)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from jarvis_core.config_store import ConfigStore
from jarvis_core.spotify_api import create_pkce_auth_url, exchange_pkce_code, is_spotify_connected


def create_spotify_router(config_store: ConfigStore) -> APIRouter:
    router = APIRouter(prefix="/api/spotify", tags=["spotify"])

    @router.get("/status")
    async def spotify_status() -> dict[str, bool]:
        cfg = config_store.config
        return {
            "connected": is_spotify_connected(config_store.data_dir, cfg.spotify_client_id),
            "has_client_id": bool(cfg.spotify_client_id.strip()),
        }

    @router.get("/login")
    async def spotify_login():
        cid = config_store.config.spotify_client_id.strip()
        if not cid:
            return JSONResponse({"ok": False, "error": "Önce ayarlara Spotify Client ID ekleyin."}, status_code=400)
        return RedirectResponse(create_pkce_auth_url(config_store.data_dir, cid))

    @router.get("/callback")
    async def spotify_callback(code: str = "", error: str = "") -> HTMLResponse:
        if error or not code.strip():
            msg = error or "Yetki kodu alınamadı."
            return HTMLResponse(
                f"<html><body style='background:#0b1220;color:#fca5a5;font-family:sans-serif;padding:40px'>"
                f"<h2>Spotify Bağlantısı Başarısız</h2><p>{msg}</p></body></html>",
                status_code=400,
            )
        ok, msg = exchange_pkce_code(config_store.data_dir, config_store.config.spotify_client_id, code)
        color = "#4ade80" if ok else "#fca5a5"
        title = "Spotify başarıyla Jarvis'e bağlandı! Bu sekmeyi kapatabilirsiniz." if ok else f"Bağlantı hatası: {msg}"
        return HTMLResponse(
            f"<html><body style='background:#0b1220;color:{color};font-family:sans-serif;padding:40px'>"
            f"<h2>{title}</h2></body></html>",
            status_code=(200 if ok else 400),
        )

    return router
