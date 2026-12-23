"""Tests for the local JARVIS core services."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jarvis_core.memory import MemoryStore
from jarvis_core.tasks import TaskStore
from jarvis_core.policy import ActionLevel, AutonomyPolicy


class MemoryStoreTests(unittest.TestCase):
    def test_remember_recall_and_conversation_context(self):
        with tempfile.TemporaryDirectory() as folder:
            store = MemoryStore(Path(folder) / "memory.sqlite3")
            first_id = store.remember("Prefers concise voice answers", "preference", "voice")
            duplicate_id = store.remember("Prefers concise voice answers", "preference", "voice")
            self.assertEqual(first_id, duplicate_id)
            self.assertEqual(len(store.recall("voice answers")), 1)
            store.log_turn("user", "Please remember my preference.")
            store.log_turn("user", "My password is example-secret-123")
            recent = store.recent_conversation()
            self.assertNotIn("example-secret-123", str(recent))
            with self.assertRaises(ValueError):
                store.remember("My password is example-secret-123", "secret")
            self.assertIn("Please remember", store.prompt_context())
            store.close()


class TaskStoreTests(unittest.TestCase):
    def test_create_list_complete_reminder(self):
        with tempfile.TemporaryDirectory() as folder:
            store = TaskStore(Path(folder) / "memory.sqlite3")
            due = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            item = store.create_reminder("Check the deployment", due)
            self.assertEqual(len(store.list_reminders()), 1)
            self.assertTrue(store.complete_reminder(item["id"]))
            self.assertEqual(store.list_reminders(), [])
            store.close()


    def test_due_reminder_is_claimed_only_once(self):
        with tempfile.TemporaryDirectory() as folder:
            store = TaskStore(Path(folder) / "memory.sqlite3")
            now = datetime.now(timezone.utc).isoformat()
            past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
            with store._lock:
                store._db.execute(
                    "INSERT INTO reminders(title,due_at,created_at) VALUES(?,?,?)",
                    ("Check the server", past, now),
                )
                store._db.commit()
            claimed = store.claim_due_reminders()
            self.assertEqual(len(claimed), 1)
            store.release_due_reminders([claimed[0]["id"]])
            self.assertEqual(len(store.claim_due_reminders()), 1)
            self.assertEqual(store.claim_due_reminders(), [])
            store.close()

    def test_rejects_timezone_naive_reminder(self):
        with tempfile.TemporaryDirectory() as folder:
            store = TaskStore(Path(folder) / "memory.sqlite3")
            due = (datetime.now() + timedelta(days=1)).replace(tzinfo=None).isoformat()
            with self.assertRaises(ValueError):
                store.create_reminder("Invalid reminder", due)
            store.close()


class AutonomyPolicyTests(unittest.TestCase):
    def test_unknown_actions_default_to_blocked(self):
        self.assertEqual(AutonomyPolicy.level_for("unknown_tool"), ActionLevel.BLOCKED)

    def test_read_only_and_sensitive_actions_have_distinct_levels(self):
        self.assertEqual(AutonomyPolicy.level_for("recall_memory"), ActionLevel.READ_ONLY)
        self.assertEqual(AutonomyPolicy.level_for("create_reminder"), ActionLevel.ROUTINE)
        self.assertEqual(AutonomyPolicy.level_for("type_text"), ActionLevel.ROUTINE)
        self.assertEqual(AutonomyPolicy.level_for("git_push"), ActionLevel.CONFIRM)
        self.assertEqual(AutonomyPolicy.level_for("send_email"), ActionLevel.BLOCKED)


if __name__ == "__main__":
    unittest.main()
