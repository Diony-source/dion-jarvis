"""Multi-step ReAct desktop GUI agent with continuous telemetry, smart vision pruning & skill learning."""

from __future__ import annotations

import inspect
import json
import logging
import time
from typing import Any

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_tabs import control_browser_tab, list_open_browser_tabs
from jarvis_core.config_store import ConfigStore
from jarvis_core.expert_personas import build_expert_prompt_addon
from jarvis_core.gemini_service import GeminiService
from jarvis_core.live_tracker import live_tracker
from jarvis_core.media_controller import play_youtube_video, send_media_key
from jarvis_core.memory_db import MemoryDb
from jarvis_core.memory_extractor import schedule_memory_extraction
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.screen_actor import get_active_window_title, perform_screen_action
from jarvis_core.screen_vision import MonitorRect, capture_all_monitors, capture_monitor_by_index
from jarvis_core.skill_memory import apply_user_feedback_if_negative, ensure_starter_skills, get_relevant_skills_prompt, record_trajectory
from jarvis_core.spotify_skill import execute_spotify_command
from jarvis_core.truth_guard import sanitize_candidate_facts, verify_text_truth
from jarvis_core.web_research import live_web_lookup
from jarvis_core.win_automation import focus_window, list_open_windows, paste_text, press_hotkey, send_discord_message

logger = logging.getLogger("jarvis.agent")


def _select_monitors_for_turn(cfg_vision: bool, step_idx: int, transcript: str, has_audio: bool, wins: list[dict[str, Any]]) -> list[tuple[int, bytes, MonitorRect]]:
    if not cfg_vision and step_idx == 0:
        return []
    low = transcript.lower()
    if not has_audio and step_idx == 0 and any(k in low for k in ("hava durumu", "kaç derece", "nasılsın", "not al", "görev ekle")) and "ekran" not in low:
        return []
    target_hints = ("spotify", "discord", "whatsapp", "brave", "chrome", "edge")
    if not has_audio or step_idx > 0:
        for hint in target_hints:
            if hint in low:
                matched = [w for w in wins if hint in w.get("process", "").lower() or hint in w.get("title", "").lower()]
                if len({w.get("monitor", 1) for w in matched}) == 1:
                    m_idx = int(matched[0].get("monitor", 1))
                    img, rect = capture_monitor_by_index(m_idx, max_width=1240, quality=76)
                    if img and rect:
                        return [(m_idx, img, rect)]
    return capture_all_monitors(max_width=1280)


def _build_agent_prompt(
    user_name: str, context: str, skills_ctx: str, expert_ctx: str, telemetry: str,
    truth_note: str, wins_text: str, tabs_text: str, active_win: str, observations: list[str],
) -> str:
    obs_block = ("\n\nÖnceki Adım Gözlemleri:\n" + "\n".join(observations)) if observations else ""
    mem_block = f"\n\nİkinci Beyin (Hafıza):\n{context}" if context else ""
    skill_block = f"\n\n{skills_ctx}" if skills_ctx else ""
    truth_block = f"\n\nUYARI ({truth_note})" if truth_note else ""
    return (
        f"Sen {user_name} adlı kullanıcının Windows PC ve telefonunu yöneten çok adımlı Türkçe masaüstü ajanı Jarvis'sin.\n"
        f"{telemetry}\n{expert_ctx}\n"
        "SADECE şu JSON şemasında dön:\n"
        '{"transcript":"","steps":[],"need_reobserve":false,"remember_facts":[],"reply":""}\n'
        "Desteklenen `steps` araçları:\n"
        '- {"tool":"send_discord_message","recipient":"kişi adı","message":"mesaj"}\n'
        '- {"tool":"browser_tab","tab_query":"sekme kelimesi","action":"switch|pause_video|play_video|mute_tab|close_tab|open_tab_search","return_to_previous":true}\n'
        '- {"tool":"focus_window","query":"pencere veya uygulama adı"}\n'
        '- {"tool":"click_screen","monitor":1,"x_norm":500,"y_norm":300,"double":false}\n'
        '- {"tool":"type_text","text":"yazılacak metin","press_enter":true}\n'
        '- {"tool":"press_hotkey","keys":["ctrl","f"]}\n'
        '- {"tool":"play_spotify","query":"şarkı adı","playlist":"opsiyonel çalma listesi"}\n'
        '- {"tool":"play_youtube","query":"video adı"} / {"tool":"media_key","action":"play_pause|next|prev"}\n'
        '- {"tool":"open_app_or_url","target":"uygulama veya url"}\n'
        '- {"tool":"web_lookup","query":"arama veya hava durumu"} (mutlaka need_reobserve:true)\n'
        '- {"tool":"phone_command","utterance":"telefon komutu"}\n'
        '- {"tool":"save_note","content":"not"} / {"tool":"clear_notes"} / {"tool":"save_task","title":"görev"}\n'
        '- {"tool":"pc_shutdown_confirm","minutes":5} / {"tool":"pc_shell_confirm","cmd":"komut"}\n'
        "Kurallar:\n"
        "1) Görsellerdeki üst/sol cetveller 0..1000 koordinatlarıdır; imleç `M[x,y]` işaretlidir. 'buraya tıkla / bunu aç' derse `M[x,y]` koordinatını kullan.\n"
        "2) Spotify/liste isteğinde `play_spotify` kullan; 'Görsel adım gerekiyor' dönerse `need_reobserve:true` bekleme, HEMEN sıradaki adımda Ekran üzerindeki listede sol 'Kitaplığın' satırına `click_screen` + Ctrl+F + şarkıya double `click_screen` planla.\n"
        "3) Kullanıcı 'telefonumu görebiliyor musun / bağlı mı' derse `Telefon Köprüsü` durumunu dürüstçe söyle veya test için `phone_command` dene.\n"
        "4) '2+2=5' gibi yanlış iddiaları asla kaydetme; `reply` markdown/emoji içermeyen 1-3 cümle olsun.\n"
        f"Aktif Pencere: {active_win or '-'}\nAçık Pencereler: {wins_text or '-'}\nAçık Tarayıcı Sekmeleri: {tabs_text or '-'}"
        f"{truth_block}{skill_block}{mem_block}{obs_block}"
    )


