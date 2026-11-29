"""Universal ReAct step dispatcher, hover/tooltip probe, watcher tool & state-diff verification."""

from __future__ import annotations

from typing import Any, Callable

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_bridge import execute_browser_action
from jarvis_core.media_controller import play_youtube_video, send_media_key
from jarvis_core.media_session import control_media, format_media_sessions_summary, get_active_media_sessions
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.screen_actor import get_active_window_title, perform_screen_action
from jarvis_core.screen_vision import MonitorRect, capture_crop_zoom
from jarvis_core.spotify_skill import execute_spotify_command
from jarvis_core.truth_guard import verify_text_truth
from jarvis_core.ui_inspector import get_monitor_index_for_point, inspect_hovered_tooltip, inspect_window_elements
from jarvis_core.watcher_service import watcher_service
from jarvis_core.win_automation import focus_window, paste_text, press_hotkey


def capture_state_signature() -> dict[str, Any]:
    title = get_active_window_title()
    els = inspect_window_elements(max_items=24, time_budget=0.25)
    sessions = get_active_media_sessions()
    return {
        "title": title,
        "el_names": [f"{e['role']}:{e['name'][:26]}[{e.get('value', '')[:28]}]" for e in els[:18]],
        "media": format_media_sessions_summary(sessions),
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
    if not changes:
        return False, "Ekran/medya durumunda değişiklik algılanmadı."
    return True, " | ".join(changes)


async def execute_agent_step(
    step: dict[str, Any],
    transcript: str,
    mon_map: dict[int, MonitorRect],
    elements_by_id: dict[int, dict[str, Any]],
    executor: PcExecutor,
    memory_db: MemoryDb,
    bridge: BridgeHub,
    source: str,
    hooks: dict[str, Callable[..., Any]],
) -> dict[str, Any]:
    """Executes one universal tool step and returns structured result + optional crop_zoom image."""
    tool = str(step.get("tool", "")).strip().lower()
    out: dict[str, Any] = {"msg": "", "point_px": None, "pending": None, "reobs": False, "zoom": None, "ui_changed": False}

    if tool == "click_element":
        eid = int(step.get("id", 0) or 0)
        el = elements_by_id.get(eid)
        if not el:
            out["msg"] = f"[{eid}] numaralı UI öğesi bulunamadı."
            return out
        btn = str(step.get("button", "left")).strip().lower()
        act_map = {"left": "click", "click": "click", "double": "double_click", "double_click": "double_click", "right": "right_click", "right_click": "right_click", "hover": "hover"}
        ok, msg = perform_screen_action(act_map.get(btn, "click"), el["x"], el["y"], context_text=f"{transcript} {el['name']}")
        out["msg"] = f"[{eid}] {el['role']} '{el['name'][:30]}' -> {msg}"
        if ok:
            out["point_px"] = (el["x"], el["y"])
        out["reobs"] = True
        return out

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
        if img and sub_rect:
            out["zoom"] = (mon_idx, img, sub_rect)
        out["msg"], out["point_px"], out["reobs"] = f"İmleç incelemesi: {tip}", (px, py), True
        return out

    if tool == "watch_and_act":
        cond = str(step.get("condition", "media_ended")).strip().lower()
        wait_s = float(step.get("wait_seconds", 15.0) or 15.0)
        then_step = step.get("then_args") if isinstance(step.get("then_args"), dict) else {}
        then_payload = {"tool": str(step.get("then_tool", "scroll_screen")), **then_step}
        out["msg"] = watcher_service.schedule_watch(cond, wait_s, then_payload)
        out["ui_changed"] = True
        return out

    if tool == "click_screen":
        mon_idx = int(step.get("monitor", 1) or 1)
        rect = mon_map.get(mon_idx) or next(iter(mon_map.values()), None)
        if not rect:
            out["msg"] = "Ekran koordinatı bulunamadı."
            return out
        px, py = rect.map_normalized_point(float(step.get("x_norm", 500)), float(step.get("y_norm", 500)))
        btn = str(step.get("button", "double" if step.get("double") else "left")).strip().lower()
        act = "double_click" if btn in ("double", "double_click") else ("right_click" if btn in ("right", "right_click") else ("hover" if btn == "hover" else "click"))
        ok, msg = perform_screen_action(act, px, py, context_text=transcript)
        out["msg"] = msg
        if ok:
            out["point_px"] = (px, py)
        return out

    if tool == "drag_screen":
        mon_idx = int(step.get("monitor", 1) or 1)
        rect = mon_map.get(mon_idx) or next(iter(mon_map.values()), None)
        if not rect:
            out["msg"] = "Sürükleme için ekran alanı bulunamadı."
            return out
        sx, sy = rect.map_normalized_point(float(step.get("x_norm", 500)), float(step.get("y_norm", 500)))
        ex, ey = rect.map_normalized_point(float(step.get("end_x_norm", 600)), float(step.get("end_y_norm", 500)))
        ok, msg = perform_screen_action("drag", sx, sy, context_text=transcript, end_x=ex, end_y=ey)
        out["msg"], out["point_px"], out["reobs"] = msg, ((ex, ey) if ok else None), True
        return out

    if tool == "scroll_screen":
        mon_idx = int(step.get("monitor", 1) or 1)
        rect = mon_map.get(mon_idx) or next(iter(mon_map.values()), None)
        px, py = rect.map_normalized_point(float(step.get("x_norm", 500)), float(step.get("y_norm", 500))) if rect else (500, 400)
        amt = abs(int(step.get("amount", 420) or 420))
        delta = amt if str(step.get("direction", "down")).lower() == "up" else -amt
        _, msg = perform_screen_action("scroll", px, py, context_text=transcript, scroll_delta=delta)
        out["msg"], out["reobs"] = msg, True
        return out

    if tool == "crop_zoom":
        mon_idx = int(step.get("monitor", 1) or 1)
        img, sub_rect = capture_crop_zoom(mon_idx, float(step.get("x_norm", 500)), float(step.get("y_norm", 500)))
        out["zoom"] = (mon_idx, img, sub_rect) if (img and sub_rect) else None
        out["msg"] = "Bölgeye yakınlaşıldı." if out["zoom"] else "Yakınlaştırma yakalanamadı."
        out["reobs"] = True
        return out

    if tool == "type_text":
        if step.get("clear_first"):
            press_hotkey(["ctrl", "a"])
        out["msg"] = paste_text(str(step.get("text", "")), bool(step.get("press_enter", True)))
        return out

    if tool == "press_hotkey":
        out["msg"] = press_hotkey([str(k) for k in (step.get("keys") or [])])
        return out

    if tool == "focus_window":
        ok, msg = focus_window(str(step.get("query", "")))
        out["msg"], out["reobs"], out["ui_changed"] = msg, ok, ok
        return out

    if tool == "open_app_or_url":
        out["msg"], out["reobs"], out["ui_changed"] = executor.open_app_or_url(str(step.get("target", ""))), False, True
        return out

    if tool == "media_control":
        sec = step.get("seconds")
        ok, msg = control_media(str(step.get("action", "play_pause")), seconds=(float(sec) if sec is not None else None), app_hint=str(step.get("app_hint", "")))
        out["msg"], out["ui_changed"] = msg, ok
        return out

    if tool == "browser_action":
        sec, rate = step.get("seconds"), step.get("rate")
        ok, msg = await execute_browser_action(
            str(step.get("action", "switch_tab")), tab_query=str(step.get("tab_query", "")),
            seconds=(float(sec) if sec is not None else None), rate=(float(rate) if rate is not None else None), target_text=str(step.get("target_text", "")),
        )
        out["msg"], out["ui_changed"] = msg, ok
        return out

    if tool == "browser_tab":
        out["msg"] = hooks["control_browser_tab"](str(step.get("tab_query", "")), str(step.get("action", "switch")), bool(step.get("return_to_previous", False)))
        out["ui_changed"] = True
        return out

    if tool == "send_discord_message":
        out["msg"] = hooks["send_discord_message"](str(step.get("recipient", "")), str(step.get("message", "")))
        out["ui_changed"] = True
        return out

    if tool == "play_spotify":
        verified, msg = execute_spotify_command(str(step.get("query", "") or transcript), memory_db, explicit_playlist=str(step.get("playlist", "")))
        out["msg"], out["reobs"], out["ui_changed"] = msg, (not verified), verified
        return out

    if tool == "play_youtube":
        out["msg"], out["ui_changed"] = play_youtube_video(str(step.get("query", ""))), True
        return out

    if tool == "media_key":
        out["msg"], out["ui_changed"] = send_media_key(str(step.get("action", "play_pause"))), True
        return out

    if tool == "web_lookup":
        out["msg"], out["reobs"] = hooks["live_web_lookup"](str(step.get("query", "") or transcript), transcript), True
        return out

    if tool == "phone_command":
        out["msg"], out["ui_changed"] = await bridge.send_phone_action("utterance", {"text": str(step.get("utterance", "") or transcript)}), True
        return out

    if tool == "save_note":
        c = str(step.get("content", "")).strip()
        if c and not verify_text_truth(c).is_false_claim:
            memory_db.add_note(c, source=source)
            out["msg"], out["ui_changed"] = f"Not kaydedildi: {c}", True
        else:
            out["msg"] = "Yanlış veya boş nesnel bilgi not olarak kaydedilmedi."
        return out

    if tool == "clear_notes":
        out["msg"], out["ui_changed"] = f"Kayıtlı {memory_db.clear_notes()} not temizlendi.", True
        return out

    if tool == "save_task":
        t = str(step.get("title", "")).strip()
        if t:
            memory_db.add_task(t, source=source)
            out["ui_changed"] = True
        out["msg"] = f"Görev eklendi: {t}"
        return out

    if tool == "pc_shutdown_confirm":
        p = executor.queue_shutdown(int(step.get("minutes", 1) or 1))
        out["msg"], out["pending"] = f"Onay gerekiyor: {p.summary}", {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}
        return out

    if tool == "pc_shell_confirm":
        _, msg, p = executor.queue_shell_command(str(step.get("cmd", "")))
        out["msg"], out["pending"] = msg, (None if not p else {"action_id": p.action_id, "summary": p.summary, "kind": p.kind})
        return out

    out["msg"] = f"Bilinmeyen araç: {tool}"
    return out
