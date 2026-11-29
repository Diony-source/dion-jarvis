"""<1s single-shot API/Tool-first command brain (zero screenshot loops for normal tasks)."""

from __future__ import annotations

import json
import re
from typing import Any

from jarvis_core.brain_engine import LocalFirstBrain
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_bridge import execute_browser_action
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.input_driver import send_vk_chord
from jarvis_core.media_controller import build_hardware_briefing, play_spotify_track, play_youtube_video
from jarvis_core.media_session import control_media, format_media_sessions_summary, get_active_media_sessions
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.spotify_api import is_spotify_connected, spotify_api_control, spotify_api_play
from jarvis_core.spotify_skill import ensure_spotify_front
from jarvis_core.watcher_service import watcher_service
from jarvis_core.web_dom_agent import run_web_dom_agent
from jarvis_core.web_research import live_web_lookup
from jarvis_core.win_automation import send_discord_message

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
_EXPLICIT_VISION_CUES = (
    "ekranima bak", "ekranda ne", "ekrandaki", "bu ekranda", "su hatayi oku",
    "imlecin altinda", "ekran goruntusu", "penceredeki butona", "ekrani oku",
)

_FAST_SYS_PROMPT = (
    "Sen Dion'un Türkçe Windows masaüstü asistanı Jarvis'sin. Tek seferde DOĞRU aracı seç, SADECE JSON dön.\n"
    'Şema: {"tool":"spotify_play|spotify_control|youtube_play|browser_control|daily_briefing|discord_send|open_app_or_url|web_lookup|watch_and_act|chat|vision_agent","args":{},"reply":""}\n'
    "Araçlar ve args:\n"
    '- spotify_play: {"query":"şarkı veya sanatçı","playlist":"çalma listesi adı (yoksa boş)","radio":false} (playlist veya şarkı/radyo aç)\n'
    '- spotify_control: {"action":"play|pause|next|prev|shuffle_on|shuffle_off|smart_mix_on|smart_mix_off|repeat_context|repeat_track|repeat_off|volume","volume_percent":50}\n'
    '- youtube_play: {"query":"somut video/şarkı araması"} (ÖNEMLİ: "herhangi bir İngilizce şarkı" denirse args.query içine gerçek popüler İngilizce şarkı yaz, örn "The Weeknd Blinding Lights")\n'
    '- browser_control: {"action":"pause_video|play_video|seek_video|set_rate|skip_ad|switch_tab|close_tab|mute_tab|open_new_tab","tab_query":"sekme/video adı (örn Mabel Matiz veya YouTube)","seconds":135,"rate":1.5,"url":""}\n'
    '- web_dom_agent: {"goal":"yapılacak tam web görevi","start_url":"https://x.com (gerekliyse)","tab_query":"sekme ipucu"} (Twitter/X beğeni-retweet, sitede buton tıklama, form/üye olma, yorum yazma gibi çok adımlı web işlemleri)\n'
    '- daily_briefing: {} ("günlük raporumu ver / gün özeti / durum raporu")\n'
    '- discord_send: {"recipient":"kişi veya kanal","message":"mesaj"} / open_app_or_url: {"target":"uygulama veya url"}\n'
    '- web_lookup: {"query":"güncel arama"} / watch_and_act: {"condition":"media_ended|delay_seconds","wait_seconds":15,"then_tool":"scroll_screen"}\n'
    '- chat: {} (yalnızca sohbet veya bilgi sorusu -> reply doldur)\n'
    '- vision_agent: {} (YALNIZCA ekranı görerek özel bir masaüstü/web arayüzüne tıklamak şartsa)\n'
    "Kural: YouTube/Spotify/tarayıcı medya kontrolünde ASLA vision_agent seçme; ilgili doğrudan aracı seç."
)


def is_explicit_screen_request(text: str) -> bool:
    folded = re.sub(r"\s+", " ", (text or "").strip().translate(_TR_FOLD).lower())
    return any(cue in folded for cue in _EXPLICIT_VISION_CUES)


def _fallback_spotify_shuffle(action: str) -> tuple[bool, str]:
    win = ensure_spotify_front(wait_sec=2.0)
    if not win:
        return False, "Spotify penceresi bulunamadı."
    send_vk_chord([0x11, 0x53])
    return True, f"Spotify karışık/Akıllı Mix geçişi gönderildi ({action}); kesin durum için Spotify API bağlanabilir."


