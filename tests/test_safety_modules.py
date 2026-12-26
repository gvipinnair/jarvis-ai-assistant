"""Basic fail-closed tests for JARVIS safety modules."""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from screen_control import ScreenController
from self_improvement import SelfRepair


class SafetyModuleTests(unittest.TestCase):
    def test_consequential_click_fails_closed_without_approval_handler(self):
        with self.assertRaises(PermissionError):
            ScreenController().click(10, 10, consequential=True)

    def test_enter_needs_approval_when_window_is_sensitive_or_unknown(self):
        controller = ScreenController(lambda action, details: False)
        for title in ("", "Inbox - Gmail - Google Chrome", "WhatsApp", "Windows PowerShell"):
            with self.subTest(title=title):
                controller.foreground_window_title = lambda title=title: title
                with self.assertRaises(PermissionError):
                    controller.press_key("enter", intent="search")

    def test_coordinates_are_normalized(self):
        controller = ScreenController()
        controller._has_capture = True
        controller._capture_at = time.monotonic()
        self.assertEqual(controller._map_coordinates(0, 0, 1920, 1080), (0, 0))
        self.assertEqual(controller._map_coordinates(1000, 1000, 1920, 1080), (1919, 1079))
        with self.assertRaises(ValueError):
            controller._map_coordinates(1001, 0, 1920, 1080)

    def test_stale_screenshot_is_rejected(self):
        controller = ScreenController()
        controller._has_capture = True
        controller._capture_at = time.monotonic() - 31
        with self.assertRaisesRegex(RuntimeError, "stale"):
            controller._map_coordinates(500, 500, 1920, 1080)
        self.assertFalse(controller._has_capture)

    def test_coordinate_click_consumes_its_screenshot(self):
        class Desktop:
            def size(self):
                return type("Size", (), {"width": 1920, "height": 1080})()
            def click(self, **kwargs):
                self.clicked = kwargs

        desktop = Desktop()
        controller = ScreenController()
        controller._desktop_modules = lambda: (desktop, None, None, None)
        controller._has_capture = True
        controller._capture_at = time.monotonic()
        controller.click(500, 500)
        self.assertFalse(controller._has_capture)
        with self.assertRaisesRegex(RuntimeError, "fresh screenshot"):
            controller.click(500, 500)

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
            self.assertEqual(allowed.read_file("sample.py"), "1: print('safe')")
            self.assertIn("scope", approved_details)

            with self.assertRaises(PermissionError):
                denied.edit_file("sample.py", "safe", "changed")
            self.assertEqual(source.read_text(encoding="utf-8"), "print('safe')")
            with self.assertRaises(SyntaxError):
                allowed.edit_file("sample.py", "print(", "print((")
            backup = allowed.edit_file("sample.py", "safe", "fixed")
            self.assertEqual(source.read_text(encoding="utf-8"), "print('fixed')")
            allowed.rollback(backup)
            self.assertEqual(source.read_text(encoding="utf-8"), "print('safe')")
            for locked in ("jarvis_core/policy.py", "./jarvis_core/approval.py", "tests/x.py"):
                with self.assertRaises(PermissionError):
                    allowed.edit_file(locked, "a", "b")

    def test_self_repair_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".git").mkdir()
            repair = SelfRepair(folder, lambda action, details: True)
            with self.assertRaises(PermissionError):
                repair._safe_path("../outside.py")


if __name__ == "__main__":
    unittest.main()
