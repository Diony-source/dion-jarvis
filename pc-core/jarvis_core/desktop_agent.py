"""Multi-step ReAct desktop GUI agent with dual-monitor vision, tab discovery, and memory."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_tabs import control_browser_tab, list_open_browser_tabs
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.media_controller import play_spotify_track, play_youtube_video, send_media_key
from jarvis_core.memory_db import MemoryDb
from jarvis_core.memory_extractor import schedule_memory_extraction
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.screen_actor import get_active_window_title, perform_screen_action
from jarvis_core.screen_vision import MonitorRect, capture_all_monitors
from jarvis_core.web_research import live_web_lookup
from jarvis_core.win_automation import focus_window, list_open_windows, paste_text, press_hotkey, send_discord_message

logger = logging.getLogger("jarvis.agent")


def _build_agent_prompt(user_name: str, context: str, wins_text: str, tabs_text: str, active_win: str, observations: list[str]) -> str:
    obs_block = ("\n\nÖnceki Adım Gözlemleri:\n" + "\n".join(observations)) if observations else ""
    mem_block = f"\n\nİkinci Beyin (Hafıza):\n{context}" if context else ""
    return (
        f"Sen {user_name} adlı kullanıcının Windows PC ve telefonunu yöneten çok adımlı Türkçe masaüstü ajanı Jarvis'sin. "
        "Verilen ekran görüntülerinin TAMAMINI (Ekran 1, Ekran 2) ve pencere/sekme listelerini incele, SADECE şu JSON şemasında dön:\n"
        '{"transcript":"","steps":[],"need_reobserve":false,"remember_facts":[],"reply":""}\n'
        "Desteklenen `steps` araçları:\n"
        '- {"tool":"send_discord_message","recipient":"kişi adı","message":"mesaj"}\n'
        '- {"tool":"browser_tab","tab_query":"sekme başlığından kelime","action":"switch|pause_video|play_video|mute_tab|close_tab|open_tab_search","return_to_previous":true}\n'
        '- {"tool":"focus_window","query":"pencere veya uygulama adı"}\n'
        '- {"tool":"click_screen","monitor":1,"x_norm":500,"y_norm":300,"double":false}\n'
        '- {"tool":"type_text","text":"yazılacak metin","press_enter":true}\n'
        '- {"tool":"press_hotkey","keys":["ctrl","k"]}\n'
        '- {"tool":"play_spotify","query":"sanatçı şarkı"}\n'
        '- {"tool":"play_youtube","query":"video veya belgesel adı"}\n'
        '- {"tool":"media_key","action":"play_pause|next|prev"}\n'
        '- {"tool":"open_app_or_url","target":"uygulama veya url"}\n'
        '- {"tool":"web_lookup","query":"hava durumu veya güncel arama"} (mutlaka need_reobserve:true)\n'
        '- {"tool":"phone_command","utterance":"telefon veya whatsapp komutu"}\n'
        '- {"tool":"save_note","content":"not"} / {"tool":"save_task","title":"görev"}\n'
        '- {"tool":"pc_shutdown_confirm","minutes":5} / {"tool":"pc_shell_confirm","cmd":"komut"}\n'
        "Önemli Stratejiler:\n"
        "1) Ekranda açık WhatsApp / sohbet penceresine mesaj yaz dendiğinde: Ekran 1/2 içinde o pencerenin alt mesaj yazma kutusunu bul (`click_screen` ile ilgili `monitor` + `[x_norm, y_norm]` ver) ve hemen ardından `type_text` (`press_enter: true`) ekle.\n"
        "2) 'İngilizce şarkı çalan sekmeyi durdur' gibi tariflerde: önce `Açık Tarayıcı Sekmeleri` ve `Açık Pencereler`de İngilizce şarkı başlığını bulup `browser_tab` (`tab_query` = gerçek başlık kelimesi, `action: 'pause_video'`, `return_to_previous: true`) kullan. Başlıklar görünmüyorsa `browser_tab` (`action: 'open_tab_search'`) + `need_reobserve: true` dön, 2. turda açık sekme listesinden doğru sekmeye tıklayıp `k` ile durdur.\n"
        "3) Tool çağırmadan bir şeyi yaptığını veya kontrol ettiğini ASLA iddia etme. `reply` markdown/emoji içermeyen 1-2 net cümle olsun.\n"
        f"Aktif Pencere: {active_win or '-'}\nAçık Pencereler: {wins_text or '-'}\nAçık Tarayıcı Sekmeleri: {tabs_text or '-'}{mem_block}{obs_block}"
    )


async def _exec_step(
    step: dict[str, Any],
    transcript: str,
    mon_map: dict[int, MonitorRect],
    executor: PcExecutor,
    memory_db: MemoryDb,
    bridge: BridgeHub,
    source: str,
) -> tuple[str, tuple[int, int] | None, dict[str, str] | None]:
    tool = str(step.get("tool", "")).strip().lower()
    if tool == "send_discord_message":
        return send_discord_message(str(step.get("recipient", "")), str(step.get("message", ""))), None, None
    if tool == "browser_tab":
        return control_browser_tab(str(step.get("tab_query", "")), str(step.get("action", "switch")), bool(step.get("return_to_previous", False))), None, None
    if tool == "focus_window":
        _, msg = focus_window(str(step.get("query", "")))
        return msg, None, None
    if tool == "click_screen":
        mon_idx = int(step.get("monitor", 1) or 1)
        rect = mon_map.get(mon_idx) or next(iter(mon_map.values()), None)
        if not rect:
            return "Ekran koordinatı bulunamadı.", None, None
        px, py = rect.map_normalized_point(float(step.get("x_norm", 500)), float(step.get("y_norm", 500)))
        _, msg = perform_screen_action("double_click" if step.get("double") else "click", px, py, context_text=transcript)
        return msg, (px, py), None
    if tool == "type_text":
        return paste_text(str(step.get("text", "")), bool(step.get("press_enter", True))), None, None
    if tool == "press_hotkey":
        return press_hotkey([str(k) for k in (step.get("keys") or [])]), None, None
    if tool == "play_spotify":
        q = str(step.get("query", ""))
        memory_db.set_fact("son_acilan_muzik", q)
        return play_spotify_track(q), None, None
    if tool == "play_youtube":
        return play_youtube_video(str(step.get("query", ""))), None, None
    if tool == "media_key":
        return send_media_key(str(step.get("action", "play_pause"))), None, None
    if tool == "open_app_or_url":
        return executor.open_app_or_url(str(step.get("target", ""))), None, None
    if tool == "web_lookup":
        return live_web_lookup(str(step.get("query", "") or transcript)), None, None
    if tool == "phone_command":
        return await bridge.send_phone_action("utterance", {"text": str(step.get("utterance", "") or transcript)}), None, None
    if tool == "save_note":
        c = str(step.get("content", "")).strip()
        if c:
            memory_db.add_note(c, source=source)
        return f"Not kaydedildi: {c}", None, None
    if tool == "save_task":
        t = str(step.get("title", "")).strip()
        if t:
            memory_db.add_task(t, source=source)
        return f"Görev eklendi: {t}", None, None
    if tool == "pc_shutdown_confirm":
        p = executor.queue_shutdown(int(step.get("minutes", 1) or 1))
        return f"Onay gerekiyor: {p.summary}", None, {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}
    if tool == "pc_shell_confirm":
        _, msg, p = executor.queue_shell_command(str(step.get("cmd", "")))
        pd = None if not p else {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}
        return msg, None, pd
    return f"Bilinmeyen araç: {tool}", None, None


async def run_agent_turn(
    wav_bytes: bytes | None,
    text_prompt: str,
    source: str,
    config_store: ConfigStore,
    memory_db: MemoryDb,
    executor: PcExecutor,
    gemini: GeminiService,
    bridge: BridgeHub,
) -> dict[str, Any]:
    cfg = config_store.config
    transcript = text_prompt.strip()
    observations, actions_log = [], []
    point_px: tuple[int, int] | None = None
    pending: dict[str, str] | None = None
    reply = ""

    for step_idx in range(3):
        monitors = capture_all_monitors() if (cfg.screen_vision_enabled or step_idx > 0) else []
        mon_map = {idx: rect for idx, _, rect in monitors}
        wins_text = " | ".join(f"[Ekran {w.get('monitor', 1)}] {w['process']}: {w['title'][:55]}" for w in list_open_windows()[:14])
        tabs_text = " | ".join(list_open_browser_tabs()[:20])
        sys_prompt = _build_agent_prompt(cfg.user_name, memory_db.build_context_summary(transcript), wins_text, tabs_text, get_active_window_title(), observations)
        user_msg = "Ses kaydını dinle, Ekran 1 ve Ekran 2'yi incele ve JSON döndür." if (wav_bytes and step_idx == 0) else (transcript or "Gözlem sonucuna göre sıradaki adımı uygula veya yanıtla.")
        ok, raw = await gemini.ask_json_multimodal(cfg.gemini_api_key, sys_prompt, user_msg, wav_bytes if step_idx == 0 else None, monitor_images=monitors)
        if not ok:
            reply = raw
            break
        try:
            obj = json.loads(raw)
        except ValueError:
            reply = raw
            break

        if obj.get("transcript"):
            transcript = str(obj["transcript"]).strip()
        if isinstance(obj.get("remember_facts"), list) and obj["remember_facts"]:
            memory_db.upsert_facts(obj["remember_facts"])

        steps = obj.get("steps") or []
        reply = str(obj.get("reply") or "").strip() or reply
        step_msgs: list[str] = []
        for st in steps[:5]:
            if isinstance(st, dict):
                msg, pt, pd = await _exec_step(st, transcript, mon_map, executor, memory_db, bridge, source)
                actions_log.append(f"{st.get('tool')}: {msg}")
                observations.append(f"- {st.get('tool')} sonucu: {msg}")
                if msg:
                    step_msgs.append(msg)
                if pt:
                    point_px = pt
                if pd:
                    pending = pd

        need_reobs = bool(obj.get("need_reobserve")) or any(isinstance(s, dict) and s.get("tool") == "web_lookup" for s in steps)
        if not need_reobs or not steps:
            if step_msgs and len(steps) == 1 and isinstance(steps[0], dict) and steps[0].get("tool") in ("web_lookup", "send_discord_message", "browser_tab", "pc_shutdown_confirm", "pc_shell_confirm", "phone_command"):
                reply = " ".join(step_msgs)
            break
        time.sleep(0.35)

    if transcript:
        memory_db.log_conversation(source, transcript, reply)
        schedule_memory_extraction(memory_db, gemini, cfg.gemini_api_key, cfg.user_name, transcript, reply, actions_log)
    return {"transcript": transcript, "reply": reply or "Tamamdır.", "pending": pending, "point_px": point_px, "actions_log": actions_log}