async def _exec_step(
    step: dict[str, Any], transcript: str, mon_map: dict[int, MonitorRect],
    executor: PcExecutor, memory_db: MemoryDb, bridge: BridgeHub, source: str,
) -> tuple[str, tuple[int, int] | None, dict[str, str] | None, bool]:
    tool = str(step.get("tool", "")).strip().lower()
    if tool == "send_discord_message":
        return send_discord_message(str(step.get("recipient", "")), str(step.get("message", ""))), None, None, False
    if tool == "browser_tab":
        return control_browser_tab(str(step.get("tab_query", "")), str(step.get("action", "switch")), bool(step.get("return_to_previous", False))), None, None, False
    if tool == "focus_window":
        _, msg = focus_window(str(step.get("query", "")))
        return msg, None, None, False
    if tool == "click_screen":
        mon_idx = int(step.get("monitor", 1) or 1)
        rect = mon_map.get(mon_idx) or next(iter(mon_map.values()), None)
        if not rect:
            return "Ekran koordinatı bulunamadı.", None, None, False
        px, py = rect.map_normalized_point(float(step.get("x_norm", 500)), float(step.get("y_norm", 500)))
        _, msg = perform_screen_action("double_click" if step.get("double") else "click", px, py, context_text=transcript)
        return msg, (px, py), None, False
    if tool == "type_text":
        return paste_text(str(step.get("text", "")), bool(step.get("press_enter", True))), None, None, False
    if tool == "press_hotkey":
        return press_hotkey([str(k) for k in (step.get("keys") or [])]), None, None, False
    if tool == "play_spotify":
        verified, msg = execute_spotify_command(
            str(step.get("query", "") or transcript),
            memory_db,
            explicit_playlist=str(step.get("playlist", "")),
            full_transcript=transcript,
        )
        return msg, None, None, (not verified)
    if tool == "play_youtube":
        return play_youtube_video(str(step.get("query", ""))), None, None, False
    if tool == "media_key":
        return send_media_key(str(step.get("action", "play_pause"))), None, None, False
    if tool == "open_app_or_url":
        return executor.open_app_or_url(str(step.get("target", ""))), None, None, False
    if tool == "web_lookup":
        q_arg = str(step.get("query", "") or transcript)
        if "user_transcript" in inspect.signature(live_web_lookup).parameters:
            return live_web_lookup(q_arg, user_transcript=transcript), None, None, True
        return live_web_lookup(q_arg), None, None, True
    if tool == "phone_command":
        return await bridge.send_phone_action("utterance", {"text": str(step.get("utterance", "") or transcript)}), None, None, False
    if tool == "save_note":
        c = str(step.get("content", "")).strip()
        if c and not verify_text_truth(c).is_false_claim:
            memory_db.add_note(c, source=source)
            return f"Not kaydedildi: {c}", None, None, False
        return "Yanlış veya boş nesnel bilgi not olarak kaydedilmedi.", None, None, False
    if tool == "clear_notes":
        cnt = memory_db.clear_notes()
        return f"Kayıtlı {cnt} not temizlendi.", None, None, False
    if tool == "save_task":
        t = str(step.get("title", "")).strip()
        if t:
            memory_db.add_task(t, source=source)
        return f"Görev eklendi: {t}", None, None, False
    if tool == "pc_shutdown_confirm":
        p = executor.queue_shutdown(int(step.get("minutes", 1) or 1))
        return f"Onay gerekiyor: {p.summary}", None, {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}, False
    if tool == "pc_shell_confirm":
        _, msg, p = executor.queue_shell_command(str(step.get("cmd", "")))
        pd = None if not p else {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}
        return msg, None, pd, False
    return f"Bilinmeyen araç: {tool}", None, None, False


