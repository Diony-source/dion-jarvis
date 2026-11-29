"""Universal ReAct step dispatcher, hover/tooltip probe, watcher tool & state-diff verification."""

from __future__ import annotations

import time
from typing import Any, Callable

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_bridge import execute_browser_action
from jarvis_core.live_tracker import live_tracker
from jarvis_core.media_controller import play_youtube_video, send_media_key
from jarvis_core.media_session import control_media, format_media_sessions_summary, get_active_media_sessions
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.screen_actor import get_active_window_title, perform_screen_action
from jarvis_core.screen_vision import MonitorRect, capture_crop_zoom
from jarvis_core.spotify_skill import execute_spotify_command
from jarvis_core.truth_guard import verify_text_truth
from jarvis_core.ui_inspector import find_best_ui_element_by_text, get_monitor_index_for_point, inspect_hovered_tooltip, inspect_window_elements, score_ui_text_match
from jarvis_core.watcher_service import watcher_service
from jarvis_core.win_automation import focus_window, paste_text, press_hotkey


def capture_state_signature() -> dict[str, Any]:
    els = inspect_window_elements(max_items=24, time_budget=0.25)
    return {
        "title": get_active_window_title(),
        "el_names": [f"{e['role']}:{e['name'][:26]}[{e.get('value', '')[:28]}]" for e in els[:18]],
        "media": format_media_sessions_summary(get_active_media_sessions()),
    }


def format_state_diff(before: dict[str, Any], after: dict[str, Any]) -> tuple[bool, str]:
    changes: list[str] = []
    if before.get("title") != after.get("title"):
        changes.append(f"Pencere değişti -> '{after.get('title', '-')}'")
    added = [x for x in after.get("el_names", []) if x not in set(before.get("el_names", []))]
    if added:
        changes.append("Yeni/güncellenen öğeler: " + ", ".join(added[:6]))
    if before.get("media") != after.get("media"):
        changes.append(f"Medya durumu -> {after.get('media', '-')}")
    return (True, " | ".join(changes)) if changes else (False, "Ekran/medya durumunda değişiklik algılanmadı.")


def _res(msg: str = "", pt: tuple[int, int] | None = None, pending: dict[str, str] | None = None, reobs: bool = False, zoom: Any = None, changed: bool = False, ok: bool = True) -> dict[str, Any]:
    return {"msg": msg, "point_px": pt, "pending": pending, "reobs": reobs, "zoom": zoom, "ui_changed": changed, "ok": ok}


def _is_track_playing(target_txt: str) -> bool:
    for sess in get_active_media_sessions():
        if str(sess.get("status", "")).lower() == "playing" and score_ui_text_match(target_txt, str(sess.get("title") or "")) >= 0.58:
            return True
    return False


def _play_spotify_row_smart(el: dict[str, Any], target_txt: str, transcript: str) -> tuple[bool, str]:
    rx, _, rw, _ = el["rect"]
    cx, cy = int(el["x"]), int(el["y"])
    ctx = f"{transcript} {el['name']}"
    perform_screen_action("hover", cx, cy, context_text=ctx)
    time.sleep(0.12)
    perform_screen_action("click", max(16, int(rx) - 76), cy + 5, context_text=ctx)
    time.sleep(0.55)
    if _is_track_playing(target_txt):
        return True, f"'{el['name'][:36]}' oynatılmaya başlandı."
    perform_screen_action("double_click", int(rx) + min(int(rw) + 24, 180), cy + 4, context_text=ctx)
    time.sleep(0.55)
    if _is_track_playing(target_txt):
        return True, f"'{el['name'][:36]}' oynatılmaya başlandı."
    perform_screen_action("hover", cx, cy, context_text=ctx)
    time.sleep(0.10)
    ok, _ = perform_screen_action("click", max(16, int(rx) - 28), cy + 5, context_text=ctx)
    time.sleep(0.55)
    return ok, (f"'{el['name'][:36]}' oynatılmaya başlandı." if _is_track_playing(target_txt) else f"'{el['name'][:36]}' satırına çift tıklandı.")


