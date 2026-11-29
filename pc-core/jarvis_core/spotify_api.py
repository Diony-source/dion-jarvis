"""2026-compliant Spotify Web API playback, playlist (/items), radio & state controller."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import httpx

from jarvis_core.input_driver import send_vk_chord
from jarvis_core.spotify_oauth import REDIRECT_URI, create_pkce_auth_url, exchange_pkce_code, get_valid_access_token, is_spotify_connected
from jarvis_core.screen_actor import perform_screen_action
from jarvis_core.spotify_skill import ensure_spotify_front
from jarvis_core.ui_inspector import score_ui_text_match

logger = logging.getLogger("jarvis.spotify_api")
_API_BASE = "https://api.spotify.com/v1"
_PLAYLIST_CACHE: tuple[float, list[dict[str, Any]]] = (0.0, [])


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _pick_device_from_api(client: httpx.Client, token: str) -> str:
    resp = client.get(f"{_API_BASE}/me/player/devices", headers=_headers(token))
    if resp.status_code >= 400:
        return ""
    devs = [d for d in (resp.json().get("devices") or []) if not d.get("is_restricted")]
    active = next((d for d in devs if d.get("is_active")), None)
    comp = next((d for d in devs if str(d.get("type", "")).lower() == "computer"), None)
    chosen = active or comp or (devs[0] if devs else None)
    return str(chosen.get("id") or "") if chosen else ""


def _ensure_device(token: str) -> str:
    with httpx.Client(timeout=6.0) as client:
        dev_id = _pick_device_from_api(client, token)
        if dev_id:
            return dev_id
        ensure_spotify_front(wait_sec=4.0)
        for _ in range(8):
            time.sleep(0.5)
            dev_id = _pick_device_from_api(client, token)
            if dev_id:
                return dev_id
    return ""


def _get_user_playlists(client: httpx.Client, token: str) -> list[dict[str, Any]]:
    global _PLAYLIST_CACHE
    if time.monotonic() - _PLAYLIST_CACHE[0] < 60.0 and _PLAYLIST_CACHE[1]:
        return _PLAYLIST_CACHE[1]
    resp = client.get(f"{_API_BASE}/me/playlists", params={"limit": 50}, headers=_headers(token))
    if resp.status_code >= 400:
        return []
    items = [p for p in (resp.json().get("items") or []) if isinstance(p, dict) and p.get("id")]
    if items:
        _PLAYLIST_CACHE = (time.monotonic(), items)
    return items


def _find_playlist_and_track(client: httpx.Client, token: str, playlist_q: str, track_q: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    pls = _get_user_playlists(client, token)
    best_pl, best_ps = None, 0.58
    for p in pls:
        sc = score_ui_text_match(playlist_q, str(p.get("name") or ""))
        if sc >= best_ps:
            best_ps, best_pl = sc, p
    if not best_pl:
        sr = client.get(f"{_API_BASE}/search", params={"q": playlist_q, "type": "playlist", "limit": 10}, headers=_headers(token))
        if sr.status_code < 400:
            for p in (sr.json().get("playlists") or {}).get("items") or []:
                if isinstance(p, dict) and p.get("id"):
                    sc = score_ui_text_match(playlist_q, str(p.get("name") or ""))
                    if sc >= best_ps:
                        best_ps, best_pl = sc, p
    if not best_pl or not track_q.strip():
        return best_pl, None
    pid = str(best_pl["id"])
    rows: list[dict[str, Any]] = []
    for path in (f"{_API_BASE}/playlists/{pid}/items", f"{_API_BASE}/playlists/{pid}/tracks"):
        resp = client.get(path, params={"limit": 100}, headers=_headers(token))
        if resp.status_code < 400:
            rows = resp.json().get("items") or []
            break
    best_tr, best_ts = None, 0.58
    for row in rows:
        t_obj = row.get("item") or row.get("track") or {}
        if not isinstance(t_obj, dict) or not t_obj.get("uri"):
            continue
        t_name = str(t_obj.get("name") or "")
        arts = " ".join(str(a.get("name") or "") for a in (t_obj.get("artists") or []) if isinstance(a, dict))
        sc = max(score_ui_text_match(track_q, t_name), score_ui_text_match(track_q, f"{t_name} {arts}".strip()))
        if sc >= best_ts:
            best_ts, best_tr = sc, t_obj
    return best_pl, best_tr


def spotify_api_play(data_dir: Path, client_id: str, query: str = "", playlist: str = "", radio: bool = False) -> tuple[bool, str]:
    token = get_valid_access_token(data_dir, client_id)
    if not token:
        return False, "Spotify API yetkisi yok veya süresi dolmuş."
    dev_id = _ensure_device(token)
    if not dev_id:
        return False, "Açık ve giriş yapılmış bir Spotify cihazı bulunamadı."
    with httpx.Client(timeout=8.0) as client:
        if playlist.strip():
            pl, tr = _find_playlist_and_track(client, token, playlist, query)
            if not pl:
                return False, f"Spotify kitaplığında '{playlist}' listesi bulunamadı."
            if query.strip() and not tr:
                return False, f"'{pl.get('name')}' listesinde '{query}' bulunamadı."
            body: dict[str, Any] = {"context_uri": pl["uri"]}
            if tr:
                body.update({"offset": {"uri": tr["uri"]}, "position_ms": 0})
            r = client.put(f"{_API_BASE}/me/player/play", params={"device_id": dev_id}, json=body, headers=_headers(token))
            if r.status_code < 400:
                return True, (f"Spotify'da '{pl['name']}' listesinden '{tr['name']}' çalınıyor." if tr else f"Spotify'da '{pl['name']}' listesi çalınıyor.")
            return False, f"Spotify oynatma hatası ({r.status_code})."

        q = query.strip()
        if radio and q:
            sr = client.get(f"{_API_BASE}/search", params={"q": q, "type": "playlist,track", "limit": 10}, headers=_headers(token))
            data = sr.json() if sr.status_code < 400 else {}
            pls = (data.get("playlists") or {}).get("items") or []
            best_pl = max((p for p in pls if isinstance(p, dict) and p.get("uri")), key=lambda p: score_ui_text_match(f"{q} radio", str(p.get("name") or "")), default=None)
            if best_pl and score_ui_text_match(q, str(best_pl.get("name") or "")) >= 0.65:
                r = client.put(f"{_API_BASE}/me/player/play", params={"device_id": dev_id}, json={"context_uri": best_pl["uri"]}, headers=_headers(token))
                if r.status_code < 400:
                    return True, f"Spotify'da '{best_pl['name']}' radyosu başlatıldı."
            tracks = [t for t in ((data.get("tracks") or {}).get("items") or []) if isinstance(t, dict) and t.get("uri")]
            if not tracks:
                return False, f"Spotify'da '{q}' bulunamadı."
            seed = tracks[0]
            artist = str(((seed.get("artists") or [{}])[0]).get("name") or "")
            uris = [seed["uri"]]
            if artist:
                ar = client.get(f"{_API_BASE}/search", params={"q": artist, "type": "track", "limit": 10}, headers=_headers(token))
                for t in ((ar.json() if ar.status_code < 400 else {}).get("tracks") or {}).get("items") or []:
                    if isinstance(t, dict) and t.get("uri") and t["uri"] not in uris:
                        uris.append(t["uri"])
            client.put(f"{_API_BASE}/me/player/shuffle", params={"state": "true", "device_id": dev_id}, headers=_headers(token))
            r = client.put(f"{_API_BASE}/me/player/play", params={"device_id": dev_id}, json={"uris": uris[:15]}, headers=_headers(token))
            if r.status_code < 400:
                return True, f"Spotify'da '{seed.get('name', q)}' radyosu ve benzer parçalar başlatıldı."
            return False, f"Spotify radyo hatası ({r.status_code})."

        if not q:
            return spotify_api_control(data_dir, client_id, "play")
        sr = client.get(f"{_API_BASE}/search", params={"q": q, "type": "track", "limit": 10}, headers=_headers(token))
        tracks = [t for t in ((sr.json() if sr.status_code < 400 else {}).get("tracks") or {}).get("items") or [] if isinstance(t, dict) and t.get("uri")]
        if not tracks:
            return False, f"Spotify'da '{q}' şarkısı bulunamadı."
        best = max(tracks, key=lambda t: score_ui_text_match(q, str(t.get("name") or "")))
        art = str(((best.get("artists") or [{}])[0]).get("name") or "")
        r = client.put(f"{_API_BASE}/me/player/play", params={"device_id": dev_id}, json={"uris": [best["uri"]]}, headers=_headers(token))
        if r.status_code < 400:
            return True, f"Spotify'da '{best.get('name', q)} - {art}' çalınıyor."
        return False, f"Spotify oynatma hatası ({r.status_code})."


def spotify_api_control(data_dir: Path, client_id: str, action: str, volume_percent: int | None = None) -> tuple[bool, str]:
    token = get_valid_access_token(data_dir, client_id)
    if not token:
        return False, "Spotify API yetkisi yok."
    dev_id = _ensure_device(token)
    if not dev_id:
        return False, "Aktif Spotify cihazı bulunamadı."
    act = action.strip().lower()
    with httpx.Client(timeout=6.0) as client:
        p = {"device_id": dev_id}
        if act == "play":
            r = client.put(f"{_API_BASE}/me/player/play", params=p, headers=_headers(token))
            return (r.status_code < 400, "Spotify oynatılıyor." if r.status_code < 400 else f"Spotify hatası ({r.status_code}).")
        if act == "pause":
            r = client.put(f"{_API_BASE}/me/player/pause", params=p, headers=_headers(token))
            return (r.status_code < 400, "Spotify duraklatıldı." if r.status_code < 400 else f"Spotify hatası ({r.status_code}).")
        if act in ("next", "prev"):
            r = client.post(f"{_API_BASE}/me/player/{'next' if act == 'next' else 'previous'}", params=p, headers=_headers(token))
            return (r.status_code < 400, ("Sonraki şarkıya geçildi." if act == "next" else "Önceki şarkıya geçildi.") if r.status_code < 400 else f"Spotify hatası ({r.status_code}).")
        if act in ("shuffle_on", "shuffle_off", "smart_mix_off"):
            st = "true" if act == "shuffle_on" else "false"
            r = client.put(f"{_API_BASE}/me/player/shuffle", params={**p, "state": st}, headers=_headers(token))
            return (r.status_code < 400, ("Karıştırma açıldı." if act == "shuffle_on" else "Karıştırma / Akıllı Mix kapatıldı.") if r.status_code < 400 else f"Spotify hatası ({r.status_code}).")
        if act == "smart_mix_on":
            ps = client.get(f"{_API_BASE}/me/player", headers=_headers(token))
            pdata = ps.json() if ps.status_code == 200 else {}
            if pdata.get("smart_shuffle"):
                return True, "Spotify Akıllı Mix zaten açık."
            if ps.status_code == 200 and not pdata.get("context"):
                return False, "Şu an tekil bir parça çalıyor; Akıllı Mix yalnızca bir çalma listesi veya Beğenilen Şarkılar açıkken kullanılabilir."
            client.put(f"{_API_BASE}/me/player/shuffle", params={**p, "state": "true"}, headers=_headers(token))
            time.sleep(0.25)
            win = ensure_spotify_front(wait_sec=2.0)
            if not win or not win.get("rect"):
                return False, "Spotify penceresi bulunamadı."
            rl, rt, rw, rh = win["rect"]
            perform_screen_action("click", int(rl + rw // 2 - 85), int(rt + rh - 56), context_text="Spotify Smart Shuffle")
            time.sleep(0.35)
            return True, "Spotify Akıllı Mix moduna geçildi."
        if act in ("repeat_context", "repeat_track", "repeat_off"):
            st = act.split("_", 1)[1]
            r = client.put(f"{_API_BASE}/me/player/repeat", params={**p, "state": st}, headers=_headers(token))
            return (r.status_code < 400, f"Tekrar modu '{st}' yapıldı." if r.status_code < 400 else f"Spotify hatası ({r.status_code}).")
        if act == "volume" and volume_percent is not None:
            v = max(0, min(100, int(volume_percent)))
            r = client.put(f"{_API_BASE}/me/player/volume", params={**p, "volume_percent": v}, headers=_headers(token))
            return (r.status_code < 400, f"Spotify sesi yüzde {v} yapıldı." if r.status_code < 400 else f"Spotify ses hatası ({r.status_code}).")
    return False, f"Bilinmeyen Spotify komutu: {action}"


__all__ = ["REDIRECT_URI", "is_spotify_connected", "create_pkce_auth_url", "exchange_pkce_code", "get_valid_access_token", "spotify_api_play", "spotify_api_control"]
