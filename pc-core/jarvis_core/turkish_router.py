"""Turkish NLU router unifying PC control, shared SQLite memory, Gemini, and Phone bridge."""

from __future__ import annotations

import re
from typing import Any

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor


def _fold_tr(text: str) -> str:
    tr_map = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
    cleaned = text.strip().translate(tr_map).lower()
    return re.sub(r"\s+", " ", cleaned)


class TurkishRouter:
    """Routes commands from PC Voice/HUD or Android Phone into unified actions."""

    def __init__(
        self,
        config_store: ConfigStore,
        memory_db: MemoryDb,
        executor: PcExecutor,
        gemini: GeminiService,
        bridge: BridgeHub,
    ) -> None:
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
                reply = self.executor.confirm_pending()
                return self._finish(source, text, reply)
            if folded in {"iptal", "hayir", "vazgec", "iptal et"}:
                reply = self.executor.cancel_pending()
                return self._finish(source, text, reply)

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
            reply = (
                "Kayıtlı not bulunmuyor."
                if not notes
                else "Son notların: " + " | ".join(n["content"] for n in notes)
            )
            return self._finish(source, text, reply)

        if "gorevlerimi oku" in folded or "yapilacaklar" in folded:
            tasks = self.memory_db.list_tasks(include_done=False, limit=6)
            reply = (
                "Açık görevin görünmüyor."
                if not tasks
                else "Açık görevlerin: " + " | ".join(t["title"] for t in tasks)
            )
            return self._finish(source, text, reply)

        if folded.startswith("komut calistir ") or folded.startswith("powershell "):
            cmd = re.sub(r"^(komut çalıştır|komut calistir|powershell)\s*", "", text, flags=re.IGNORECASE).strip()
            _, msg, _ = self.executor.queue_shell_command(cmd)
            return self._finish(source, text, msg)

        if "bilgisayari" in folded and "kapat" in folded:
            match = re.search(r"\b(\d{1,3})\b", folded)
            mins = int(match.group(1)) if match else 1
            pending = self.executor.queue_shutdown(mins)
            return self._finish(source, text, f"Onay gerekiyor: {pending.summary}. Onaylıyor musun?")

        if "dosya ara " in folded or "dosyayi bul " in folded:
            q = re.sub(r"^.*?(dosya ara|dosyayı bul|dosyayi bul)\s+", "", text, flags=re.IGNORECASE).strip()
            return self._finish(source, text, self.executor.search_user_files(q))

        if folded.startswith("bilgisayarda ") or folded.endswith(" ac"):
            if source == "pc" and ("hoparlorde ara" in folded or "whatsapp" in folded or "mesaj" in folded):
                pass
            else:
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

        if "sistem durumu" in folded or folded in {"saat kac", "durum ne"}:
            return self._finish(source, text, self.executor.system_status())

        if source == "pc" and (
            folded.endswith(" ara") or "whatsapp" in folded or "son mesaji oku" in folded or "cevap yaz" in folded
        ):
            reply = await self.bridge.send_phone_action("utterance", {"text": text})
            return self._finish(source, text, reply)

        cfg = self.config_store.config
        reply = await self.gemini.ask(cfg.gemini_api_key, cfg.user_name, text)
        return self._finish(source, text, reply)

    def _finish(self, source: str, user_text: str, reply: str) -> dict[str, Any]:
        self.memory_db.log_conversation(source=source, user_text=user_text, jarvis_reply=reply)
        return {"reply": reply, "pending": self._pending_dict()}

    def _pending_dict(self) -> dict[str, str] | None:
        p = self.executor.pending_action
        if p is None:
            return None
        return {"action_id": p.action_id, "summary": p.summary, "kind": p.kind}
