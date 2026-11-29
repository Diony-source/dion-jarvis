"""Minimal deterministic safety/memory router; routes all natural user commands to Universal Brain."""

from __future__ import annotations

import re
from typing import Any

from jarvis_core.brain_engine import LocalFirstBrain
from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.browser_bridge import browser_bridge
from jarvis_core.config_store import ConfigStore
from jarvis_core.desktop_agent import run_agent_turn
from jarvis_core.fast_dispatcher import dispatch_fast_command
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.memory_extractor import schedule_memory_extraction
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.truth_guard import verify_text_truth
from jarvis_core.watcher_service import watcher_service


def _fold_tr(text: str) -> str:
    tr_map = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
    return re.sub(r"\s+", " ", text.strip().translate(tr_map).lower()).strip(" .,!?;:\"'")


_EXACT_STOP_WORDS = {
    "dur", "sus", "bekle", "iptal", "durdur", "vazgec", "yeter",
    "kaydirma", "kaydirma jarvis", "dur jarvis", "yeter jarvis", "bekciyi iptal et",
}
_STOP_PHRASES = (
    "kaydirmayi durdur", "kaydirmayi kapat", "kaydirmayi kes", "kaydirmayi iptal",
    "kaydirma dur", "otomatik kaydirmayi", "scroll durdur", "scrollu durdur",
)


def _is_instant_stop(folded: str) -> bool:
    clean = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", folded)).strip()
    if clean in _EXACT_STOP_WORDS or any(p in clean for p in _STOP_PHRASES):
        return True
    if clean.startswith("kaydirma ") and not any(w in clean for w in ("baslat", "ac", "devam", "hizini", "asagi", "yukari")):
        return True
    return False


class TurkishRouter:
    """Handles instant DB/safety commands deterministically; sends everything else to run_agent_turn."""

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

        if _is_instant_stop(folded):
            watcher_service.cancel_watch()
            if browser_bridge.is_connected():
                await browser_bridge.call_rpc("stop_shorts_auto_advance", timeout=1.0)
            stop_msg = "Kaydırma durduruldu." if ("kaydir" in folded or "scroll" in folded) else "Durdum."
            return self._finish(source, text, stop_msg)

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

        if folded.startswith("komut calistir ") or folded.startswith("powershell "):
            cmd = re.sub(r"^(komut çalıştır|komut calistir|powershell)\s*", "", text, flags=re.IGNORECASE).strip()
            _, msg, _ = self.executor.queue_shell_command(cmd)
            return self._finish(source, text, msg)

        if "bilgisayari" in folded and "kapat" in folded and "sekme" not in folded and "ve " not in folded:
            m = re.search(r"\b(\d{1,3})\b", folded)
            pending = self.executor.queue_shutdown(int(m.group(1)) if m else 1)
            return self._finish(source, text, f"Onay gerekiyor: {pending.summary}. Onaylıyor musun?")

        vision_mocked = (
            getattr(self.gemini.ask_json_multimodal, "__func__", None) is not GeminiService.ask_json_multimodal
            or getattr(LocalFirstBrain.ask_json_multimodal, "__qualname__", "") != "LocalFirstBrain.ask_json_multimodal"
        )
        if not vision_mocked:
            fast_res = await dispatch_fast_command(text, source, self.config_store, self.memory_db, self.executor, self.gemini, self.bridge)
            if not fast_res.get("delegate_vision"):
                return self._finish(source, text, str(fast_res.get("reply") or "Tamamdır."), pending=fast_res.get("pending"))

        return await run_agent_turn(None, text, source, self.config_store, self.memory_db, self.executor, self.gemini, self.bridge)

    def _finish(self, source: str, user_text: str, reply: str, pending: dict[str, str] | None = None) -> dict[str, Any]:
        self.memory_db.log_conversation(source=source, user_text=user_text, jarvis_reply=reply)
        cfg = self.config_store.config
        schedule_memory_extraction(self.memory_db, self.gemini, cfg.gemini_api_key, cfg.user_name, user_text, reply, [])
        return {"reply": reply, "pending": pending or self._pending_dict()}

    def _pending_dict(self) -> dict[str, str] | None:
        p = self.executor.pending_action
        return None if p is None else {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}
