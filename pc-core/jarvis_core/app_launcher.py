"""Universal Windows Start Apps launcher via Get-StartApps & shell:AppsFolder (MSIX/Store + Win32)."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from typing import Any

from jarvis_core.ui_inspector import score_ui_text_match
from jarvis_core.win_automation import focus_window

logger = logging.getLogger("jarvis.app_launcher")

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
_APP_CACHE: tuple[float, list[dict[str, str]]] = (0.0, [])
_STRIP_NOISE = (
    "uygulamasını", "uygulamasini", "programını", "programini",
    "ekranını", "ekranini", "penceresini", "aç", "ac", "başlat", "baslat",
    "göster", "goster", "açsana", "acsana", "açar", "acar", "mısın", "misin",
)


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", " ", (text or "").strip().translate(_TR_FOLD).replace("\u0307", "").lower()).strip()


def clean_app_query(raw: str) -> str:
    words = [w for w in (raw or "").strip().split() if _fold(w) not in _STRIP_NOISE]
    return re.sub(r"\s+", " ", " ".join(words)).strip(" ,.!?\"'-") or raw.strip()


def get_installed_start_apps(force_refresh: bool = False) -> list[dict[str, str]]:
    global _APP_CACHE
    if not force_refresh and time.monotonic() - _APP_CACHE[0] < 300.0 and _APP_CACHE[1]:
        return _APP_CACHE[1]
    cmd = "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", cmd],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=4, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and proc.stdout.strip():
            raw = json.loads(proc.stdout.strip())
            rows = raw if isinstance(raw, list) else [raw]
            apps = [{"Name": str(r.get("Name") or "").strip(), "AppID": str(r.get("AppID") or "").strip()} for r in rows if isinstance(r, dict) and r.get("AppID")]
            if apps:
                _APP_CACHE = (time.monotonic(), apps)
            return apps
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        logger.debug("Get-StartApps probe skipped: %s", exc)
    return _APP_CACHE[1]


def launch_installed_app(target: str) -> tuple[bool, str]:
    q = clean_app_query(target)
    qf = _fold(q)
    if not qf:
        return False, "Başlatılacak uygulama adı belirtilmedi."

    ok_win, msg_win = focus_window(q)
    if ok_win:
        return True, msg_win

    apps = get_installed_start_apps()
    best_app: dict[str, str] | None = None
    best_sc = 0.69
    for app in apps:
        nf = _fold(app["Name"])
        if not nf:
            continue
        if qf == nf:
            sc = 1.0
        elif nf.startswith(qf) or qf.startswith(nf):
            sc = 0.93
        else:
            sc = score_ui_text_match(qf, nf)
        if sc > best_sc:
            best_sc, best_app = sc, app

    if best_app:
        try:
            os.startfile(f"shell:AppsFolder\\{best_app['AppID']}")
            return True, f"{best_app['Name']} açılıyor."
        except OSError as exc:
            logger.debug("AppsFolder launch failed for %s: %s", best_app["Name"], exc)
            return False, f"{best_app['Name']} başlatılamadı: {exc}"
    return False, f"Bilgisayarda '{q}' adında yüklü bir uygulama bulunamadı."
