"""Spotify, YouTube, Windows media keys, and OpenJarvis-style hardware briefing."""

from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from typing import TYPE_CHECKING, Callable

import httpx
import psutil

if TYPE_CHECKING:
    from jarvis_core.memory_db import MemoryDb

logger = logging.getLogger("jarvis.media")

_STRIP_MEDIA_WORDS = (
    r"hey\s+jarvis",
    r"jarvis",
    r"bilgisayarda",
    r"pc'?de",
    r"tarayıcıda",
    r"tarayicida",
    r"spotify'?dan",
    r"spotifidan",
    r"spotify'?da",
    r"spotifyda",
    r"spotify",
    r"youtube'?dan",
    r"youtubedan",
    r"youtube'?da",
    r"youtube",
    r"müziğini",
    r"muzigini",
    r"şarkısını",
    r"sarkisini",
    r"parçasını",
    r"parcasini",
    r"videosunu",
    r"klibini",
    r"lütfen",
    r"lutfen",
    r"hemen",
    r"bana",
)


def clean_media_query(raw: str) -> str:
    text = raw.strip()
    for pat in _STRIP_MEDIA_WORDS:
        text = re.sub(rf"(?i)\b{pat}\b", " ", text)
    text = re.sub(r"(?i)\b(aç|ac|çal|cal|başlat|baslat|oynat)\s*$", " ", text)
    text = re.sub(r"(?i)^\s*(çal|cal|aç|ac|dinlet)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip(" ,.:;\"'-")


def resolve_canonical_song(query: str) -> str:
    if not query.strip():
        return query
    try:
        resp = httpx.get(
            "https://itunes.apple.com/search",
            params={"term": query, "country": "TR", "entity": "song", "limit": 1},
            timeout=2.5,
        )
        if resp.status_code == 200:
            results = resp.json().get("results") or []
            if results:
                artist = str(results[0].get("artistName", "")).strip()
                track = str(results[0].get("trackName", "")).strip()
                if artist and track:
                    return f"{artist} {track}"
    except Exception as exc:
        logger.debug("iTunes lookup skipped: %s", exc)
    return query


def _focus_spotify_window() -> bool:
    user32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
    if not user32:
        return False
    spotify_pids = {
        p.info["pid"]
        for p in psutil.process_iter(["pid", "name"])
        if (p.info.get("name") or "").lower() == "spotify.exe"
    }
    if not spotify_pids:
        return False
    found_hwnd: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in spotify_pids:
                found_hwnd.append(hwnd)
                return False
        return True

    user32.EnumWindows(_cb, 0)
    if found_hwnd:
        user32.SetForegroundWindow(found_hwnd[0])
        return True
    return False


def play_spotify_track(raw_query: str, auto_click_play: Callable[[str], None] | None = None) -> str:
    q = clean_media_query(raw_query)
    if not q:
        try:
            os.startfile("spotify:")
        except OSError:
            webbrowser.open("https://open.spotify.com")
        return "Spotify açılıyor."

    canonical = resolve_canonical_song(q)
    try:
        os.startfile(f"spotify:search:{urllib.parse.quote(canonical)}")
    except OSError:
        webbrowser.open(f"https://open.spotify.com/search/{urllib.parse.quote(canonical)}")

    def _trigger_play() -> None:
        time.sleep(2.1)
        _focus_spotify_window()
        if auto_click_play is not None:
            try:
                auto_click_play(canonical)
                return
            except Exception as exc:
                logger.debug("Spotify visual click fallback to play key: %s", exc)
        send_media_key("play_pause")

    threading.Thread(target=_trigger_play, daemon=True).start()
    return f"Spotify'da {canonical} çalınıyor."


def resolve_youtube_video(raw_query: str) -> tuple[str, str]:
    raw_low = (raw_query or "").translate(str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")).replace("\u0307", "").lower()
    if any(tok in raw_low for tok in ("shorts", " short")):
        rem = [w for w in re.sub(r"[^a-z0-9\s]", " ", raw_low).split() if w not in {"youtube", "youtubedan", "youtubeda", "shorts", "short", "bir", "tane", "rastgele", "herhangi", "video", "ac", "acar", "misin", "bana", "acarmisin", "lutfen", "hemen", "jarvis"}]
        if not rem:
            return "https://www.youtube.com/shorts", "YouTube Shorts"
    q = clean_media_query(raw_query)
    low = q.translate(str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")).replace("\u0307", "").lower()
    if any(p in low for p in ("herhangi bir ingilizce", "rastgele ingilizce", "yabanci sarki", "ingilizce muzik", "ingilizce sarki")):
        q = "The Weeknd Blinding Lights"
    elif not q:
        return "https://www.youtube.com", "YouTube"
    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(q)}"
    try:
        resp = httpx.get(search_url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}, timeout=4.0)
        m_rich = re.search(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"([^"]+)"', resp.text, re.DOTALL)
        if m_rich:
            return f"https://www.youtube.com/watch?v={m_rich.group(1)}", m_rich.group(2).encode("utf-8", "ignore").decode("utf-8")
        m = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', resp.text)
        if m:
            return f"https://www.youtube.com/watch?v={m.group(1)}", q
    except Exception as exc:
        logger.debug("YouTube videoId lookup skipped: %s", exc)
    return search_url, q


def play_youtube_video(raw_query: str) -> str:
    url, title = resolve_youtube_video(raw_query)
    webbrowser.open(url)
    return "YouTube açılıyor." if title == "YouTube" else f"YouTube'da '{title}' açıldı."


def send_media_key(action: str) -> str:
    vk_map = {"play_pause": (0xB3, "Medya oynatma değiştirildi."), "next": (0xB0, "Sonraki şarkıya geçildi."), "prev": (0xB1, "Önceki şarkıya geçildi.")}
    vk, reply = vk_map.get(action, (0xB3, "Medya tuşu gönderildi."))
    user32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
    if not user32:
        return "Windows medya tuşu kullanılamıyor."
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)
    return reply


def build_hardware_briefing(memory_db: MemoryDb) -> str:
    cpu = int(psutil.cpu_percent(interval=0.1))
    mem = int(psutil.virtual_memory().percent)
    gpu_note = ""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parts = [p.strip() for p in proc.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 4:
                gpu_note = f" GPU {parts[0]} yüzde {parts[1]}, VRAM {parts[2]}/{parts[3]} MB."
    except Exception as exc:
        logger.debug("GPU probe skipped: %s", exc)
    open_tasks = len(memory_db.list_tasks(include_done=False, limit=50))
    facts_count = len(memory_db.list_facts(limit=100))
    return f"İşlemci yüzde {cpu}, bellek yüzde {mem}.{gpu_note} Hafızada {facts_count} bilgi ve {open_tasks} açık görev var."
