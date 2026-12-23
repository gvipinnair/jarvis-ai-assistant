"""Basic fail-closed tests for JARVIS safety modules."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from screen_control import ScreenController
from self_improvement import SelfRepair


class SafetyModuleTests(unittest.TestCase):
    def test_screen_control_fails_closed_without_approval_handler(self):
        with self.assertRaises(PermissionError):
            ScreenController().capture_screen()

    def test_screen_control_fails_closed_when_user_denies(self):
        controller = ScreenController(lambda action, details: False)
        with self.assertRaises(PermissionError):
            controller.capture_screen()

    def test_self_repair_rejects_environment_files(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".git").mkdir()
            repair = SelfRepair(folder, lambda action, details: True)
            for protected in (".env", ".env.local", ".env.production", "config/.env.secret"):
                with self.subTest(path=protected):
                    with self.assertRaises(PermissionError):
                        repair._safe_path(protected)

    def test_self_repair_file_read_requires_explicit_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".git").mkdir()
            source = root / "sample.py"
            source.write_text("print('safe')", encoding="utf-8")
            import subprocess
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "sample.py"], cwd=root, check=True)
            subprocess.run(
                ["git", "-c", "user.name=JARVIS Test", "-c", "user.email=jarvis@example.invalid",
                 "commit", "-q", "-m", "test fixture"],
                cwd=root, check=True,
            )
            denied = SelfRepair(root, lambda action, details: False)
            with self.assertRaises(PermissionError):
                denied.read_file("sample.py")
            approved_details = {}
            def approve(action, details):
                approved_details.update(details)
                return True
            allowed = SelfRepair(root, approve)
            self.assertEqual(allowed.read_file("sample.py"), "print('safe')")
            self.assertEqual(approved_details["content"], "print('safe')")

    def test_self_repair_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".git").mkdir()
            repair = SelfRepair(folder, lambda action, details: True)
            with self.assertRaises(PermissionError):
                repair._safe_path("../outside.py")


if __name__ == "__main__":
    unittest.main()
