"""Multi-step universal Web DOM ReAct agent via Browser Bridge extension (X/Twitter, YouTube, web apps)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from jarvis_core.brain_engine import LocalFirstBrain
from jarvis_core.browser_bridge import browser_bridge
from jarvis_core.config_store import PcConfig
from jarvis_core.gemini_service import GeminiService

logger = logging.getLogger("jarvis.web_dom")

_DOM_SYS_PROMPT = (
    "Sen web tarayıcısındaki canlı HTML DOM öğelerini okuyup adım adım yöneten Jarvis Web Ajanısın. SADECE JSON dön.\n"
    'Şema: {"action":"dom_click|dom_type|dom_scroll|seek_video|play_video|pause_video|set_rate|done","target_id":0,"text":"","press_enter":false,"direction":"down","seconds":0,"rate":1.0,"reply":""}\n'
    "Kurallar:\n"
    "1) Her adımda SADECE TEK mantıklı DOM eylemi seç (örn. önce 'like' tıkla, sonraki adımda 'retweet' tıkla, sonra açılan 'retweetConfirm / Repost / Yeniden gönder' onayına tıkla).\n"
    "2) X/Twitter'da Retweet ikonuna (`testid=retweet`) bastıktan sonra açılan menüdeki onay öğesini (`testid=retweetConfirm` veya 'Repost'/'Yeniden gönder') tıklamadan `done` DEME!\n"
    "3) DOM üzerinde tüm alt hedefler (`unlike`, `unretweet` veya istenen sonuç) doğrulandığında `action: 'done'` ve kısa Türkçe `reply` dön."
)


def _format_dom_snapshot(snap: dict[str, Any]) -> str:
    page = snap.get("page") or {}
    vid = snap.get("video")
    els = snap.get("elements") or []
    lines = [f"Sayfa: {page.get('title', '-')[:60]} | URL: {page.get('url', '-')[:80]}"]
    if vid:
        lines.append(f"Video: {vid.get('currentTime', 0)}s / {vid.get('duration', 0)}s | paused={vid.get('paused')} | rate={vid.get('rate')}x")
    el_strs: list[str] = []
    for el in els[:55]:
        parts = [f"[{el.get('id')}] {el.get('tag', '')}"]
        if el.get("role"):
            parts.append(el["role"])
        if el.get("text"):
            parts.append(f'"{el["text"]}"')
        if el.get("aria"):
            parts.append(f'aria="{el["aria"]}"')
        if el.get("testid"):
            parts.append(f'testid={el["testid"]}')
        if el.get("card"):
            parts.append(f'({el["card"]})')
        el_strs.append(" ".join(parts))
    lines.append("ÖĞELER:\n" + ("\n".join(el_strs) or "-"))
    return "\n".join(lines)


def _needs_open_url(start_url: str, tabs: list[dict[str, Any]]) -> bool:
    if not start_url.strip():
        return False
    low = start_url.lower()
    if "x.com" in low or "twitter.com" in low:
        return not any("x.com" in str(t.get("url", "")).lower() or "twitter.com" in str(t.get("url", "")).lower() for t in tabs)
    host = low.replace("https://", "").replace("http://", "").split("/")[0].replace("www.", "")
    return not any(host in str(t.get("url", "")).lower() for t in tabs)


async def run_web_dom_agent(
    goal: str, start_url: str, tab_query: str, cfg: PcConfig, gemini: GeminiService, max_steps: int = 6,
) -> tuple[bool, str]:
    if not browser_bridge.is_connected():
        return False, (
            "Tarayıcı DOM köprüsü henüz aktif değil. Brave'de 'brave://extensions' sayfasından "
            "Geliştirici Modu'nu açıp 'pc-core/browser-bridge' klasörünü tek seferlik yüklediğinde "
            "Twitter, YouTube ve tüm sitelerde API anahtarsız çalışır."
        )

    tabs = browser_bridge.get_tabs()
    effective_tab = tab_query
    if start_url.strip():
        if _needs_open_url(start_url, tabs):
            await browser_bridge.call_rpc_raw({"action": "open_url", "url": start_url.strip()})
            await asyncio.sleep(0.5)
        else:
            effective_tab = effective_tab or ("x.com" if ("x.com" in start_url or "twitter.com" in start_url) else start_url.split("//")[-1].split("/")[0])
            await browser_bridge.call_rpc_raw({"action": "switch_tab", "tab_query": effective_tab})
            await asyncio.sleep(0.25)

    brain = LocalFirstBrain(gemini)
    history: list[str] = []
    last_reply = ""
    for step_idx in range(max_steps):
        snap = await browser_bridge.call_rpc_raw({"action": "inspect_dom", "tab_query": effective_tab}, timeout=6.0)
        if not snap.get("ok"):
            return False, str(snap.get("message") or "Tarayıcı DOM snapshot alınamadı.")

        dom_text = _format_dom_snapshot(snap)
        hist_text = "\n".join(history) if history else "-"
        user_msg = f"Hedef: {goal}\nAdım: {step_idx + 1}/{max_steps}\nGeçmiş:\n{hist_text}\n\n{dom_text}"
        ok, raw = await brain.ask_fast_text_json(cfg, _DOM_SYS_PROMPT, user_msg)
        if not ok:
            return False, raw
        try:
            obj = json.loads(raw)
        except ValueError:
            return False, raw

        act = str(obj.get("action") or "").strip().lower()
        last_reply = str(obj.get("reply") or "").strip() or last_reply
        if act == "done":
            return True, last_reply or "Web görevi tamamlandı."

        rpc_payload: dict[str, Any] = {"action": act, "tab_query": effective_tab}
        if act in ("dom_click", "dom_type"):
            rpc_payload["target_id"] = int(obj.get("target_id") or 0)
        if act == "dom_type":
            rpc_payload["text"] = str(obj.get("text") or "")
            rpc_payload["press_enter"] = bool(obj.get("press_enter", False))
        if act == "dom_scroll":
            rpc_payload["direction"] = str(obj.get("direction") or "down")
        if act == "seek_video":
            rpc_payload["seconds"] = float(obj.get("seconds") or 0.0)
        if act == "set_rate":
            rpc_payload["rate"] = float(obj.get("rate") or 1.0)

        res = await browser_bridge.call_rpc_raw(rpc_payload, timeout=6.0)
        history.append(f"- {act}({rpc_payload.get('target_id', '')}) -> {res.get('message', '')}")
        if not res.get("ok"):
            logger.debug("Web DOM step retry note: %s", res.get("message"))
        await asyncio.sleep(0.55)

    return True, last_reply or (history[-1] if history else "Web işlemi adımları tamamlandı.")
