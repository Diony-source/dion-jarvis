"""Tests for MemoryDb and TurkishRouter."""

import asyncio
from pathlib import Path

from jarvis_core.bridge_hub import BridgeHub
from jarvis_core.config_store import ConfigStore
from jarvis_core.gemini_service import GeminiService
from jarvis_core.memory_db import MemoryDb
from jarvis_core.pc_executor import PcExecutor
from jarvis_core.turkish_router import TurkishRouter


def test_notes_tasks_and_guard_in_router(tmp_path: Path) -> None:
    cfg = ConfigStore(tmp_path / "cfg")
    db = MemoryDb(tmp_path / "mem.db")
    exe = PcExecutor()
    gem = GeminiService(db)
    hub = BridgeHub(db)
    router = TurkishRouter(cfg, db, exe, gem, hub)

    res1 = asyncio.run(router.handle("Not al yarın Eren abiyle görüş", source="phone"))
    assert "kaydettim" in res1["reply"]

    res2 = asyncio.run(router.handle("Görev ekle Fatura yatır", source="pc"))
    assert "ekledim" in res2["reply"]

    res3 = asyncio.run(router.handle("notlarımı oku", source="pc"))
    assert "Eren abiyle" in res3["reply"]

    res_block = asyncio.run(router.handle(r"komut çalıştır del C:\Windows\System32\cmd.exe", source="pc"))
    assert "Engeli" in res_block["reply"]
    assert res_block["pending"] is None

    res_confirm = asyncio.run(router.handle("bilgisayarı 30 dakika sonra kapat", source="pc"))
    assert res_confirm["pending"] is not None
    res_cancel = asyncio.run(router.handle("iptal", source="pc"))
    assert res_cancel["pending"] is None
    assert "İptal" in res_cancel["reply"]
    db.close()