async def run_agent_turn(
    wav_bytes: bytes | None, text_prompt: str, source: str, config_store: ConfigStore,
    memory_db: MemoryDb, executor: PcExecutor, gemini: GeminiService, bridge: BridgeHub,
) -> dict[str, Any]:
    ensure_starter_skills(memory_db)
    cfg = config_store.config
    transcript = text_prompt.strip()
    observations, actions_log, executed_tools = [], [], []
    point_px: tuple[int, int] | None = None
    pending: dict[str, str] | None = None
    reply, facts_saved = "", False

    if transcript:
        apply_user_feedback_if_negative(memory_db, transcript)

    for step_idx in range(4):
        wins = list_open_windows()
        monitors = _select_monitors_for_turn(cfg.screen_vision_enabled, step_idx, transcript, bool(wav_bytes), wins)
        mon_map = {idx: rect for idx, _, rect in monitors}
        wins_text = " | ".join(f"[Ekran {w.get('monitor', 1)}] {w['process']}: {w['title'][:50]}" for w in wins[:12])
        tabs_text = " | ".join(live_tracker.get_tabs()[:18])
        active_win = get_active_window_title()
        telemetry = live_tracker.build_telemetry_block(bridge.is_phone_connected(), bridge.connected_devices(), mon_map)
        truth = verify_text_truth(transcript)
        sys_prompt = _build_agent_prompt(
            cfg.user_name, memory_db.build_context_summary(transcript),
            get_relevant_skills_prompt(memory_db, transcript, wins),
            build_expert_prompt_addon(transcript, active_win),
            telemetry, truth.correction if truth.is_false_claim else "",
            wins_text, tabs_text, active_win, observations,
        )
        user_msg = "Ses kaydını dinle, ekranı incele ve JSON döndür." if (wav_bytes and step_idx == 0) else (transcript or "Gözleme göre sonraki adımı uygula veya yanıtla.")
        ok, raw = await gemini.ask_json_multimodal(cfg.gemini_api_key, sys_prompt, user_msg, wav_bytes if step_idx == 0 else None, monitor_images=monitors)
        if not ok:
            reply = raw
            break
        try:
            obj = json.loads(raw)
        except ValueError:
            reply = raw
            break

        if step_idx == 0 and not transcript and obj.get("transcript"):
            transcript = str(obj["transcript"]).strip()
            apply_user_feedback_if_negative(memory_db, transcript)
        if isinstance(obj.get("remember_facts"), list) and obj["remember_facts"]:
            safe_facts = sanitize_candidate_facts(obj["remember_facts"], user_text=transcript)
            if safe_facts:
                memory_db.upsert_facts(safe_facts)
                facts_saved = True

        steps = obj.get("steps") or []
        reply = str(obj.get("reply") or "").strip() or reply
        step_msgs: list[str] = []
        force_reobs = False
        for st in steps[:5]:
            if isinstance(st, dict):
                tool_name = str(st.get("tool", ""))
                executed_tools.append(tool_name)
                msg, pt, pd, want_reobs = await _exec_step(st, transcript, mon_map, executor, memory_db, bridge, source)
                force_reobs = force_reobs or want_reobs
                actions_log.append(f"{tool_name}: {msg}")
                observations.append(f"- {tool_name} sonucu: {msg}")
                if msg:
                    step_msgs.append(msg)
                if pt:
                    point_px = pt
                if pd:
                    pending = pd

        need_reobs = bool(obj.get("need_reobserve")) or force_reobs
        if not need_reobs or not steps:
            if step_msgs and len(steps) == 1 and not force_reobs and isinstance(steps[0], dict) and steps[0].get("tool") in ("send_discord_message", "browser_tab", "clear_notes", "pc_shutdown_confirm", "pc_shell_confirm", "phone_command"):
                reply = " ".join(step_msgs)
            break
        time.sleep(0.35)

    if len(executed_tools) >= 2:
        record_trajectory(memory_db, get_active_window_title() or "Desktop", transcript, executed_tools, succeeded=True)
    if transcript:
        memory_db.log_conversation(source, transcript, reply)
        schedule_memory_extraction(memory_db, gemini, cfg.gemini_api_key, cfg.user_name, transcript, reply, actions_log, already_extracted=facts_saved)
    return {"transcript": transcript, "reply": reply or "Tamamdır.", "pending": pending, "point_px": point_px, "actions_log": actions_log}
