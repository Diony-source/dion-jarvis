"""<1s single-shot API/Tool-first multi-action command brain (zero raw-JSON leakage)."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from jarvis_core.app_launcher import close_installed_app
from jarvis_core.brain_engine import LocalFirstBrain
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_bridge import browser_bridge, execute_browser_action
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.input_driver import send_vk_chord
from jarvis_core.media_controller import build_hardware_briefing, play_spotify_track, play_youtube_video
from jarvis_core.media_session import control_media, format_media_sessions_summary, get_active_media_sessions
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.screen_actor import perform_screen_action
from jarvis_core.spotify_api import is_spotify_connected, spotify_api_control, spotify_api_play
from jarvis_core.spotify_skill import ensure_spotify_front
from jarvis_core.watcher_service import watcher_service
from jarvis_core.web_dom_agent import run_web_dom_agent
from jarvis_core.web_research import live_web_lookup
from jarvis_core.whatsapp_desktop import send_whatsapp_desktop_message
from jarvis_core.win_automation import press_hotkey, send_discord_message

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
_EXPLICIT_VISION_CUES = (
    "ekranima bak", "ekranda ne", "ekrandaki", "bu ekranda", "su hatayi oku",
    "imlecin altinda", "ekran goruntusu", "penceredeki butona", "ekrani oku",
)

_FAST_SYS_PROMPT = (
    "Sen Dion'un Türkçe Windows masaüstü asistanı Jarvis'sin. Tek seferde DOĞRU aracı seç, SADECE JSON obje dön.\n"
    'Şema: {"actions":[{"tool":"...","args":{}}],"reply":""} (birden fazla eylem gerekiyorsa actions içine sırayla koy)\n'
    "Araçlar:\n"
    '- spotify_play: {"query":"şarkı/sanatçı","playlist":"çalma listesi adı (yoksa boş)","radio":false} (KURAL: Liste adlarını ASLA İngilizceye çevirme; "Haftalık Keşif" ise "Haftalık Keşif" yaz)\n'
    '- spotify_control: {"action":"play|pause|next|prev|shuffle_on|shuffle_off|smart_mix_on|smart_mix_off|repeat_context|repeat_track|repeat_off|volume","volume_percent":50}\n'
    '- youtube_play: {"query":"somut video/şarkı"} ("herhangi bir İngilizce şarkı" -> "The Weeknd Blinding Lights"; genel Shorts istendiyse -> "YouTube Shorts")\n'
    '- browser_control: {"action":"pause_video|play_video|seek_video|set_rate|set_volume|skip_ad|switch_tab|close_tab|mute_tab|open_new_tab","tab_query":"sekme/video adı (örn Kick veya YouTube)","seconds":135,"rate":1.5,"volume_percent":5,"url":""}\n'
    '- whatsapp_send: {"recipient":"kendime | kişi veya grup adı | boş(açık sohbet)","message":"mesaj"} (WhatsApp masaüstü uygulamasıdır; ASLA web_dom_agent seçme!)\n'
    '- scroll_control: {"mode":"on_video_end|next_item|continuous|stop|single","direction":"down|up"} ("videolar/Shorts/Reels bittikçe veya bitince kaydır" -> on_video_end; "kaydırmayı durdur/kaydırma" -> stop; "şimdi sonrakine geç" -> next_item; YALNIZCA "sürekli/yavaşça kaydır" denirse -> continuous)\n'
    '- web_dom_agent: {"goal":"yapılacak web görevi","start_url":"https://x.com","tab_query":"sekme ipucu"}\n'
    '- discord_send: {"recipient":"kişi adı (mevcut/açık sohbette BOŞ bırak)","message":"mesaj"} (ASLA recipient="active" yazma)\n'
    '- daily_briefing: {} | open_app_or_url: {"target":"uygulama veya url"} | close_app: {"target":"kapatılacak uygulama/oyun (örn Overwatch, Spotify, WhatsApp)"} | web_lookup: {"query":"arama"}\n'
    '- watch_and_act: {"condition":"media_ended|delay_seconds","wait_seconds":15,"then_tool":"scroll_screen"}\n'
    '- chat: {} (sohbet -> reply doldur) | vision_agent: {} (ekrana bakmak VEYA oyun/masaüstü içindeki özel bir butona/karaktere tıklamak gerektiğinde seç; ASLA "aracım yok" deyip reddetme!)'
)


def is_explicit_screen_request(text: str) -> bool:
    folded = re.sub(r"\s+", " ", (text or "").strip().translate(_TR_FOLD).lower())
    return any(cue in folded for cue in _EXPLICIT_VISION_CUES)


def _salvage_tool_objects(raw: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    depth, start = 0, -1
    in_str, esc = False, False
    for i, ch in enumerate(raw):
        if esc:
            esc = False; continue
        if ch == "\\" and in_str:
            esc = True; continue
        if ch == '"':
            in_str = not in_str; continue
        if in_str:
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start != -1:
                try:
                    item = json.loads(raw[start : i + 1])
                    if isinstance(item, dict) and item.get("tool"):
                        found.append(item)
                except ValueError:
                    pass
                start = -1
    return found


def _safe_parse_plan(raw: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return {"actions": [x for x in parsed if isinstance(x, dict)], "reply": ""}
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass
    salvaged = _salvage_tool_objects(raw)
    return {"actions": salvaged, "reply": ""} if salvaged else None


def _fallback_spotify_shuffle(action: str) -> tuple[bool, str]:
    win = ensure_spotify_front(wait_sec=2.0)
    if not win or not win.get("rect"):
        return False, "Spotify penceresi bulunamadı."
    rl, rt, rw, rh = win["rect"]
    if action in ("smart_mix_on", "smart_mix_off"):
        perform_screen_action("click", int(rl + rw // 2 - 85), int(rt + rh - 56), context_text="Spotify Shuffle Button")
        return True, "Spotify Akıllı Mix/Karışık butonuna basıldı."
    send_vk_chord([0x11, 0x53])
    return True, f"Spotify karışık geçişi gönderildi ({action})."


def _build_daily_briefing(text: str, memory_db: MemoryDb) -> str:
    weather = live_web_lookup("hava durumu", user_transcript=text)
    hw = build_hardware_briefing(memory_db)
    tasks = memory_db.list_tasks(include_done=False, limit=3)
    notes = memory_db.list_notes(limit=3)
    media = format_media_sessions_summary(get_active_media_sessions())
    t_str = ("Açık görevler: " + ", ".join(t["title"] for t in tasks) + ".") if tasks else "Açık görev yok."
    n_str = ("Son notlar: " + ", ".join(n["content"][:40] for n in notes) + ".") if notes else ""
    m_str = f"Medya: {media}." if media and media != "-" else ""
    return " ".join(p.strip() for p in (weather, t_str, n_str, m_str, hw) if p and p.strip())


async def _run_one_action(
    tool: str, args: dict[str, Any], reply_hint: str, text: str,
    config_store: ConfigStore, memory_db: MemoryDb, executor: PcExecutor, gemini: GeminiService,
) -> dict[str, Any]:
    cfg = config_store.config
    if tool == "vision_agent":
        return {"delegate_vision": True}
    if tool == "chat":
        return {"reply": reply_hint or "Dinliyorum."}
    if tool == "spotify_play":
        q, pl, radio = str(args.get("query") or ""), str(args.get("playlist") or ""), bool(args.get("radio", False))
        if is_spotify_connected(config_store.data_dir, cfg.spotify_client_id):
            ok, msg = spotify_api_play(config_store.data_dir, cfg.spotify_client_id, query=q, playlist=pl, radio=radio)
            if not ok and pl and "listesi bulunamadı" in msg:
                return {"delegate_vision": True}
            return {"reply": msg}
        return {"delegate_vision": True} if pl else {"reply": play_spotify_track(q or text)}
    if tool == "spotify_control":
        act, vol = str(args.get("action") or "play_pause").strip().lower(), args.get("volume_percent")
        if is_spotify_connected(config_store.data_dir, cfg.spotify_client_id):
            _, msg = spotify_api_control(config_store.data_dir, cfg.spotify_client_id, act, volume_percent=(int(vol) if vol is not None else None))
            return {"reply": msg}
        if act in ("shuffle_on", "shuffle_off", "smart_mix_on", "smart_mix_off"):
            return {"reply": _fallback_spotify_shuffle(act)[1]}
        return {"reply": control_media(act, app_hint="spotify")[1]}
    if tool == "youtube_play":
        return {"reply": play_youtube_video(str(args.get("query") or text))}
    if tool == "browser_control":
        act = str(args.get("action") or "switch_tab").strip().lower()
        if act == "open_new_tab":
            return {"reply": executor.open_new_tab(str(args.get("url") or "https://www.youtube.com"))}
        sec, rate, vol = args.get("seconds"), args.get("rate"), args.get("volume_percent")
        _, msg = await execute_browser_action(act, tab_query=str(args.get("tab_query") or ""), seconds=(float(sec) if sec is not None else None), rate=(float(rate) if rate is not None else None), target_text=str(args.get("target_text") or ""), volume_percent=(int(vol) if vol is not None else None))
        return {"reply": msg}
    if tool == "whatsapp_send":
        _, msg = send_whatsapp_desktop_message(str(args.get("recipient") or ""), str(args.get("message") or ""))
        return {"reply": msg}
    if tool == "scroll_control":
        mode, d = str(args.get("mode") or "single").lower(), str(args.get("direction") or "down").lower()
        folded_txt = re.sub(r"\s+", " ", (text or "").strip().translate(_TR_FOLD).lower())
        if mode == "stop":
            watcher_service.cancel_watch()
            if browser_bridge.is_connected():
                await browser_bridge.call_rpc("stop_shorts_auto_advance", timeout=1.0)
            return {"reply": "Kaydırma durduruldu."}
        if mode == "on_video_end" or any(c in folded_txt for c in ("bittikce", "bitince", "biter bitmez", "sona erdikce", "her video bittiginde")):
            return {"reply": watcher_service.start_video_end_scroll_loop(d, loop=asyncio.get_running_loop())}
        if mode == "continuous":
            return {"reply": watcher_service.start_continuous_scroll(d)}
        if mode == "next_item":
            if browser_bridge.is_connected():
                _, msg = await execute_browser_action("next_short")
                return {"reply": msg}
            return {"reply": press_hotkey(["down" if d == "down" else "up"])}
        _, msg = perform_screen_action("scroll", 960, 540, context_text="Quick scroll", scroll_delta=(420 if d == "up" else -420))
        return {"reply": msg}
    if tool == "web_dom_agent":
        _, msg = await run_web_dom_agent(str(args.get("goal") or text), str(args.get("start_url") or ""), str(args.get("tab_query") or ""), cfg, gemini)
        return {"reply": msg}
    if tool == "daily_briefing":
        return {"reply": _build_daily_briefing(text, memory_db)}
    if tool == "discord_send":
        return {"reply": send_discord_message(str(args.get("recipient") or ""), str(args.get("message") or ""))}
    if tool == "open_app_or_url":
        return {"reply": executor.open_app_or_url(str(args.get("target") or text))}
    if tool == "close_app":
        _, msg = close_installed_app(str(args.get("target") or text))
        return {"reply": msg}
    if tool == "web_lookup":
        return {"reply": live_web_lookup(str(args.get("query") or text), user_transcript=text)}
    if tool == "watch_and_act":
        folded_txt = re.sub(r"\s+", " ", (text or "").strip().translate(_TR_FOLD).lower())
        if any(c in folded_txt for c in ("bittikce", "sona erdikce", "her video bittiginde", "shortslar", "shorts lar", "reelslar")):
            return {"reply": watcher_service.start_video_end_scroll_loop("down", loop=asyncio.get_running_loop())}
        return {"reply": watcher_service.schedule_watch(str(args.get("condition") or "media_ended").lower(), float(args.get("wait_seconds") or 15.0), {"tool": str(args.get("then_tool") or "scroll_screen"), **(args.get("then_args") or {})})}
    return {"reply": reply_hint or "Komut için uygun araç bulunamadı."}


async def dispatch_fast_command(
    text: str, source: str, config_store: ConfigStore, memory_db: MemoryDb,
    executor: PcExecutor, gemini: GeminiService, bridge: BridgeHub,
) -> dict[str, Any]:
    """Routes normal & multi-step commands in <1s without screenshots or raw JSON leakage."""
    del source, bridge
    if is_explicit_screen_request(text):
        return {"delegate_vision": True}
    cfg = config_store.config
    sys_prompt = f"{_FAST_SYS_PROMPT}\nKullanıcı: {cfg.user_name}\nHafıza: {memory_db.build_context_summary(text)}"
    ok, raw = await LocalFirstBrain(gemini).ask_fast_text_json(cfg, sys_prompt, text)
    if not ok:
        return {"reply": raw or "Model yanıt vermedi."}
    obj = _safe_parse_plan(raw)
    if obj is None:
        return {"reply": "Komut işlenirken yanıt yarım kaldı, lütfen tekrar dener misin?"}
    actions = obj.get("actions") if isinstance(obj.get("actions"), list) else [{"tool": obj.get("tool"), "args": obj.get("args") or {}}]
    top_reply = str(obj.get("reply") or "").strip()
    msgs: list[str] = []
    for idx, act_item in enumerate(actions[:4]):
        if not isinstance(act_item, dict):
            continue
        res = await _run_one_action(str(act_item.get("tool") or "").strip().lower(), act_item.get("args") if isinstance(act_item.get("args"), dict) else {}, str(act_item.get("reply") or top_reply).strip(), text, config_store, memory_db, executor, gemini)
        if res.get("delegate_vision"):
            return res
        if res.get("reply"):
            msgs.append(str(res["reply"]).strip())
        if idx + 1 < len(actions[:4]):
            await asyncio.sleep(0.30)
    return {"reply": " ".join(msgs) or top_reply or "Tamamdır."}
