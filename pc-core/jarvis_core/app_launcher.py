"""Universal Windows Start Apps launcher & safe user-app closer."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import subprocess
import time

import psutil

from jarvis_core.ui_inspector import score_ui_text_match
from jarvis_core.win_automation import focus_window, list_open_windows

logger = logging.getLogger("jarvis.app_launcher")

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
_APP_CACHE: tuple[float, list[dict[str, str]]] = (0.0, [])
_STRIP_NOISE = {
    "uygulamasini", "uygulamasi", "programini", "oyununu", "oyunu", "ekranini", "penceresini",
    "ac", "baslat", "goster", "acsana", "acar", "kapat", "kapatsana", "kapatir", "sonlandir",
    "cik", "misin", "lutfen", "hemen", "jarvis",
}
_PROTECTED_PROCS = {
    "explorer.exe", "dwm.exe", "csrss.exe", "svchost.exe", "winlogon.exe", "lsass.exe",
    "services.exe", "system", "python.exe", "pythonw.exe", "powershell.exe", "cmd.exe", "conhost.exe",
}
_BROWSER_PROCS = {"brave.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
_BROWSER_EXPLICIT = {"brave", "chrome", "edge", "firefox", "opera", "vivaldi", "tarayici"}


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", " ", (text or "").strip().translate(_TR_FOLD).replace("\u0307", "").lower()).strip()


def clean_app_query(raw: str) -> str:
    words = [w for w in (raw or "").strip().split() if _fold(w) not in _STRIP_NOISE]
    cleaned = re.sub(r"\s+", " ", " ".join(words)).strip(" ,.!?\"'-")
    if not cleaned:
        return raw.strip()
    return re.sub(r"(?:'?[uyiıuüoö]?[yiıuü]|'?y[ae])$", "", cleaned, flags=re.IGNORECASE).strip() or cleaned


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
        sc = 1.0 if qf == nf else (0.93 if nf.startswith(qf) or qf.startswith(nf) else score_ui_text_match(qf, nf))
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


def close_installed_app(target: str) -> tuple[bool, str]:
    """Safely close a desktop app/game by window or process name without touching OS/browsers unexpectedly."""
    q = clean_app_query(target)
    qf = _fold(q)
    if not qf:
        return False, "Kapatılacak uygulama adı belirtilmedi."
    allow_browser = any(b in qf for b in _BROWSER_EXPLICIT)

    user32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
    matched_label = ""
    closed_pids: list[int] = []
    for w in list_open_windows():
        proc_low = str(w.get("process", "")).lower()
        if proc_low in _PROTECTED_PROCS or (proc_low in _BROWSER_PROCS and not allow_browser):
            continue
        tf = _fold(str(w.get("title", "")))
        pf = _fold(proc_low.removesuffix(".exe"))
        if (qf in pf) or (qf in tf) or (len(qf) >= 4 and (score_ui_text_match(qf, pf) >= 0.80 or score_ui_text_match(qf, tf) >= 0.82)):
            if user32:
                user32.PostMessageW(int(w["hwnd"]), 0x0010, 0, 0)
            closed_pids.append(int(w.get("pid", 0) or 0))
            matched_label = matched_label or str(w.get("title") or proc_low)[:40]

    for p in psutil.process_iter(["pid", "name"]):
        pname = str(p.info.get("name") or "").lower()
        if pname in _PROTECTED_PROCS or (pname in _BROWSER_PROCS and not allow_browser):
            continue
        pstem = _fold(pname.removesuffix(".exe"))
        if pstem == qf or (len(qf) >= 4 and (qf in pstem or score_ui_text_match(qf, pstem) >= 0.85)):
            try:
                p.terminate()
                matched_label = matched_label or str(p.info.get("name"))
                closed_pids.append(int(p.info["pid"]))
            except (psutil.Error, OSError):
                pass

    if closed_pids:
        time.sleep(0.35)
        for pid in set(closed_pids):
            if pid <= 0:
                continue
            try:
                proc = psutil.Process(pid)
                if proc.is_running() and proc.name().lower() not in _PROTECTED_PROCS:
                    proc.terminate()
            except (psutil.Error, OSError):
                pass
        return True, f"'{matched_label or q}' kapatıldı."
    return False, f"Açık '{q}' uygulaması bulunamadı."
