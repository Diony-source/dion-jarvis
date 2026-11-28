"""OTA Android APK metadata and direct download routes for local Wi-Fi/Tailscale updates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse


def create_ota_router(repo_root: Path) -> APIRouter:
    router = APIRouter(prefix="/api/apk", tags=["ota"])
    version_file = repo_root / "version.json"
    apk_file = repo_root / "Jarvis-beta.apk"

    @router.get("/latest")
    async def latest_apk() -> dict[str, Any]:
        meta = {"versionCode": 7, "versionName": "0.13.0-beta", "apkAsset": "Jarvis-beta.apk"}
        if version_file.exists():
            try:
                loaded = json.loads(version_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta.update(loaded)
            except (OSError, ValueError):
                pass
        meta["hasApk"] = apk_file.exists()
        return meta

    @router.get("/download")
    async def download_apk() -> FileResponse:
        if not apk_file.exists():
            raise HTTPException(status_code=404, detail="Jarvis-beta.apk bulunamadı")
        return FileResponse(apk_file, filename="Jarvis-beta.apk", media_type="application/vnd.android.package-archive")

    return router
