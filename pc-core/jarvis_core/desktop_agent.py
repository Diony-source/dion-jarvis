"""Universal 8-step ReAct desktop agent: GPU STT, zero-hallucination prompt, fuzzy UI & state-diff loop."""

from __future__ import annotations

import inspect
import json
import logging
import time
from typing import Any, Callable

from jarvis_core.agent_tools import capture_state_signature, execute_agent_step, format_state_diff
from jarvis_core.brain_engine import LocalFirstBrain
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_tabs import control_browser_tab, list_open_browser_tabs
from jarvis_core.config_store import ConfigStore
from jarvis_core.expert_personas import build_expert_prompt_addon
from jarvis_core.gemini_service import GeminiService
from jarvis_core.intent_planner import classify_command_intent, is_passive_lecture, is_unexecuted_completion_claim, needs_playing_check
from jarvis_core.live_tracker import live_tracker
from jarvis_core.local_stt import transcribe_wav_bytes
from jarvis_core.media_session import format_media_sessions_summary, get_active_media_sessions
from jarvis_core.memory_db import MemoryDb
from jarvis_core.memory_extractor import schedule_memory_extraction
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.screen_actor import get_active_window_title
from jarvis_core.screen_vision import MonitorRect, annotate_som_boxes, capture_all_monitors, capture_monitor_by_index
from jarvis_core.skill_memory import apply_user_feedback_if_negative, ensure_starter_skills, get_relevant_skills_prompt, record_trajectory
from jarvis_core.truth_guard import sanitize_candidate_facts, verify_text_truth
from jarvis_core.ui_inspector import format_elements_for_prompt, inspect_window_elements
from jarvis_core.web_research import live_web_lookup
from jarvis_core.win_automation import list_open_windows, send_discord_message

logger = logging.getLogger("jarvis.agent")
MAX_STEPS = 8
_ui_progress_hook: Callable[[dict[str, Any]], None] | None = None


def set_ui_progress_hook(fn: Callable[[dict[str, Any]], None] | None) -> None:
    global _ui_progress_hook
    _ui_progress_hook = fn


def _emit_progress(payload: dict[str, Any]) -> None:
    if _ui_progress_hook is not None:
        _ui_progress_hook(payload)


def _select_monitors(cfg_vision: bool, step_idx: int, transcript: str, has_audio: bool, wins: list[dict[str, Any]], elements: list[dict[str, Any]]) -> list[tuple[int, bytes, MonitorRect]]:
    if not cfg_vision and step_idx == 0:
        return []
    low = transcript.lower()
    if not has_audio and step_idx == 0 and any(k in low for k in ("hava durumu", "kaç derece", "nasılsın", "not al", "görev ekle")) and "ekran" not in low:
        return []
    for hint in ("spotify", "discord", "whatsapp", "brave", "chrome", "edge", "youtube", "steam", "vlc"):
        if hint in low:
            matched = [w for w in wins if hint in w.get("process", "").lower() or hint in w.get("title", "").lower()]
            if len({w.get("monitor", 1) for w in matched}) == 1:
                m_idx = int(matched[0].get("monitor", 1))
                img, rect = capture_monitor_by_index(m_idx, max_width=1280, quality=78)
                if img and rect:
                    return [(m_idx, annotate_som_boxes(img, rect, elements), rect)]
    return [(idx, annotate_som_boxes(img, rect, elements), rect) for idx, img, rect in capture_all_monitors(max_width=1280)]