async def execute_agent_step(
    step: dict[str, Any], transcript: str, mon_map: dict[int, MonitorRect],
    elements_by_id: dict[int, dict[str, Any]], executor: PcExecutor,
    memory_db: MemoryDb, bridge: BridgeHub, source: str, hooks: dict[str, Callable[..., Any]],
) -> dict[str, Any]:
    """Executes one universal tool step and returns structured result + optional crop_zoom image."""
    tool = str(step.get("tool", "")).strip().lower()

    if tool == "click_element":
        eid = int(step.get("id", 0) or 0)
        el = elements_by_id.get(eid)
        if not el:
            return _res(f"[{eid}] numaralı UI öğesi bulunamadı.", ok=False)
        btn = str(step.get("button", "left")).strip().lower()
        act = {"left": "click", "click": "click", "double": "double_click", "double_click": "double_click", "right": "right_click", "right_click": "right_click", "hover": "hover"}.get(btn, "click")
        ok, msg = perform_screen_action(act, el["x"], el["y"], context_text=f"{transcript} {el['name']}")
        return _res(f"[{eid}] {el['role']} '{el['name'][:30]}' -> {msg}", pt=(el["x"], el["y"]) if ok else None, reobs=True, changed=ok, ok=ok)

    if tool == "click_ui_text":
        target_txt = str(step.get("text", "")).strip()
        target_hwnd = live_tracker.resolve_active_user_hwnd()
        el = find_best_ui_element_by_text(target_txt, hwnd=target_hwnd, elements=list(elements_by_id.values()), min_score=0.80, use_ocr=False)
        if not el:
            el = find_best_ui_element_by_text(target_txt, hwnd=target_hwnd, elements=None, use_ocr=True)
        if not el:
            return _res(f"'{target_txt}' şu an ekranda görünmüyor; önce ilgili sol menü/listeye tıkla veya scroll_screen kullan.", reobs=True, ok=False)
        btn = str(step.get("button", "left")).strip().lower()
        if btn in ("double", "double_click") and "spotify" in f"{get_active_window_title()} {transcript}".lower():
            ok, msg = _play_spotify_row_smart(el, target_txt, transcript)
            return _res(msg, pt=(el["x"], el["y"]) if ok else None, reobs=True, changed=ok, ok=ok)
        act = "double_click" if btn in ("double", "double_click") else ("right_click" if btn in ("right", "right_click") else "click")
        ok, _ = perform_screen_action(act, el["x"], el["y"], context_text=f"{transcript} {el['name']}")
        if ok:
            time.sleep(0.45)
        return _res(f"'{el['name'][:40]}' öğesine tıklandı.", pt=(el["x"], el["y"]) if ok else None, reobs=True, changed=ok, ok=ok)

    if tool == "hover_inspect":
        eid = int(step.get("id", 0) or 0)
        el = elements_by_id.get(eid) if eid else None
        if el:
            px, py, mon_idx = int(el["x"]), int(el["y"]), int(el["monitor"])
            rect = mon_map.get(mon_idx)
            x_norm = ((px - rect.left) * 1000.0 / max(1, rect.width)) if rect else 500.0
            y_norm = ((py - rect.top) * 1000.0 / max(1, rect.height)) if rect else 500.0
        else:
            mon_idx = int(step.get("monitor", 1) or 1)
            rect = mon_map.get(mon_idx) or next(iter(mon_map.values()), None)
            x_norm, y_norm = float(step.get("x_norm", 500)), float(step.get("y_norm", 500))
            px, py = rect.map_normalized_point(x_norm, y_norm) if rect else (500, 400)
            mon_idx = get_monitor_index_for_point(px, py)
        tip = inspect_hovered_tooltip(px, py)
        img, sub_rect = capture_crop_zoom(mon_idx, x_norm, y_norm, zoom=2.8)
        return _res(f"İmleç incelemesi: {tip}", pt=(px, py), reobs=True, zoom=(mon_idx, img, sub_rect) if (img and sub_rect) else None)

    if tool == "watch_and_act":
        then_step = step.get("then_args") if isinstance(step.get("then_args"), dict) else {}
        msg = watcher_service.schedule_watch(str(step.get("condition", "media_ended")).lower(), float(step.get("wait_seconds", 15.0) or 15.0), {"tool": str(step.get("then_tool", "scroll_screen")), **then_step})
        return _res(msg, changed=True)

    if tool == "click_screen":
        rect = mon_map.get(int(step.get("monitor", 1) or 1)) or next(iter(mon_map.values()), None)
        if not rect:
            return _res("Ekran koordinatı bulunamadı.", ok=False)
        px, py = rect.map_normalized_point(float(step.get("x_norm", 500)), float(step.get("y_norm", 500)))
        btn = str(step.get("button", "double" if step.get("double") else "left")).strip().lower()
        act = "double_click" if btn in ("double", "double_click") else ("right_click" if btn in ("right", "right_click") else ("hover" if btn == "hover" else "click"))
        ok, msg = perform_screen_action(act, px, py, context_text=transcript)
        return _res(msg, pt=(px, py) if ok else None, changed=ok, ok=ok)

    if tool == "drag_screen":
        rect = mon_map.get(int(step.get("monitor", 1) or 1)) or next(iter(mon_map.values()), None)
        if not rect:
            return _res("Sürükleme için ekran alanı bulunamadı.", ok=False)
        sx, sy = rect.map_normalized_point(float(step.get("x_norm", 500)), float(step.get("y_norm", 500)))
        ex, ey = rect.map_normalized_point(float(step.get("end_x_norm", 600)), float(step.get("end_y_norm", 500)))
        ok, msg = perform_screen_action("drag", sx, sy, context_text=transcript, end_x=ex, end_y=ey)
        return _res(msg, pt=(ex, ey) if ok else None, reobs=True, changed=ok, ok=ok)

    if tool == "scroll_screen":
        rect = mon_map.get(int(step.get("monitor", 1) or 1)) or next(iter(mon_map.values()), None)
        px, py = rect.map_normalized_point(float(step.get("x_norm", 500)), float(step.get("y_norm", 500))) if rect else (500, 400)
        amt = abs(int(step.get("amount", 420) or 420))
        ok, msg = perform_screen_action("scroll", px, py, context_text=transcript, scroll_delta=(amt if str(step.get("direction", "down")).lower() == "up" else -amt))
        return _res(msg, reobs=True, ok=ok)

    if tool == "crop_zoom":
        mon_idx = int(step.get("monitor", 1) or 1)
        img, sub_rect = capture_crop_zoom(mon_idx, float(step.get("x_norm", 500)), float(step.get("y_norm", 500)))
        return _res("Bölgeye yakınlaşıldı." if (img and sub_rect) else "Yakınlaştırma yakalanamadı.", reobs=True, zoom=(mon_idx, img, sub_rect) if (img and sub_rect) else None)

    if tool == "type_text":
        if step.get("clear_first"):
            press_hotkey(["ctrl", "a"])
        return _res(paste_text(str(step.get("text", "")), bool(step.get("press_enter", True))))

    if tool == "press_hotkey":
        return _res(press_hotkey([str(k) for k in (step.get("keys") or [])]))

    if tool == "focus_window":
        ok, msg = focus_window(str(step.get("query", "")))
        return _res(msg, reobs=ok, changed=ok, ok=ok)

    if tool == "open_app_or_url":
        return _res(executor.open_app_or_url(str(step.get("target", ""))), reobs=False, changed=True)

    if tool == "media_control":
        sec = step.get("seconds")
        ok, msg = control_media(str(step.get("action", "play_pause")), seconds=(float(sec) if sec is not None else None), app_hint=str(step.get("app_hint", "")))
        return _res(msg, changed=ok, ok=ok)

    if tool == "browser_action":
        sec, rate = step.get("seconds"), step.get("rate")
        ok, msg = await execute_browser_action(
            str(step.get("action", "switch_tab")), tab_query=str(step.get("tab_query", "")),
            seconds=(float(sec) if sec is not None else None), rate=(float(rate) if rate is not None else None), target_text=str(step.get("target_text", "")),
        )
        return _res(msg, changed=ok, ok=ok)

    if tool == "browser_tab":
        return _res(hooks["control_browser_tab"](str(step.get("tab_query", "")), str(step.get("action", "switch")), bool(step.get("return_to_previous", False))), changed=True)

    if tool == "send_discord_message":
        return _res(hooks["send_discord_message"](str(step.get("recipient", "")), str(step.get("message", ""))), changed=True)

    if tool == "play_spotify":
        verified, msg = execute_spotify_command(str(step.get("query", "") or transcript), memory_db, explicit_playlist=str(step.get("playlist", "")))
        return _res(msg, reobs=(not verified), changed=verified)

    if tool == "play_youtube":
        return _res(play_youtube_video(str(step.get("query", ""))), changed=True)

    if tool == "media_key":
        return _res(send_media_key(str(step.get("action", "play_pause"))), changed=True)

    if tool == "web_lookup":
        return _res(hooks["live_web_lookup"](str(step.get("query", "") or transcript), transcript), reobs=True)

    if tool == "phone_command":
        return _res(await bridge.send_phone_action("utterance", {"text": str(step.get("utterance", "") or transcript)}), changed=True)

    if tool == "save_note":
        c = str(step.get("content", "")).strip()
        if c and not verify_text_truth(c).is_false_claim:
            memory_db.add_note(c, source=source)
            return _res(f"Not kaydedildi: {c}", changed=True)
        return _res("Yanlış veya boş nesnel bilgi not olarak kaydedilmedi.", ok=False)

    if tool == "clear_notes":
        return _res(f"Kayıtlı {memory_db.clear_notes()} not temizlendi.", changed=True)

    if tool == "save_task":
        t = str(step.get("title", "")).strip()
        if t:
            memory_db.add_task(t, source=source)
            return _res(f"Görev eklendi: {t}", changed=True)
        return _res("Görev başlığı boş.", ok=False)

    if tool == "pc_shutdown_confirm":
        p = executor.queue_shutdown(int(step.get("minutes", 1) or 1))
        return _res(f"Onay gerekiyor: {p.summary}", pending={"action_id": p.action_id, "summary": p.summary, "kind": p.kind})

    if tool == "pc_shell_confirm":
        _, msg, p = executor.queue_shell_command(str(step.get("cmd", "")))
        return _res(msg, pending=(None if not p else {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}))

    return _res(f"Bilinmeyen araç: {tool}", ok=False)
