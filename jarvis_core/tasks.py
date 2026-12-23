"""Local task and reminder persistence for JARVIS."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


def _default_db_path() -> Path:
    return Path(os.getenv("LOCALAPPDATA") or Path.home()) / "JARVIS" / "memory.sqlite3"


class TaskStore:
    """Tasks/reminders stored locally in the same private JARVIS database."""

    def __init__(self, db_path: str | Path | None = None):
        self.path = Path(db_path) if db_path else _default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    completed_at TEXT,
                    notified_at TEXT
                )
            """)
            columns = {row["name"] for row in self._db.execute("PRAGMA table_info(reminders)")}
            if "notified_at" not in columns:
                self._db.execute("ALTER TABLE reminders ADD COLUMN notified_at TEXT")
            self._db.execute("CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status, due_at)")
            self._db.commit()

    def create_reminder(self, title: str, due_at: str) -> dict:
        title = " ".join(str(title).split()).strip()
        if not title or len(title) > 300:
            raise ValueError("Reminder title must contain 1 to 300 characters.")
        try:
            due = datetime.fromisoformat(str(due_at).replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("due_at must be an ISO-8601 date/time.") from exc
        if due.tzinfo is None:
            raise ValueError("Reminder time must include a timezone offset.")
        due = due.astimezone(timezone.utc)
        if due <= datetime.now(timezone.utc):
            raise ValueError("Reminder time must be in the future.")
        created = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO reminders(title,due_at,created_at) VALUES(?,?,?)",
                (title, due.isoformat(timespec="seconds"), created),
            )
            self._db.commit()
            row = self._db.execute("SELECT * FROM reminders WHERE id=?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def list_reminders(self, include_completed: bool = False, limit: int = 20) -> list[dict]:
        limit = max(1, min(int(limit), 50))
        sql = "SELECT * FROM reminders"
        params: list[object] = []
        if not include_completed:
            sql += " WHERE status='pending'"
        sql += " ORDER BY due_at ASC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._db.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def due_reminders(self, limit: int = 10) -> list[dict]:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM reminders WHERE status='pending' AND due_at<=? ORDER BY due_at LIMIT ?",
                (now, max(1, min(int(limit), 20))),
            ).fetchall()
        return [dict(row) for row in rows]


    def claim_due_reminders(self, limit: int = 10) -> list[dict]:
        """Atomically return due reminders once so the proactive loop won't repeat them."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM reminders WHERE status='pending' AND due_at<=? AND notified_at IS NULL ORDER BY due_at LIMIT ?",
                (now, max(1, min(int(limit), 20))),
            ).fetchall()
            items = [dict(row) for row in rows]
            if items:
                ids = [item["id"] for item in items]
                placeholders = ",".join("?" for _ in ids)
                self._db.execute(
                    f"UPDATE reminders SET notified_at=? WHERE id IN ({placeholders})",
                    (now, *ids),
                )
                self._db.commit()
            return items

    def release_due_reminders(self, reminder_ids: list[int]) -> None:
        """Make claimed reminders eligible again if delivery to Gemini failed."""
        ids = [int(item) for item in reminder_ids[:20]]
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        with self._lock:
            self._db.execute(
                f"UPDATE reminders SET notified_at=NULL WHERE status='pending' AND id IN ({placeholders})",
                ids,
            )
            self._db.commit()

    def complete_reminder(self, reminder_id: int) -> bool:
        completed = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            cur = self._db.execute(
                "UPDATE reminders SET status='completed', completed_at=? WHERE id=? AND status='pending'",
                (completed, int(reminder_id)),
            )
            self._db.commit()
            return cur.rowcount == 1

    def close(self) -> None:
        with self._lock:
            self._db.close()