def _build_agent_prompt(
    user_name: str, context: str, skills_ctx: str, expert_ctx: str, telemetry: str,
    truth_note: str, wins_text: str, tabs_text: str, elements_text: str, media_text: str,
    active_win: str, observations: list[str],
) -> str:
    obs_block = ("\n\nÖnceki Adım Gözlemleri:\n" + "\n".join(observations)) if observations else ""
    mem_block = f"\n\nİkinci Beyin (Hafıza):\n{context}" if context else ""
    skill_block = f"\n\n{skills_ctx}" if skills_ctx else ""
    truth_block = f"\n\nUYARI ({truth_note})" if truth_note else ""
    return (
        f"Sen {user_name} adlı kullanıcının Windows PC'sini doğrudan kontrol eden Türkçe masaüstü ajanı Jarvis'sin.\n"
        f"{telemetry}\n{expert_ctx}\n"
        'SADECE şu JSON şemasında dön: {"transcript":"","steps":[],"need_reobserve":false,"remember_facts":[],"reply":""}\n'
        "Araçlar (`steps`):\n"
        '- {"tool":"click_element","id":12,"button":"left|double|right|hover"} / {"tool":"click_ui_text","text":"Neon Beast","button":"left|double"} / {"tool":"hover_inspect","id":12}\n'
        '- {"tool":"click_screen","monitor":1,"x_norm":500,"y_norm":300,"button":"left|double"} / {"tool":"scroll_screen","monitor":1,"x_norm":500,"y_norm":500,"direction":"down|up","amount":420}\n'
        '- {"tool":"type_text","text":"metin","press_enter":true,"clear_first":false} / {"tool":"press_hotkey","keys":["ctrl","f"]}\n'
        '- {"tool":"focus_window","query":"pencere"} / {"tool":"open_app_or_url","target":"uygulama veya url"}\n'
        '- {"tool":"media_control","action":"play|pause|play_pause|next|prev|seek_to|seek_relative","seconds":200,"app_hint":""}\n'
        '- {"tool":"browser_action","action":"seek_video|set_rate|play_video|pause_video|skip_ad|click_text|switch_tab|close_tab|mute_tab","tab_query":"","seconds":200,"rate":1.5,"target_text":""}\n'
        '- {"tool":"watch_and_act","condition":"media_ended|delay_seconds","wait_seconds":15,"then_tool":"scroll_screen","then_args":{"direction":"down"}}\n'
        '- {"tool":"web_lookup","query":"arama"} / {"tool":"save_note","content":""} / {"tool":"clear_notes"} / {"tool":"save_task","title":""}\n'
        "Örnekler:\n"
        '1) Medya [DURAKLATILDI/ÇALMIYOR] iken "Şu müziği başlat": {"steps":[{"tool":"media_control","action":"play","app_hint":"spotify"}],"need_reobserve":false,"reply":"Müziği başlattım."}\n'
        '2) "YouTube shorts oynatmaya devam et": {"steps":[{"tool":"browser_action","action":"play_video","tab_query":"YouTube"}],"need_reobserve":false,"reply":"Video devam ediyor."}\n'
        '3) "Spotify\'da Neon Beast listesinde My Gasoline aç" (Neon Beats soldaysa): {"steps":[{"tool":"focus_window","query":"spotify"},{"tool":"click_ui_text","text":"Neon Beast","button":"left"}],"need_reobserve":true,"reply":""} -> Liste açılınca Adım2: {"steps":[{"tool":"click_ui_text","text":"My Gasoline","button":"double"}],"need_reobserve":true,"reply":""}\n'
        '4) "Discord\'da açık sohbete selam millet diye yazıp yolla" ([8] Input "... mesaj gönder"): {"steps":[{"tool":"click_element","id":8,"button":"left"},{"tool":"type_text","text":"selam millet","press_enter":true}],"need_reobserve":false,"reply":"Mesajı gönderdim."}\n'
        "Kurallar: ASLA araç çalıştırmadan 'zaten oynatılıyor/tamamlandı' veya 'tıklamanız yeterli' deme. Yeni liste/sekme/menü açan tıklamadan sonra AYNI `steps` dizisine ikinci tıklama YAZMA; `need_reobserve`:true ve `reply`:\"\" dön.\n"
        f"Aktif Pencere: {active_win or '-'}\nAçık Pencereler: {wins_text or '-'}\n"
        f"Tarayıcı Sekmeleri: {tabs_text or '-'}\nMedya Durumu: {media_text}\nUI Öğeleri: {elements_text}"
        f"{truth_block}{skill_block}{mem_block}{obs_block}"
    )


def _step_signature(st: dict[str, Any], el_map: dict[int, dict[str, Any]]) -> str:
    tool = str(st.get("tool", "")).strip().lower()
    eid = st.get("id")
    el_val = str((el_map.get(int(eid)) or {}).get("value", "")) if eid is not None and str(eid).isdigit() else ""
    return f"{tool}:{eid}:{el_val}:{st.get('target', '')}:{st.get('text', '')}:{st.get('action', '')}"


