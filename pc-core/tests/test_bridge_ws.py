"""Tests for authenticated WebSocket BridgeHub (Phone <-> PC)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jarvis_core import server
from jarvis_core.memory_db import MemoryDb


def test_websocket_rejects_bad_token_and_syncs_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    temp_db = MemoryDb(tmp_path / "ws_test.db")
    monkeypatch.setattr(server, "memory_db", temp_db)
    monkeypatch.setattr(server.bridge, "memory_db", temp_db)
    monkeypatch.setattr(server.router, "memory_db", temp_db)
    monkeypatch.setattr(server.gemini, "memory_db", temp_db)

    test_token = server.config_store.config.pair_token
    client = TestClient(server.app)

    with pytest.raises(Exception):
        with client.websocket_connect("/ws/device?token=wrong-token"):
            pass

    with client.websocket_connect(f"/ws/device?token={test_token}&device_id=test-note13") as ws:
        ws.send_json(
            {
                "type": "sync_memory",
                "items": [{"kind": "note", "text": "Arabadan test notu", "timestamp": 1700000000}],
            }
        )
        ack = ws.receive_json()
        assert ack["type"] == "sync_ack"
        assert ack["count"] == 1

        ws.send_json({"type": "pc_command", "request_id": "r1", "text": "notlarımı oku"})
        cmd_res = ws.receive_json()
        assert cmd_res["type"] == "pc_command_result"
        assert cmd_res["request_id"] == "r1"
        assert "Arabadan test notu" in cmd_res["reply"]
    temp_db.close()
