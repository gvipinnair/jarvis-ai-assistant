"""Basic fail-closed tests for JARVIS safety modules."""
from __future__ import annotations

import tempfile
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
        self.assertEqual(controller._map_coordinates(0, 0, 1920, 1080), (0, 0))
        self.assertEqual(controller._map_coordinates(1000, 1000, 1920, 1080), (1919, 1079))
        with self.assertRaises(ValueError):
            controller._map_coordinates(1001, 0, 1920, 1080)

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

    def test_locked_files_include_accessibility_adapter_and_ci(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".git").mkdir()
            repair = SelfRepair(folder, lambda action, details: True)
            for locked in ("desktop_accessibility.py", ".github/workflows/core-tests.yml", "./.GitHub/x.yml"):
                with self.assertRaises(PermissionError):
                    repair.create_file(locked, "x = 1\n") if locked.endswith(".yml") else repair.edit_file(locked, "a", "b")

    def test_patches_in_the_same_second_roll_back_with_the_reported_id(self):
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout
            git("init")
            git("config", "user.email", "t@example.com")
            git("config", "user.name", "t")
            source = root / "sample.py"
            source.write_text("VALUE = 1\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-m", "start")
            patches = []
            for old, new in ((1, 2), (2, 3)):
                source.write_text(f"VALUE = {new}\n", encoding="utf-8")
                patches.append(git("diff"))
                source.write_text(f"VALUE = {old}\n", encoding="utf-8")
                git("checkout", "--", "sample.py")
                source.write_text("VALUE = 1\n", encoding="utf-8")
            # The second diff was made against VALUE = 1, so rebuild it against VALUE = 2.
            patches[1] = patches[0].replace("-VALUE = 1", "-VALUE = 2").replace("+VALUE = 2", "+VALUE = 3")
            repair = SelfRepair(root, lambda action, details: True)
            first = repair.apply_patch(patches[0])
            second = repair.apply_patch(patches[1])
            self.assertNotEqual(first, second)
            self.assertEqual(source.read_text(encoding="utf-8"), "VALUE = 3\n")
            repair.rollback(second)  # the exact value apply_patch returned
            self.assertEqual(source.read_text(encoding="utf-8"), "VALUE = 2\n")
            repair.rollback(first)
            self.assertEqual(source.read_text(encoding="utf-8"), "VALUE = 1\n")

    def test_self_repair_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".git").mkdir()
            repair = SelfRepair(folder, lambda action, details: True)
            with self.assertRaises(PermissionError):
                repair._safe_path("../outside.py")


if __name__ == "__main__":
    unittest.main()