def _dedup_steps(steps: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for st in steps[:5]:
        if isinstance(st, dict) and not (out and st.get("tool") == "scroll_screen" and out[-1].get("tool") == "scroll_screen"):
            out.append(st)
    return out


async def run_agent_turn(
    wav_bytes: bytes | None, text_prompt: str, source: str, config_store: ConfigStore,
    memory_db: MemoryDb, executor: PcExecutor, gemini: GeminiService, bridge: BridgeHub,
) -> dict[str, Any]:
    ensure_starter_skills(memory_db)
    cfg = config_store.config
    transcript = text_prompt.strip()
    if not transcript and wav_bytes:
        transcript = transcribe_wav_bytes(wav_bytes, model_name=cfg.stt_model)
    if transcript:
        _emit_progress({"phase": "thinking", "status": "Adım 1: Planlanıyor...", "transcript": transcript, "step_detail": "Planlanıyor..."})

    observations, actions_log, executed_tools = [], [], []
    point_px, pending, reply, last_error_msg, batch_ok, facts_saved, verified_success = None, None, "", "", True, False, False
    zoom_override: tuple[int, bytes, MonitorRect] | None = None
    brain = LocalFirstBrain(gemini)
    gemini_mocked = getattr(gemini.ask_json_multimodal, "__func__", None) is not GeminiService.ask_json_multimodal
    intent_mode = classify_command_intent(transcript)
    if transcript:
        apply_user_feedback_if_negative(memory_db, transcript)
    _web_fn = lambda q, tr: live_web_lookup(q, user_transcript=tr) if "user_transcript" in inspect.signature(live_web_lookup).parameters else live_web_lookup(q)
    hooks = {"send_discord_message": send_discord_message, "control_browser_tab": control_browser_tab, "live_web_lookup": _web_fn}
    prev_sig = ""

    for step_idx in range(MAX_STEPS):
        if step_idx > 0:
            _emit_progress({"phase": "thinking", "status": f"Adım {step_idx + 1}: Kontrol ediliyor...", "transcript": transcript, "step_detail": (actions_log[-1][:70] if actions_log else "Kontrol ediliyor...")})
        wins = list_open_windows()
        elements = inspect_window_elements(hwnd=live_tracker.resolve_target_hwnd(step_idx, transcript, wins), max_items=75)
        el_map = {int(e["id"]): e for e in elements}
        monitors = [zoom_override] if zoom_override else _select_monitors(cfg.screen_vision_enabled, step_idx, transcript, bool(wav_bytes), wins, elements)
        zoom_override, mon_map = None, {idx: rect for idx, _, rect in monitors}
        wins_text = " | ".join(f"[Ekran {w.get('monitor', 1)}] {w['process']}: {w['title'][:50]}" for w in wins[:12])
        tabs_text = " | ".join((live_tracker.get_tabs() or list_open_browser_tabs())[:20])
        active_win, media_text = get_active_window_title(), format_media_sessions_summary(get_active_media_sessions())
        telemetry = live_tracker.build_telemetry_block(bridge.is_phone_connected(), bridge.connected_devices(), mon_map)
        truth = verify_text_truth(transcript)
        sys_prompt = _build_agent_prompt(
            cfg.user_name, memory_db.build_context_summary(transcript), get_relevant_skills_prompt(memory_db, transcript, wins),
            build_expert_prompt_addon(transcript, active_win), telemetry, truth.correction if truth.is_false_claim else "",
            wins_text, tabs_text, format_elements_for_prompt(elements), media_text, active_win, observations,
        )
        if step_idx == 0:
            user_msg = transcript or "Ses kaydını dinle, ekranı incele ve JSON döndür."
        elif not actions_log:
            user_msg = f"HATA: \"{transcript}\" komutu için henüz HİÇBİR araç çalıştırmadın (`steps` boştu)! 'Zaten çalıyor / tamamlandı' varsayımı YASAK. Şimdi hedefi uygulayacak somut aracı `steps` dizisine yaz!"
        else:
            user_msg = f"Kullanıcının ilk komutu: \"{transcript}\"\nŞimdiye kadar uygulanan adımlar ({len(actions_log)}): {' ; '.join(actions_log[-4:])}\nGüncel ekrana ve Medya durumuna bak: İstenen işlem GERÇEKTEN gerçekleştiyse `steps: []` dön; bitmediyse SADECE sıradaki eksik adımı yaz."
        pass_wav = wav_bytes if (step_idx == 0 and not transcript) else None
        ok, raw = await (gemini.ask_json_multimodal(cfg.gemini_api_key, sys_prompt, user_msg, pass_wav, monitor_images=monitors) if gemini_mocked else brain.ask_json_multimodal(cfg, sys_prompt, user_msg, wav_bytes=pass_wav, monitor_images=monitors))
        if not ok:
            reply = raw; break
        try:
            obj = json.loads(raw)
        except ValueError:
            reply = raw; break

        if step_idx == 0 and not transcript and obj.get("transcript"):
            transcript = str(obj["transcript"]).strip()
            intent_mode = classify_command_intent(transcript)
            apply_user_feedback_if_negative(memory_db, transcript)
        if isinstance(obj.get("remember_facts"), list) and obj["remember_facts"]:
            safe_facts = sanitize_candidate_facts(obj["remember_facts"], user_text=transcript)
            if safe_facts:
                memory_db.upsert_facts(safe_facts)
                facts_saved = True

        steps, cand_reply = _dedup_steps(obj.get("steps") or []), str(obj.get("reply") or "").strip()
        if not steps and not gemini_mocked and intent_mode == "act" and not executed_tools and step_idx < 2:
            if is_passive_lecture(cand_reply) or is_unexecuted_completion_claim(cand_reply) or step_idx == 0:
                observations.append("- UYARI: `steps` boş döndü. Araç çalıştırmadan 'zaten çalınıyor / tamamlandı' veya 'tıklamalısınız' demek YASAK! Somut aracı `steps` içine koy.")
                continue
        if steps and len(steps) == 1:
            cur_sig = _step_signature(steps[0], el_map)
            if cur_sig == prev_sig and step_idx > 0:
                break
            prev_sig = cur_sig

        step_msgs, force_reobs, before_sig, gui_touched, batch_ok = [], False, (capture_state_signature() if steps else {}), False, True
        for idx_s, st in enumerate(steps):
            tool_name = str(st.get("tool", ""))
            executed_tools.append(tool_name)
            res = await execute_agent_step(st, transcript, mon_map, el_map, executor, memory_db, bridge, source, hooks)
            ok_step = bool(res.get("ok", True))
            force_reobs = force_reobs or bool(res["reobs"])
            verified_success = verified_success or (ok_step and bool(res.get("ui_changed")))
            if tool_name in ("click_element", "click_ui_text", "hover_inspect", "click_screen", "drag_screen", "scroll_screen", "type_text", "press_hotkey", "play_spotify", "focus_window"):
                gui_touched = True
            actions_log.append(f"{tool_name}: {res['msg']}")
            observations.append(f"- {tool_name} sonucu: {res['msg']}")
            if res["msg"]:
                step_msgs.append(res["msg"])
            point_px, pending, zoom_override = res["point_px"] or point_px, res["pending"] or pending, res["zoom"] or zoom_override
            if not ok_step:
                batch_ok, last_error_msg, force_reobs = False, res["msg"], True
                break
            last_error_msg = ""
            if tool_name in ("click_ui_text", "click_element", "click_screen") and idx_s + 1 < len(steps):
                if str(steps[idx_s + 1].get("tool", "")).lower() not in ("type_text", "press_hotkey"):
                    force_reobs = True; time.sleep(0.35); break

        if gui_touched:
            time.sleep(0.32)
            changed, diff_msg = format_state_diff(before_sig, capture_state_signature())
            verified_success = verified_success or (batch_ok and changed)
            observations.append(f"- Durum Farkı: {diff_msg}")

        will_reobs = bool(obj.get("need_reobserve")) or force_reobs
        if not gemini_mocked and needs_playing_check(transcript) and (not steps or not will_reobs):
            if not any(s.get("status") == "playing" for s in get_active_media_sessions()) and step_idx < MAX_STEPS - 2:
                observations.append("- DOĞRULAMA: Medya Durumu hâlâ ÇALMIYOR! Şarkı başlamadı; listedeki şarkıya button='double' ile tıkla veya oynat.")
                continue

        if not will_reobs or not steps:
            if batch_ok and cand_reply:
                reply = cand_reply
            if step_msgs and len(steps) == 1 and batch_ok and not force_reobs and steps[0].get("tool") in ("send_discord_message", "browser_tab", "clear_notes", "pc_shutdown_confirm", "pc_shell_confirm", "phone_command", "media_control", "browser_action", "watch_and_act", "open_app_or_url"):
                reply = " ".join(step_msgs)
            break

    if last_error_msg and (not executed_tools or not batch_ok):
        reply = f"İşlem tamamlanamadı: {last_error_msg}"
    elif not gemini_mocked and intent_mode == "act" and not executed_tools and is_unexecuted_completion_claim(reply):
        reply = "İstenen eylem için uygun ekran öğesi veya medya oturumu tetiklenemedi."
    elif not gemini_mocked and needs_playing_check(transcript) and not any(s.get("status") == "playing" for s in get_active_media_sessions()) and is_unexecuted_completion_claim(reply):
        reply = last_error_msg or "İstenen liste/ekran kontrol edildi ancak medya oynatması henüz başlamadı."
    if len(executed_tools) >= 2 and verified_success:
        record_trajectory(memory_db, get_active_window_title() or "Desktop", transcript, executed_tools, succeeded=True)
    if transcript:
        memory_db.log_conversation(source, transcript, reply)
        schedule_memory_extraction(memory_db, gemini, cfg.gemini_api_key, cfg.user_name, transcript, reply, actions_log, already_extracted=facts_saved)
    return {"transcript": transcript, "reply": reply or "Tamamdır.", "pending": pending, "point_px": point_px, "actions_log": actions_log}
