"""Verified Spotify Desktop controller: phonetic de-Turkifier, playlist Ctrl+F filter, UIA & title verification."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import TYPE_CHECKING

import httpx

from jarvis_core.input_driver import send_vk_chord, type_unicode_text
from jarvis_core.screen_actor import perform_screen_action
from jarvis_core.win_automation import _bring_to_front, _fold_tr, list_open_windows

if TYPE_CHECKING:
    from jarvis_core.memory_db import MemoryDb

logger = logging.getLogger("jarvis.spotify")

_PHONETIC_WORDS = (
    (r"\bgaz[oa]lin\b", "gasoline"),
    (r"\bgozalin\b", "gasoline"),
    (r"\bgasolin\b", "gasoline"),
    (r"\bblinding\s+layts\b", "blinding lights"),
    (r"\blayts\b", "lights"),
    (r"\blayt\b", "light"),
    (r"\bnayt\b", "night"),
    (r"\bhart\b", "heart"),
    (r"\bdrim\b", "dream"),
    (r"\bfayr\b", "fire"),
    (r"\bdans\b", "dance"),
    (r"\blav\b", "love"),
    (r"\bbit\b", "beat"),
    (r"\baftir\b", "after"),
    (r"\bavirs\b", "hours"),
)


@dataclass(frozen=True)
class SpotifyIntent:
    mode: str  # "playlist_track" | "search_only" | "direct_play" | "open_only"
    song: str = ""
    playlist: str = ""


def expand_spotify_queries(raw_song: str) -> list[str]:
    base = re.sub(r"\s+", " ", raw_song.strip())
    if not base:
        return []
    folded = _fold_tr(base)
    fixed = folded
    for pat, repl in _PHONETIC_WORDS:
        fixed = re.sub(pat, repl, fixed, flags=re.IGNORECASE)
    variants = [fixed] if fixed != folded else []
    variants.append(base)
    canonical = resolve_canonical_song_safe(fixed)
    if canonical and canonical.lower() not in {v.lower() for v in variants}:
        variants.insert(0, canonical)
    return list(dict.fromkeys(v.strip() for v in variants if v.strip()))


def resolve_canonical_song_safe(query: str) -> str:
    if not query.strip():
        return query
    try:
        resp = httpx.get(
            "https://itunes.apple.com/search",
            params={"term": query, "country": "TR", "entity": "song", "limit": 3},
            timeout=2.5,
        )
        if resp.status_code == 200:
            q_fold = _fold_tr(query)
            for item in resp.json().get("results") or []:
                artist = str(item.get("artistName", "")).strip()
                track = str(item.get("trackName", "")).strip()
                cand_track = _fold_tr(track)
                cand_full = _fold_tr(f"{artist} {track}")
                sim = max(
                    SequenceMatcher(None, q_fold, cand_track).ratio(),
                    SequenceMatcher(None, q_fold, cand_full).ratio(),
                )
                if sim >= 0.56 or (len(q_fold) >= 4 and q_fold in cand_full):
                    return f"{artist} {track}".strip()
    except Exception as exc:
        logger.debug("iTunes safe lookup skipped: %s", exc)
    return query


def _clean_song_fragment(raw: str) -> str:
    txt = re.sub(
        r"(?i)\b(hey\s+jarvis|jarvis|spotify'?da|spotifi'?de|spotide|spotify|spotifi|solda|sol\s+tarafta|kitapligimda|kitapligim|kitapliktan|kitapligin|calma|adinda|isminde|icerisinde|icinde|icinden|diyerekten|diye\s+bir|bir|sarki|sarkiyi|sarkisini|parca|parcayi|parcasini|muzik|muzigini|var|olan|ac|acar\s+misin|cal|calar\s+misin|oynat|arat|aratir\s+misin|ara|lütfen|lutfen|bana|hemen|onu|su|dogrudan)\b",
        " ",
        raw,
    )
    return re.sub(r"\s+", " ", txt).strip(" ,.:;\"'-?")


def parse_spotify_request(text: str) -> SpotifyIntent:
    raw = text.strip()
    folded = _fold_tr(raw)
    pl_patterns = (
        r"(?:spotify'?da|spotifi'?de|spotide|spotify|spotifi|kitapligimda|kitapliktan)\s+(?:solda\s+)?(?:benim\s+)?(.{2,35}?)\s+(?:adinda\s+bir\s+|isminde\s+bir\s+|adindaki\s+|isimli\s+)?(?:klasor(?:um|umde|unden|de)?|liste(?:m|mden|lerimden|sinden|de)?|calma\s+listesi(?:nden|mde)?)\b.*?\b(?:icinde|icerisinde|icinden)\s+(.+)$",
        r"(.{2,35}?)\s+(?:klasor(?:um|unden)|liste(?:m|mden|lerimden|sinden)|calma\s+listemden|calma\s+listesindeki)\s+(.+)$",
    )
    for pat in pl_patterns:
        m = re.search(pat, folded)
        if m:
            pl = _clean_song_fragment(m.group(1))
            song = _clean_song_fragment(m.group(2))
            if pl and song:
                return SpotifyIntent("playlist_track", song=song, playlist=pl)

    cleaned = _clean_song_fragment(raw)
    if not cleaned:
        return SpotifyIntent("open_only")
    is_search_only = ("arat" in folded or re.search(r"\bara\b", folded)) and not any(w in folded for w in ("cal", "ac", "oynat", "baslat"))
    return SpotifyIntent("search_only" if is_search_only else "direct_play", song=cleaned)


def get_spotify_window() -> dict | None:
    for w in list_open_windows():
        if w.get("process", "").lower() == "spotify.exe":
            return w
    return None


def _ensure_spotify_front(wait_sec: float = 4.0) -> dict | None:
    w = get_spotify_window()
    if not w:
        try:
            os.startfile("spotify:")
        except OSError:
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
        time.sleep(0.25)
    return w


def _uia_find_point(pid: int, rect: tuple[int, int, int, int], terms: list[str], zone: str = "results") -> tuple[int, int] | None:
    left, top, width, height = rect
    max_y = top + height - 95
    min_x = left + 220 if zone == "results" else left
    max_x = left + width if zone == "results" else left + 360
    safe_terms = [re.sub(r"[^a-zA-Z0-9\s]", "", t)[:32].strip() for t in terms if t.strip()]
    if not safe_terms:
        return None
    pat = "|".join(re.escape(t) for t in safe_terms)
    ps = (
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes; "
        f"$c=New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ProcessIdProperty,{pid}); "
        "$w=[System.Windows.Automation.AutomationElement]::RootElement.FindFirst([System.Windows.Automation.TreeScope]::Children,$c); "
        "if($w){ "
        "foreach($el in $w.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)){ "
        "$n=$el.Current.Name; $r=$el.Current.BoundingRectangle; "
        f"if($n -and $r.Width -gt 14 -and $r.Height -gt 12 -and $r.X -ge {min_x} -and $r.X -le {max_x} -and $r.Y -gt {top+60} -and $r.Y -lt {max_y} -and ($n -match '{pat}')){{ "
        "$cx=[int]($r.X+$r.Width/2); $cy=[int]($r.Y+$r.Height/2); Write-Output \"$cx,$cy,$n\"; break } } }"
    )
    try:
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=2.2, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for line in (proc.stdout or "").splitlines():
            parts = line.split(",", 2)
            if len(parts) >= 2 and parts[0].strip().lstrip("-").isdigit() and parts[1].strip().lstrip("-").isdigit():
                return int(parts[0].strip()), int(parts[1].strip())
    except Exception as exc:
        logger.debug("Spotify UIA lookup skipped: %s", exc)
    return None


def _title_changed(before_title: str, expected_terms: list[str]) -> tuple[bool, str]:
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        w = get_spotify_window()
        title = (w or {}).get("title", "")
        t_fold = _fold_tr(title)
        if title and title != before_title and "spotify free" not in t_fold and "spotify premium" not in t_fold:
            if not expected_terms or any(w_tok in t_fold for term in expected_terms for w_tok in _fold_tr(term).split() if len(w_tok) >= 4):
                return True, title
        time.sleep(0.28)
    return False, (get_spotify_window() or {}).get("title", before_title)


def execute_spotify_command(
    text: str,
    memory_db: "MemoryDb | None" = None,
    explicit_playlist: str = "",
    full_transcript: str = "",
) -> tuple[bool, str]:
    intent = parse_spotify_request(full_transcript or text)
    if intent.mode != "playlist_track" and text and text != full_transcript:
        alt = parse_spotify_request(text)
        if alt.mode == "playlist_track":
            intent = alt
    if explicit_playlist.strip() and intent.mode != "playlist_track":
        intent = SpotifyIntent("playlist_track", song=intent.song or _clean_song_fragment(text), playlist=_clean_song_fragment(explicit_playlist))

    if intent.mode == "open_only":
        _ensure_spotify_front()
        return True, "Spotify açıldı."

    queries = expand_spotify_queries(intent.song)
    primary = queries[0] if queries else intent.song
    if memory_db is not None and primary:
        memory_db.set_fact("son_acilan_muzik", primary)

    win = _ensure_spotify_front()
    mon_num = (win or {}).get("monitor", 1)
    before_title = (win or {}).get("title", "")
    if intent.mode == "search_only":
        os.startfile(f"spotify:search:{urllib.parse.quote(primary)}")
        return True, f"Spotify'da '{primary}' araması açıldı."

    if intent.mode == "playlist_track" and win:
        pl_pt = _uia_find_point(win["pid"], win["rect"], [intent.playlist], zone="sidebar")
        if pl_pt:
            perform_screen_action("click", pl_pt[0], pl_pt[1], context_text="Spotify")
        else:
            os.startfile(f"spotify:search:{urllib.parse.quote(intent.playlist)}")
            time.sleep(1.5)
            win = _ensure_spotify_front() or win
            mon_num = (win or {}).get("monitor", 1)
            card_pt = _uia_find_point(win["pid"], win["rect"], [intent.playlist], zone="results")
            if card_pt:
                perform_screen_action("click", card_pt[0], card_pt[1], context_text="Spotify")
        time.sleep(0.95)
        send_vk_chord([0x11, 0x46])
        time.sleep(0.25)
        filter_kw = max(_fold_tr(primary).split(), key=len, default=primary)
        type_unicode_text(filter_kw, press_enter=False)
        time.sleep(0.65)
        song_pt = _uia_find_point(win["pid"], win["rect"], queries + [filter_kw], zone="results")
        if song_pt:
            perform_screen_action("double_click", song_pt[0], song_pt[1], context_text="Spotify")
            ok, new_title = _title_changed(before_title, queries)
            if ok:
                return True, f"{intent.playlist} listenden '{new_title}' çalınıyor."
        return (
            False,
            f"Spotify Ekran {mon_num} önde. Görsel adım gerekiyor: Ekran {mon_num} sol 'Kitaplığın' kenar çubuğunda '{intent.playlist}' listesini gördüğün satıra `click_screen` yap, ardından `press_hotkey` ['ctrl','f'] ve `type_text` '{filter_kw}' ile listede filtrele, sonra çıkan şarkı satırına double click yap.",
        )

    os.startfile(f"spotify:search:{urllib.parse.quote(primary)}")
    time.sleep(1.6)
    win = _ensure_spotify_front()
    mon_num = (win or {}).get("monitor", 1)
    if win:
        pt = _uia_find_point(win["pid"], win["rect"], queries + [f"Play {primary}", "Oynat", "Çal"], zone="results")
        if pt:
            perform_screen_action("double_click", pt[0], pt[1], context_text="Spotify")
            ok, new_title = _title_changed(before_title, queries)
            if ok:
                return True, f"Spotify'da '{new_title}' çalınıyor."
    return (
        False,
        f"Spotify Ekran {mon_num} üzerinde '{primary}' araması açık. Ekran {mon_num} üst cetvelini kullanarak 'Şarkılar' veya 'En iyi sonuç' içindeki '{primary}' satırına `click_screen` (double:true) yap.",
    )
