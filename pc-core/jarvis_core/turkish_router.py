"""Turkish NLU router unifying instant zero-token fast paths, skills, and multi-step desktop agent."""

from __future__ import annotations

import re
from typing import Any

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.desktop_agent import run_agent_turn
from jarvis_core.gemini_service import GeminiService
from jarvis_core.location_service import get_weather_report
from jarvis_core.media_controller import build_hardware_briefing, play_youtube_video, send_media_key
from jarvis_core.memory_db import MemoryDb
from jarvis_core.memory_extractor import schedule_memory_extraction
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.spotify_skill import execute_spotify_command
from jarvis_core.truth_guard import verify_text_truth
from jarvis_core.win_automation import control_browser_tab


def _fold_tr(text: str) -> str:
    tr_map = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
    return re.sub(r"\s+", " ", text.strip().translate(tr_map).lower())


class TurkishRouter:
    """Routes commands from PC Voice/HUD or Android Phone into zero-token fast paths or multi-step agent."""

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

        if verify_text_truth(text).is_false_claim:
            return await run_agent_turn(None, text, source, self.config_store, self.memory_db, self.executor, self.gemini, self.bridge)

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

        if any(k in folded for k in ("notlarimi temizle", "notlari temizle", "notlari sil")):
            cnt = self.memory_db.clear_notes()
            return self._finish(source, text, f"Kayıtlı {cnt} not temizlendi." if cnt else "Temizlenecek not bulunmuyor.")

        if "gorevlerimi oku" in folded or "yapilacaklar" in folded:
            tasks = self.memory_db.list_tasks(include_done=False, limit=6)
            return self._finish(source, text, "Açık görevin görünmüyor." if not tasks else "Açık görevlerin: " + " | ".join(t["title"] for t in tasks))

        if any(k in folded for k in ("benim hakkimda ne biliyorsun", "hafizanda ne var", "ne hatirliyorsun")):
            return self._finish(source, text, self._read_second_brain())

        if any(k in folded for k in ("hava kac derece", "hava nasil", "hava durumu", "sicaklik kac")) and " ve " not in folded:
            return self._finish(source, text, get_weather_report(text))

        if folded.startswith("komut calistir ") or folded.startswith("powershell "):
            cmd = re.sub(r"^(komut çalıştır|komut calistir|powershell)\s*", "", text, flags=re.IGNORECASE).strip()
            _, msg, _ = self.executor.queue_shell_command(cmd)
            return self._finish(source, text, msg)

        if "bilgisayari" in folded and "kapat" in folded and "sekme" not in folded and "ve " not in folded:
            m = re.search(r"\b(\d{1,3})\b", folded)
            pending = self.executor.queue_shutdown(int(m.group(1)) if m else 1)
            return self._finish(source, text, f"Onay gerekiyor: {pending.summary}. Onaylıyor musun?")

        if ("dosya ara " in folded or "dosyayi bul " in folded) and " ve " not in folded:
            q = re.sub(r"^.*?(dosya ara|dosyayı bul|dosyayi bul)\s+", "", text, flags=re.IGNORECASE).strip()
            return self._finish(source, text, self.executor.search_user_files(q))

        is_compound = any(k in folded for k in (" ve ", " sonra ", "discord", "sekme", "tab", "ekran", "mesaj at", "mesaj yaz", "belgesel", "video"))
        if not is_compound:
            if any(k in folded for k in ("muzigi durdur", "sarkiyi durdur", "devam ettir")):
                return self._finish(source, text, send_media_key("play_pause"))
            if any(k in folded for k in ("siradaki sarki", "sonraki sarki", "sarkiyi gec")):
                return self._finish(source, text, send_media_key("next"))
            if "onceki sarki" in folded:
                return self._finish(source, text, send_media_key("prev"))
            if any(k in folded for k in ("spotify", "spotifi", "spotide", "listemden", "klasorumden", "sarkisini ac", "sarkisini cal", "muzigini ac", "muzigini cal")):
                ok, reply = execute_spotify_command(text, self.memory_db)
                if ok:
                    return self._finish(source, text, reply)
                return await run_agent_turn(None, text, source, self.config_store, self.memory_db, self.executor, self.gemini, self.bridge)
            if "youtube" in folded and any(k in folded for k in ("ac", "oynat", "cal", "izle")):
                return self._finish(source, text, play_youtube_video(text))
            if "brifing" in folded or "gunluk ozet" in folded or folded in {"sistem durumu", "saat kac", "durum ne"}:
                return self._finish(source, text, build_hardware_briefing(self.memory_db))
            if source == "pc" and (folded.endswith(" ara") or "whatsapp" in folded or "son mesaji oku" in folded):
                return self._finish(source, text, await self.bridge.send_phone_action("utterance", {"text": text}))
            if "sekme" in folded and "kapat" in folded:
                return self._finish(source, text, control_browser_tab("", "close_tab"))

        return await run_agent_turn(None, text, source, self.config_store, self.memory_db, self.executor, self.gemini, self.bridge)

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
        cfg = self.config_store.config
        schedule_memory_extraction(self.memory_db, self.gemini, cfg.gemini_api_key, cfg.user_name, user_text, reply, [])
        return {"reply": reply, "pending": self._pending_dict()}

    def _pending_dict(self) -> dict[str, str] | None:
        p = self.executor.pending_action
        return None if p is None else {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}
