"""Turkish NLU router unifying PC control, media, screen clicks, Second Brain, and Phone."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.media_controller import (
    build_hardware_briefing,
    clean_media_query,
    play_spotify_track,
    play_youtube_video,
    send_media_key,
)
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.screen_actor import get_active_window_title, perform_screen_action
from jarvis_core.screen_vision import capture_cursor_monitor


def _fold_tr(text: str) -> str:
    tr_map = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
    return re.sub(r"\s+", " ", text.strip().translate(tr_map).lower())


class TurkishRouter:
    """Routes commands from PC Voice/HUD or Android Phone into unified actions."""

    def __init__(self, config_store: ConfigStore, memory_db: MemoryDb, executor: PcExecutor, gemini: GeminiService, bridge: BridgeHub) -> None:
        self.config_store = config_store
        self.memory_db = memory_db
        self.executor = executor
        self.gemini = gemini
        self.bridge = bridge

    async def handle(self, raw_text: str, source: str = "pc") -> dict[str, Any]:
        text = raw_text.strip()
        if not text:
            return {"reply": "Komut boş.", "pending": self._pending_dict()}

        folded = _fold_tr(text)

        if self.executor.pending_action is not None:
            if folded in {"onayla", "evet", "tamam", "calistir", "onayliyorum"}:
                return self._finish(source, text, self.executor.confirm_pending())
            if folded in {"iptal", "hayir", "vazgec", "iptal et"}:
                return self._finish(source, text, self.executor.cancel_pending())

        if folded.startswith("not al ") or folded.startswith("not ekle "):
            body = re.sub(r"^(not al|not ekle)\s*[:,-]?\s*", "", text, flags=re.IGNORECASE).strip()
            if body:
                self.memory_db.add_note(body, source=source)
                return self._finish(source, text, f"Notunu ortak hafızaya kaydettim: {body}")

        if folded.startswith("gorev ekle ") or folded.startswith("yapilacak ekle "):
            title = re.sub(r"^(görev ekle|gorev ekle|yapılacak ekle|yapilacak ekle)\s*[:,-]?\s*", "", text, flags=re.IGNORECASE).strip()
            if title:
                self.memory_db.add_task(title, source=source)
                return self._finish(source, text, f"Görev listene ekledim: {title}")

        if "notlarimi oku" in folded or "son notlar" in folded or "ne not almistim" in folded:
            notes = self.memory_db.list_notes(limit=5)
            return self._finish(source, text, "Kayıtlı not bulunmuyor." if not notes else "Son notların: " + " | ".join(n["content"] for n in notes))

        if "gorevlerimi oku" in folded or "yapilacaklar" in folded:
            tasks = self.memory_db.list_tasks(include_done=False, limit=6)
            return self._finish(source, text, "Açık görevin görünmüyor." if not tasks else "Açık görevlerin: " + " | ".join(t["title"] for t in tasks))

        if any(k in folded for k in ("benim hakkimda ne biliyorsun", "hafizanda ne var", "ne hatirliyorsun")):
            return self._finish(source, text, self._read_second_brain())

        if folded.startswith("komut calistir ") or folded.startswith("powershell "):
            cmd = re.sub(r"^(komut çalıştır|komut calistir|powershell)\s*", "", text, flags=re.IGNORECASE).strip()
            _, msg, _ = self.executor.queue_shell_command(cmd)
            return self._finish(source, text, msg)

        if "bilgisayari" in folded and "kapat" in folded:
            m = re.search(r"\b(\d{1,3})\b", folded)
            pending = self.executor.queue_shutdown(int(m.group(1)) if m else 1)
            return self._finish(source, text, f"Onay gerekiyor: {pending.summary}. Onaylıyor musun?")

        if "dosya ara " in folded or "dosyayi bul " in folded:
            q = re.sub(r"^.*?(dosya ara|dosyayı bul|dosyayi bul)\s+", "", text, flags=re.IGNORECASE).strip()
            return self._finish(source, text, self.executor.search_user_files(q))

        if any(k in folded for k in ("muzigi durdur", "sarkiyi durdur", "devam ettir")):
            return self._finish(source, text, send_media_key("play_pause"))
        if any(k in folded for k in ("siradaki sarki", "sonraki sarki", "sarkiyi gec")):
            return self._finish(source, text, send_media_key("next"))
        if "onceki sarki" in folded:
            return self._finish(source, text, send_media_key("prev"))

        if "spotify" in folded or "spotifi" in folded or any(k in folded for k in ("sarkisini ac", "sarkisini cal", "muzigini ac", "muzigini cal", "parcasini ac", "parcasini cal")) or folded.endswith(" cal"):
            reply = play_spotify_track(text, auto_click_play=self._sync_click_spotify)
            self.memory_db.set_fact("son_acilan_muzik", clean_media_query(text) or "Spotify")
            return self._finish(source, text, reply)

        if any(k in folded for k in ("ekranimda", "ekrandaki", "suna tikla", "buraya tikla")):
            return await self._handle_screen_click(text, source)

        if "youtube" in folded and any(k in folded for k in ("ac", "oynat", "cal", "izle")):
            return self._finish(source, text, play_youtube_video(text))

        if folded.startswith("bilgisayarda ") or folded.endswith(" ac"):
            if not (source == "pc" and ("hoparlorde ara" in folded or "whatsapp" in folded or "mesaj" in folded)):
                target = re.sub(r"^(bilgisayarda|pc de|pc'de)\s+", "", text, flags=re.IGNORECASE)
                target = re.sub(r"\s+(aç|ac|başlat|baslat)$", "", target, flags=re.IGNORECASE).strip()
                if target and "ses" not in _fold_tr(target):
                    return self._finish(source, text, self.executor.open_app_or_url(target))

        if "sesi yukselt" in folded or "sesi ac" in folded:
            return self._finish(source, text, self.executor.adjust_volume("up"))
        if "sesi kis" in folded:
            return self._finish(source, text, self.executor.adjust_volume("down"))
        if "sesi kapat" in folded or "sustur" in folded:
            return self._finish(source, text, self.executor.adjust_volume("mute"))

        if any(k in folded for k in ("brifing", "gunluk ozet", "sistem durumu", "saat kac", "durum ne")):
            return self._finish(source, text, build_hardware_briefing(self.memory_db))

        if source == "pc" and (folded.endswith(" ara") or "whatsapp" in folded or "son mesaji oku" in folded or "cevap yaz" in folded):
            return self._finish(source, text, await self.bridge.send_phone_action("utterance", {"text": text}))

        cfg = self.config_store.config
        structured = await self.gemini.ask_structured(cfg.gemini_api_key, cfg.user_name, text, active_window=get_active_window_title())
        self.memory_db.upsert_facts(structured.get("remember_facts", []))
        cmds = structured.get("route_commands", [])
        if cmds:
            replies = [str((await self.handle(c, source=source)).get("reply", "")) for c in cmds[:3]]
            return self._finish(source, text, " ".join(r for r in replies if r))
        return self._finish(source, text, str(structured.get("reply", "")))

    async def _handle_screen_click(self, text: str, source: str) -> dict[str, Any]:
        shot, rect = capture_cursor_monitor()
        cfg = self.config_store.config
        res = await self.gemini.ask_structured(cfg.gemini_api_key, cfg.user_name, text, screenshot_jpeg=shot, active_window=get_active_window_title())
        self.memory_db.upsert_facts(res.get("remember_facts", []))
        pt = res.get("point_norm")
        if pt and rect and res.get("screen_action") in ("click", "double_click"):
            px, py = rect.map_normalized_point(pt[0], pt[1])
            perform_screen_action(res["screen_action"], px, py, context_text=text)
        return self._finish(source, text, str(res.get("reply", "")))

    def _sync_click_spotify(self, query: str) -> None:
        shot, rect = capture_cursor_monitor()
        if not shot or not rect:
            send_media_key("play_pause")
            return
        cfg = self.config_store.config
        res = asyncio.run(self.gemini.ask_structured(cfg.gemini_api_key, cfg.user_name, f"Spotify'da '{query}' şarkısının Play veya ilk şarkı satırı butonunun [x, y] koordinatını click olarak ver.", screenshot_jpeg=shot, active_window="Spotify"))
        pt = res.get("point_norm")
        if pt:
            px, py = rect.map_normalized_point(pt[0], pt[1])
            perform_screen_action("double_click", px, py, context_text=f"spotify {query}")
        else:
            send_media_key("play_pause")

    def _read_second_brain(self) -> str:
        facts = self.memory_db.list_facts(limit=8)
        notes = self.memory_db.list_notes(limit=3)
        parts: list[str] = []
        if facts:
            parts.append("Bilgilerin: " + ", ".join(f"{f['key']}: {f['value']}" for f in facts))
        if notes:
            parts.append("Son notların: " + ", ".join(n["content"] for n in notes))
        return " | ".join(parts) if parts else "Hafızada henüz kayıtlı kişisel not veya bilgi yok."

    def _finish(self, source: str, user_text: str, reply: str) -> dict[str, Any]:
        self.memory_db.log_conversation(source=source, user_text=user_text, jarvis_reply=reply)
        return {"reply": reply, "pending": self._pending_dict()}

    def _pending_dict(self) -> dict[str, str] | None:
        p = self.executor.pending_action
        return None if p is None else {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}
