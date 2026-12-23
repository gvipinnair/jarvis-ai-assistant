"""Private, local-first memory and conversation history for JARVIS."""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


def _default_db_path() -> Path:
    root = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "JARVIS"
    return root / "memory.sqlite3"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MemoryStore:
    """SQLite-backed local memory. Nothing is uploaded by this class."""

    def __init__(self, db_path: str | Path | None = None):
        self.path = Path(db_path) if db_path else _default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    content TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '',
                    UNIQUE(category, content)
                )
            """)
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS conversation (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL
                )
            """)
            self._db.execute("CREATE INDEX IF NOT EXISTS idx_memory_created ON memories(created_at DESC)")
            self._db.execute("CREATE INDEX IF NOT EXISTS idx_conversation_created ON conversation(created_at DESC)")
            self._db.commit()

    def remember(self, content: str, category: str = "general", tags: str = "") -> int:
        content = " ".join(str(content).split()).strip()
        category = " ".join(str(category).split()).strip().lower()[:40] or "general"
        tags = " ".join(str(tags).split()).strip()[:300]
        if not content or len(content) > 2000:
            raise ValueError("Memory must contain between 1 and 2,000 characters.")
        with self._lock:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO memories(created_at, category, content, tags) VALUES(?,?,?,?)",
                (_utc_now(), category, content, tags),
            )
            self._db.commit()
            if cur.rowcount == 1:
                return int(cur.lastrowid)
            row = self._db.execute(
                "SELECT id FROM memories WHERE category=? AND content=?", (category, content)
            ).fetchone()
            return int(row["id"])

    def recall(self, query: str = "", limit: int = 8) -> list[dict]:
        limit = max(1, min(int(limit), 20))
        terms = [t for t in re.findall(r"[\w'-]{2,}", str(query).lower())[:8]]
        sql = "SELECT id, created_at, category, content, tags FROM memories"
        params: list[object] = []
        if terms:
            clauses = []
            for term in terms:
                clauses.append("(lower(content) LIKE ? OR lower(tags) LIKE ? OR lower(category) LIKE ?)")
                pattern = f"%{term}%"
                params.extend((pattern, pattern, pattern))
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._db.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def log_turn(self, role: str, content: str) -> None:
        role = str(role).lower().strip()
        content = str(content).strip()
        if role not in {"user", "assistant"} or not content:
            return
        if len(content) > 12000:
            content = content[:12000]
        with self._lock:
            self._db.execute(
                "INSERT INTO conversation(created_at, role, content) VALUES(?,?,?)",
                (_utc_now(), role, content),
            )
            self._db.execute("DELETE FROM conversation WHERE id NOT IN (SELECT id FROM conversation ORDER BY id DESC LIMIT 3000)")
            self._db.commit()

    def recent_conversation(self, limit: int = 8) -> list[dict]:
        limit = max(1, min(int(limit), 20))
        with self._lock:
            rows = self._db.execute(
                "SELECT role, content, created_at FROM conversation ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def prompt_context(self, max_chars: int = 3500) -> str:
        memories = self.recall(limit=15)
        recent = self.recent_conversation(limit=6)
        sections = []
        if memories:
            sections.append("USER-APPROVED LONG-TERM MEMORY (local):\n" + "\n".join(
                f"- [{m['category']}] {m['content']}" for m in memories
            ))
        if recent:
            sections.append("RECENT CONVERSATION CONTEXT (local):\n" + "\n".join(
                f"{item['role']}: {item['content']}" for item in recent
            ))
        return "\n\n".join(sections)[-max_chars:]

    def close(self) -> None:
        with self._lock:
            self._db.close()