def _build_daily_briefing(text: str, memory_db: MemoryDb) -> str:
    weather = live_web_lookup("hava durumu", user_transcript=text)
    hw = build_hardware_briefing(memory_db)
    tasks = memory_db.list_tasks(include_done=False, limit=3)
    notes = memory_db.list_notes(limit=3)
    media = format_media_sessions_summary(get_active_media_sessions())
    t_str = ("Açık görevler: " + ", ".join(t["title"] for t in tasks) + ".") if tasks else "Açık görev yok."
    n_str = ("Son notlar: " + ", ".join(n["content"][:40] for n in notes) + ".") if notes else ""
    m_str = f"Medya: {media}." if media and media != "-" else ""
    parts = [p.strip() for p in (weather, t_str, n_str, m_str, hw) if p and p.strip()]
    return " ".join(parts[:4])


async def dispatch_fast_command(
    text: str,
    source: str,
    config_store: ConfigStore,
    memory_db: MemoryDb,
    executor: PcExecutor,
    gemini: GeminiService,
    bridge: BridgeHub,
) -> dict[str, Any]:
    """Routes normal commands in <1s without screenshots; delegates to vision only when strictly needed."""
    del source, bridge
    if is_explicit_screen_request(text):
        return {"delegate_vision": True}

    cfg = config_store.config
    brain = LocalFirstBrain(gemini)
    sys_prompt = f"{_FAST_SYS_PROMPT}\nKullanıcı: {cfg.user_name}\nHafıza: {memory_db.build_context_summary(text)}"
    ok, raw = await brain.ask_fast_text_json(cfg, sys_prompt, text)
    if not ok:
        return {"reply": raw or "Model yanıt vermedi."}
    try:
        obj = json.loads(raw)
    except ValueError:
        return {"reply": raw}

    tool = str(obj.get("tool") or "").strip().lower()
    args = obj.get("args") if isinstance(obj.get("args"), dict) else {}
    reply = str(obj.get("reply") or "").strip()

    if tool == "vision_agent":
        return {"delegate_vision": True}

    if tool == "chat":
        return {"reply": reply or "Dinliyorum."}

    if tool == "spotify_play":
        q = str(args.get("query") or "")
        pl = str(args.get("playlist") or "")
        radio = bool(args.get("radio", False))
        if is_spotify_connected(config_store.data_dir, cfg.spotify_client_id):
            _, msg = spotify_api_play(config_store.data_dir, cfg.spotify_client_id, query=q, playlist=pl, radio=radio)
            return {"reply": msg}
        if pl:
            return {"delegate_vision": True}
        return {"reply": play_spotify_track(q or text)}

    if tool == "spotify_control":
        act = str(args.get("action") or "play_pause").strip().lower()
        vol = args.get("volume_percent")
        if is_spotify_connected(config_store.data_dir, cfg.spotify_client_id):
            _, msg = spotify_api_control(config_store.data_dir, cfg.spotify_client_id, act, volume_percent=(int(vol) if vol is not None else None))
            return {"reply": msg}
        if act in ("shuffle_on", "shuffle_off", "smart_mix_on", "smart_mix_off"):
            _, msg = _fallback_spotify_shuffle(act)
            return {"reply": msg}
        _, msg = control_media(act, app_hint="spotify")
        return {"reply": msg}

    if tool == "youtube_play":
        return {"reply": play_youtube_video(str(args.get("query") or text))}

    if tool == "browser_control":
        act = str(args.get("action") or "switch_tab").strip().lower()
        if act == "open_new_tab":
            return {"reply": executor.open_new_tab(str(args.get("url") or "https://www.youtube.com"))}
        sec, rate = args.get("seconds"), args.get("rate")
        _, msg = await execute_browser_action(
            act, tab_query=str(args.get("tab_query") or ""),
            seconds=(float(sec) if sec is not None else None),
            rate=(float(rate) if rate is not None else None),
            target_text=str(args.get("target_text") or ""),
        )
        return {"reply": msg}

    if tool == "web_dom_agent":
        _, msg = await run_web_dom_agent(
            str(args.get("goal") or text), str(args.get("start_url") or ""), str(args.get("tab_query") or ""), cfg, gemini,
        )
        return {"reply": msg}

    if tool == "daily_briefing":
        return {"reply": _build_daily_briefing(text, memory_db)}

    if tool == "discord_send":
        return {"reply": send_discord_message(str(args.get("recipient") or ""), str(args.get("message") or ""))}

    if tool == "open_app_or_url":
        return {"reply": executor.open_app_or_url(str(args.get("target") or text))}

    if tool == "web_lookup":
        return {"reply": live_web_lookup(str(args.get("query") or text), user_transcript=text)}

    if tool == "watch_and_act":
        msg = watcher_service.schedule_watch(
            str(args.get("condition") or "media_ended").lower(),
            float(args.get("wait_seconds") or 15.0),
            {"tool": str(args.get("then_tool") or "scroll_screen"), **(args.get("then_args") or {})},
        )
        return {"reply": msg}

    return {"reply": reply or "Komut için uygun araç bulunamadı."}
