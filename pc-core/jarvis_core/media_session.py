"""Windows Global System Media Transport Controls (GSMTC) session reader & seek controller."""

from __future__ import annotations

import asyncio
import concurrent.futures
import datetime
import logging
from typing import Any

logger = logging.getLogger("jarvis.media_session")

_STATUS_MAP = {0: "closed", 1: "opened", 2: "changing", 3: "stopped", 4: "playing", 5: "paused"}
_TR_STATUS = {"playing": "OYNATILIYOR", "paused": "DURAKLATILDI/ÇALMIYOR", "stopped": "DURDURULDU", "closed": "KAPALI"}


def _decode_playback_status(raw_status: Any) -> str:
    try:
        return _STATUS_MAP.get(int(raw_status), str(raw_status).split(".")[-1].lower())
    except (ValueError, TypeError):
        return str(raw_status).split(".")[-1].lower()


async def _get_manager():
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager

    return await GlobalSystemMediaTransportControlsSessionManager.request_async()


async def _list_sessions_coro() -> list[dict[str, Any]]:
    mgr = await _get_manager()
    sessions = mgr.get_sessions()
    out: list[dict[str, Any]] = []
    for sess in sessions:
        app_id = str(getattr(sess, "source_app_user_model_id", "") or "").strip()
        title, artist = "", ""
        try:
            props = await sess.try_get_media_properties_async()
            if props:
                title = str(getattr(props, "title", "") or "").strip()
                artist = str(getattr(props, "artist", "") or "").strip()
        except Exception as exc:
            logger.debug("GSMTC media props skipped: %s", exc)
        status_name = "unknown"
        try:
            pb = sess.get_playback_info()
            if pb:
                status_name = _decode_playback_status(pb.playback_status)
        except Exception as exc:
            logger.debug("GSMTC playback info skipped: %s", exc)
        pos_sec, dur_sec = 0.0, 0.0
        try:
            tl = sess.get_timeline_properties()
            if tl:
                pos_sec = round(max(0.0, tl.position.total_seconds()), 1)
                dur_sec = round(max(0.0, tl.end_time.total_seconds()), 1)
        except Exception as exc:
            logger.debug("GSMTC timeline skipped: %s", exc)
        out.append({
            "app": app_id, "title": title, "artist": artist,
            "status": status_name, "position_sec": pos_sec, "duration_sec": dur_sec,
        })
    return out


async def _control_media_coro(action: str, seconds: float | None = None, app_hint: str = "") -> tuple[bool, str]:
    mgr = await _get_manager()
    sessions = list(mgr.get_sessions())
    if not sessions:
        return False, "Aktif Windows medya oturumu bulunamadı."

    hint = app_hint.strip().lower()
    target = None
    if hint:
        tokens = [t.strip() for t in hint.split("|") if t.strip()]
        for sess in sessions:
            aid = str(getattr(sess, "source_app_user_model_id", "") or "").lower()
            if any(tok in aid for tok in tokens):
                target = sess
                break
        if target is None:
            return False, f"'{app_hint}' için aktif medya oturumu bulunamadı."
    if target is None:
        target = mgr.get_current_session() or sessions[0]

    act = action.strip().lower()
    if act == "play":
        ok = bool(await target.try_play_async())
        return ok, "Medya oynatılıyor." if ok else "Oynatma komutu kabul edilmedi."
    if act == "pause":
        ok = bool(await target.try_pause_async())
        return ok, "Medya duraklatıldı." if ok else "Duraklatma komutu kabul edilmedi."
    if act == "play_pause":
        ok = bool(await target.try_toggle_play_pause_async())
        return ok, "Medya oynatma durumu değiştirildi." if ok else "Play/Pause desteklenmedi."
    if act == "next":
        ok = bool(await target.try_skip_next_async())
        return ok, "Sonraki parçaya geçildi." if ok else "Sonraki parça desteklenmedi."
    if act == "prev":
        ok = bool(await target.try_skip_previous_async())
        return ok, "Önceki parçaya geçildi." if ok else "Önceki parça desteklenmedi."
    if act in ("seek_to", "seek_relative"):
        tl = target.get_timeline_properties()
        cur_sec = tl.position.total_seconds() if tl else 0.0
        dur_sec = tl.end_time.total_seconds() if tl else 0.0
        req_sec = float(seconds or 0.0) if act == "seek_to" else cur_sec + float(seconds or 0.0)
        if act == "seek_to" and dur_sec > 0 and req_sec > dur_sec + 5.0:
            for alt in sessions:
                alt_id = str(getattr(alt, "source_app_user_model_id", "") or "").lower()
                if hint and not any(tok in alt_id for tok in hint.split("|") if tok.strip()):
                    continue
                atl = alt.get_timeline_properties()
                if atl and atl.end_time.total_seconds() >= req_sec - 5.0:
                    target, dur_sec = alt, atl.end_time.total_seconds()
                    break
            else:
                dm, ds = divmod(int(dur_sec), 60)
                rm, rs = divmod(int(req_sec), 60)
                return False, f"Açık video yalnızca {dm}:{ds:02d} uzunluğunda olduğu için {rm}:{rs:02d} konumuna alınamadı."
        target_sec = max(0.0, min(dur_sec, req_sec) if dur_sec > 0 else req_sec)
        ticks = int(round(target_sec * 10_000_000))
        ok = bool(await target.try_change_playback_position_async(ticks))
        mm, ss = divmod(int(target_sec), 60)
        return ok, (f"Medya {mm}:{ss:02d} konumuna alındı." if ok else "Bu medya oynatıcı konum sarmayı GSMTC üzerinden desteklemiyor.")
    return False, f"Bilinmeyen medya komutu: {action}"


def _run_in_worker(coro_fn, *args, timeout: float = 2.5):
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(coro_fn(*args))).result(timeout=timeout)


def get_active_media_sessions() -> list[dict[str, Any]]:
    try:
        return _run_in_worker(_list_sessions_coro)
    except Exception as exc:
        logger.debug("GSMTC session list skipped: %s", exc)
        return []


def format_media_sessions_summary(sessions: list[dict[str, Any]]) -> str:
    if not sessions:
        return "-"
    parts: list[str] = []
    for s in sessions[:4]:
        st_label = _TR_STATUS.get(str(s.get("status", "")).lower(), str(s.get("status", "")).upper())
        dur = f"{int(s['position_sec'])}s/{int(s['duration_sec'])}s" if s.get("duration_sec") else ""
        artist = f" - {s['artist']}" if s.get("artist") else ""
        app_short = str(s.get("app", "?")).split("!")[-1].split(".")[0]
        parts.append(f"{app_short}: {s.get('title', '-')}{artist} [{st_label} {dur}]".strip())
    return " | ".join(parts)


def control_media(action: str, seconds: float | None = None, app_hint: str = "") -> tuple[bool, str]:
    msg = ""
    try:
        ok, msg = _run_in_worker(_control_media_coro, action, seconds, app_hint)
        if ok:
            return True, msg
    except Exception as exc:
        logger.debug("GSMTC control_media failed: %s", exc)
        msg = f"Medya oturumu hatası: {exc}"

    if not app_hint.strip() and action in ("play_pause", "next", "prev", "play", "pause"):
        from jarvis_core.media_controller import send_media_key

        return True, send_media_key("play_pause" if action in ("play", "pause") else action)
    return False, msg


def format_timestamp(seconds: float) -> str:
    td = datetime.timedelta(seconds=max(0, int(seconds)))
    return str(td)
