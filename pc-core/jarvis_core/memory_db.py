"""Persistent SQLite shared memory for PC and Android Jarvis."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class MemoryDb:
    """Thread-safe SQLite store for notes, tasks, facts, and cross-device logs."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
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
            return int(cur.lastrowid or 0)

    def list_notes(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, content, source, created_at FROM notes ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_task(self, title: str, source: str = "pc", created_at: int | None = None) -> int:
        ts = created_at or int(time.time())
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO tasks(title, done, source, created_at) VALUES (?, 0, ?, ?)",
                (title.strip(), source, ts),
            )
            return int(cur.lastrowid or 0)

    def complete_task(self, task_id: int) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
            return cur.rowcount > 0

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

    def build_context_summary(self) -> str:
        notes = self.list_notes(limit=6)
        tasks = self.list_tasks(include_done=False, limit=6)
        logs = self.recent_conversations(limit=4)
        parts: list[str] = []
        if notes:
            parts.append("Son Notlar: " + " | ".join(n["content"] for n in notes))
        if tasks:
            parts.append("Açık Görevler: " + " | ".join(t["title"] for t in tasks))
        if logs:
            parts.append(
                "Son Konuşmalar: "
                + " | ".join(f"[{l['source']}] {l['user_text']} -> {l['jarvis_reply']}" for l in logs)
            )
        return "\n".join(parts)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
