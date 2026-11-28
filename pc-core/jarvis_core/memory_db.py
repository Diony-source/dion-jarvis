"""Persistent SQLite shared memory for PC and Android Jarvis."""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("jarvis.memory")


class MemoryDb:
    """Thread-safe SQLite store for notes, tasks, facts, and cross-device logs."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._md_path = db_path.parent / "ikinci_beyin.md"
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    source TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS conversation_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    user_text TEXT NOT NULL,
                    jarvis_reply TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS facts (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                """
            )

    def add_note(self, content: str, source: str = "pc", created_at: int | None = None) -> int:
        ts = created_at or int(time.time())
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO notes(content, source, created_at) VALUES (?, ?, ?)",
                (content.strip(), source, ts),
            )
            row_id = int(cur.lastrowid or 0)
        self._export_second_brain_md()
        return row_id

    def list_notes(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, content, source, created_at FROM notes ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_notes(self) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM notes")
            removed = int(cur.rowcount or 0)
        self._export_second_brain_md()
        return removed

    def add_task(self, title: str, source: str = "pc", created_at: int | None = None) -> int:
        ts = created_at or int(time.time())
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO tasks(title, done, source, created_at) VALUES (?, 0, ?, ?)",
                (title.strip(), source, ts),
            )
            row_id = int(cur.lastrowid or 0)
        self._export_second_brain_md()
        return row_id

    def complete_task(self, task_id: int) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
            ok = cur.rowcount > 0
        if ok:
            self._export_second_brain_md()
        return ok

    def list_tasks(self, include_done: bool = True, limit: int = 25) -> list[dict[str, Any]]:
        query = "SELECT id, title, done, source, created_at FROM tasks"
        if not include_done:
            query += " WHERE done = 0"
        query += " ORDER BY done ASC, id DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(query, (limit,)).fetchall()
            return [dict(r) for r in rows]

    def log_conversation(
        self,
        source: str,
        user_text: str,
        jarvis_reply: str,
        created_at: int | None = None,
    ) -> int:
        ts = created_at or int(time.time())
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO conversation_log(source, user_text, jarvis_reply, created_at) VALUES (?, ?, ?, ?)",
                (source, user_text.strip(), jarvis_reply.strip(), ts),
            )
            return int(cur.lastrowid or 0)

    def recent_conversations(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, source, user_text, jarvis_reply, created_at FROM conversation_log ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def set_fact(self, key: str, value: str) -> None:
        ts = int(time.time())
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO facts(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key.strip(), value.strip(), ts),
            )

    def upsert_facts(self, items: list[dict[str, Any]]) -> int:
        saved = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            k = str(item.get("key", "")).strip()
            v = str(item.get("value", "")).strip()
            if k and v:
                self.set_fact(k[:64], v[:240])
                saved += 1
        if saved:
            self._export_second_brain_md()
        return saved

    def list_facts(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value, updated_at FROM facts ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def search_memory(self, query: str, limit: int = 10) -> dict[str, list[dict[str, Any]]]:
        pattern = f"%{query.strip()}%"
        with self._lock:
            notes = self._conn.execute(
                "SELECT id, content, source, created_at FROM notes WHERE content LIKE ? ORDER BY id DESC LIMIT ?",
                (pattern, limit),
            ).fetchall()
            tasks = self._conn.execute(
                "SELECT id, title, done, source, created_at FROM tasks WHERE title LIKE ? ORDER BY id DESC LIMIT ?",
                (pattern, limit),
            ).fetchall()
            return {"notes": [dict(r) for r in notes], "tasks": [dict(r) for r in tasks]}

    def build_context_summary(self, query: str = "") -> str:
        facts = self.list_facts(limit=20)
        notes = self.list_notes(limit=6)
        tasks = self.list_tasks(include_done=False, limit=6)
        logs = list(reversed(self.recent_conversations(limit=8)))
        parts: list[str] = []
        if facts:
            parts.append("Hatırlanan Kullanıcı Bilgileri & Tercihleri: " + " | ".join(f"{f['key']}={f['value']}" for f in facts))
        if notes:
            parts.append("Son Notlar: " + " | ".join(n["content"] for n in notes))
        if tasks:
            parts.append("Açık Görevler: " + " | ".join(t["title"] for t in tasks))
        words = [w for w in re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ0-9]{3,}", query)][:4]
        if words:
            with self._lock:
                matched: list[str] = []
                for w in words:
                    pat = f"%{w}%"
                    rows = self._conn.execute(
                        "SELECT user_text, jarvis_reply FROM conversation_log WHERE user_text LIKE ? OR jarvis_reply LIKE ? ORDER BY id DESC LIMIT 2",
                        (pat, pat),
                    ).fetchall()
                    for r in rows:
                        matched.append(f"{r['user_text']} -> {r['jarvis_reply']}")
                if matched:
                    parts.append("İlgili Geçmiş Anılar: " + " | ".join(dict.fromkeys(matched))[:4])
        if logs:
            parts.append(
                "Son Konuşmalar & Hamleler: "
                + " | ".join(f"[{l['source']}] {l['user_text']} -> {l['jarvis_reply']}" for l in logs)
            )
        return "\n".join(parts)

    def _export_second_brain_md(self) -> None:
        try:
            facts = self.list_facts(limit=50)
            notes = self.list_notes(limit=30)
            tasks = self.list_tasks(include_done=False, limit=30)
            lines = ["# Dion Jarvis — İkinci Beyin Hafızası", "", "## Bilgiler ve Tercihler"]
            lines.extend(f"- **{f['key']}:** {f['value']}" for f in facts)
            lines.extend(["", "## Notlar"])
            lines.extend(f"- [{n['source']}] {n['content']}" for n in notes)
            lines.extend(["", "## Açık Görevler"])
            lines.extend(f"- [ ] {t['title']}" for t in tasks)
            self._md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError as exc:
            logger.debug("Second brain markdown export skipped: %s", exc)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
