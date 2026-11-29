"""Minimal Spotify window focus & URI helper; universal UIA brain handles folders & playlists."""

from __future__ import annotations

import logging
import os
import time
import urllib.parse
import webbrowser
from typing import TYPE_CHECKING

from jarvis_core.win_automation import _bring_to_front, list_open_windows

if TYPE_CHECKING:
    from jarvis_core.memory_db import MemoryDb

logger = logging.getLogger("jarvis.spotify")


def get_spotify_window() -> dict | None:
    for w in list_open_windows():
        if w.get("process", "").lower() == "spotify.exe":
            return w
    return None


def ensure_spotify_front(wait_sec: float = 4.0) -> dict | None:
    w = get_spotify_window()
    if not w:
        try:
            os.startfile("spotify:")
        except OSError as exc:
            logger.debug("spotify: URI open fallback to web: %s", exc)
            webbrowser.open("https://open.spotify.com")
            return None
        deadline = time.monotonic() + wait_sec
        while time.monotonic() < deadline:
            time.sleep(0.35)
            w = get_spotify_window()
            if w:
                break
    if w:
        _bring_to_front(w["hwnd"])
        time.sleep(0.22)
    return w


def execute_spotify_command(
    text: str,
    memory_db: "MemoryDb | None" = None,
    explicit_playlist: str = "",
    full_transcript: str = "",
) -> tuple[bool, str]:
    """Opens or focuses Spotify (and optionally searches) so universal UIA/SoM brain completes exact selection."""
    del full_transcript
    query = text.strip()
    if memory_db is not None and query:
        memory_db.set_fact("son_acilan_muzik", query[:60])
    win = ensure_spotify_front()
    if not query:
        return True, "Spotify açıldı ve öne getirildi."
    if not explicit_playlist.strip():
        try:
            os.startfile(f"spotify:search:{urllib.parse.quote(query)}")
            time.sleep(1.1)
            win = ensure_spotify_front() or win
        except OSError as exc:
            logger.debug("Spotify search URI skipped: %s", exc)
    mon = (win or {}).get("monitor", 1)
    return False, (
        f"Spotify Ekran {mon} üzerinde hazır. Numaralı UI öğelerini (`click_element`) kullanarak "
        f"hedef klasör/liste/şarkıyı aç (gerekirse `scroll_screen` veya `press_hotkey` ['ctrl','f'] kullan)."
    )
