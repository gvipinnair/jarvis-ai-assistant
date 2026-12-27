"""Opening installed applications and publishing JARVIS's own changes."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from app_launcher import find_app
from git_access import GitAccess, is_protected_path
from self_improvement import SelfRepair

APPS = [("Telegram Desktop", "t"), ("Uninstall Telegram", "u"), ("Microsoft Excel", "e"), ("Run", "r")]


class LauncherTests(unittest.TestCase):
    def test_finds_installed_apps_but_not_uninstallers_or_run(self):
        self.assertEqual(find_app("telegram", APPS)[1], "t")
        self.assertEqual(find_app("Excel", APPS)[1], "e")
        for name in ("run", "photoshop"):
            with self.assertRaises(ValueError):
                find_app(name, APPS)


class PublishTests(unittest.TestCase):
    def test_publish_needs_approval_passing_tests_and_skips_secrets(self):
        with tempfile.TemporaryDirectory() as folder:
            root, remote = Path(folder) / "work", Path(folder) / "remote.git"
            root.mkdir()
            def git(*args, cwd=root):
                return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout
            git("init", "--bare", str(remote), cwd=folder)
            git("init")
            git("config", "user.email", "t@example.com")
            git("config", "user.name", "t")
            git("remote", "add", "origin", str(remote))
            (root / "tests").mkdir()
            test = root / "tests" / "test_x.py"
            test.write_text("import unittest\nclass T(unittest.TestCase):\n    def test(self): pass\n")
            (root / ".gitignore").write_text("__pycache__/\n")
            git("add", ".")
            git("commit", "-m", "start")
            (root / ".env").write_text("KEY=secret")

            allow = lambda action, details: True
            SelfRepair(root, allow).create_file("feature.py", "VALUE = 1\n")
            with self.assertRaises(PermissionError):
                GitAccess(root, lambda a, d: False).publish("add feature")
            GitAccess(root, allow).publish("add feature")
            pushed = git("ls-tree", "-r", "--name-only", git("branch", "--show-current").strip(), cwd=remote)
            self.assertIn("feature.py", pushed)
            self.assertNotIn(".env", pushed)

            test.write_text("import unittest\nclass T(unittest.TestCase):\n    def test(self): self.fail()\n")
            with self.assertRaises(RuntimeError):
                GitAccess(root, allow).publish("broken")
            self.assertIn("add feature", git("log", "-1", "--format=%s"))


class ProtectedPathTests(unittest.TestCase):
    def test_helper_flags_secrets_and_keeps_normal_files(self):
        for bad in (".env", ".env.yml", "secrets/app.yml", "Credentials/x.md", "keys/a.py", "deploy.pem", "id_rsa"):
            self.assertTrue(is_protected_path(bad), bad)
        for good in ("main.py", "docs/CORE_ARCHITECTURE.md", "tests/test_core.py", ".github/workflows/core-tests.yml"):
            self.assertFalse(is_protected_path(good), good)

    def test_publish_never_includes_files_in_secret_folders(self):
        with tempfile.TemporaryDirectory() as folder:
            root, remote = Path(folder) / "work", Path(folder) / "remote.git"
            root.mkdir()
            def git(*args, cwd=root):
                return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout
            git("init", "--bare", str(remote), cwd=folder)
            git("init")
            git("config", "user.email", "t@example.com")
            git("config", "user.name", "t")
            git("remote", "add", "origin", str(remote))
            (root / "tests").mkdir()
            (root / "tests" / "test_x.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test(self): pass\n")
            git("add", ".")
            git("commit", "-m", "start")
            (root / "secrets").mkdir()
            (root / "secrets" / "settings.yml").write_text("token: abc\n")
            (root / "feature.py").write_text("VALUE = 1\n")
            seen = {}
            def approve(action, details):
                seen.update(details)
                return True
            GitAccess(root, approve).publish("add feature")
            self.assertEqual(seen["files"], ["feature.py"])
            pushed = git("ls-tree", "-r", "--name-only", git("branch", "--show-current").strip(), cwd=remote)
            self.assertNotIn("secrets", pushed)


if __name__ == "__main__":
    unittest.main()
