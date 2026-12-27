"""Approval-gated code repair primitives for JARVIS.

Only validated unified patches are accepted. Protected paths and symlinks are
rejected; existing files are backed up before changes; rollback is available.
No arbitrary shell commands or automatic Git pushes are supported.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
import os
from pathlib import Path, PurePosixPath
from typing import Callable

ApprovalCallback = Callable[[str, dict], bool]
PROTECTED_PARTS = {
    ".git", ".venv", ".venv312", "__pycache__", "secrets",
    "credentials", "credential", "keys", "certs", ".jarvis_backups",
}
BACKUP_DIR = ".jarvis_backups"
# JARVIS may read these but never rewrite its own safety controls.
LOCKED_FILES = {
    "jarvis_core/approval.py", "jarvis_core/guard.py", "jarvis_core/policy.py",
    "self_improvement.py", "git_access.py", "desktop_accessibility.py",
}
# Workflow files decide which checks guard every change, so they are locked too.
LOCKED_PREFIXES = ("tests/", ".github/")
READABLE_SUFFIXES = {".py", ".md", ".txt", ".toml", ".yaml", ".yml", ".ini", ".cfg"}
MAX_READ_CHARS = 30_000


class SelfRepair:
    def __init__(self, repository: str | Path | None = None, approval_callback: ApprovalCallback | None = None):
        configured = repository or os.getenv("JARVIS_REPO_PATH") or Path(__file__).resolve().parent
        self.repository = Path(configured).expanduser().resolve()
        self._approval_callback = approval_callback
        self._may_share_code = False  # asked once per session
        if not (self.repository / ".git").exists():
            raise ValueError(f"Not a Git working tree: {self.repository}")

    def _authorize(self, action: str, details: dict) -> None:
        if self._approval_callback is None:
            raise PermissionError("Self-repair is locked: no interactive approval handler.")
        if self._approval_callback(action, details) is not True:
            raise PermissionError(f"User did not approve self-repair action: {action}")

    def _safe_path(self, value: str) -> Path:
        normalized = value.replace("\\", "/")
        relative = PurePosixPath(normalized)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise PermissionError(f"Unsafe patch path: {value}")
        if any(part.lower() in PROTECTED_PARTS or part.lower().startswith(".env") for part in relative.parts):
            raise PermissionError(f"Patch touches a protected path: {value}")

        target = self.repository.joinpath(*relative.parts)
        current = self.repository
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise PermissionError(f"Patch path contains a symlink: {value}")
        resolved = target.resolve(strict=False)
        if self.repository not in resolved.parents:
            raise PermissionError(f"Patch path escapes the repository: {value}")
        return target

    def _git(self, args: list[str], patch: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args], cwd=self.repository, input=patch, text=True,
            capture_output=True, timeout=60, check=False, shell=False,
        )

    def _changed_paths(self, patch: str) -> list[str]:
        paths: list[str] = []
        old_paths: list[str] = []
        for line in patch.splitlines():
            if line.startswith("+++ "):
                value = line[4:].strip()
                if value == "/dev/null":
                    raise PermissionError("File deletion patches are not supported.")
                if not value.startswith("b/"):
                    raise ValueError("Patch has an invalid destination path.")
                paths.append(value[2:])
            elif line.startswith("--- "):
                value = line[4:].strip()
                old_paths.append(None if value == "/dev/null" else value.removeprefix("a/"))
        if not paths:
            raise ValueError("Patch contains no recognised file changes.")
        unique = list(dict.fromkeys(paths))
        for value in unique:
            self._safe_path(value)
        for old in old_paths:
            if old is not None and old not in unique:
                raise PermissionError("File renames are not supported by the repair module.")
        return unique

    def list_files(self) -> list[str]:
        tracked = self._git(["ls-files", "-z"]).stdout.split("\0")
        new = self._git(["ls-files", "-z", "--others", "--exclude-standard"]).stdout.split("\0")
        return [
            name for name in tracked + [n for n in new if n.endswith((".py", ".md"))]
            if name and Path(name).suffix.lower() in READABLE_SUFFIXES
        ]

    def _share_code(self) -> None:
        if not self._may_share_code:
            self._authorize("share_project_code_with_gemini", {"scope": "tracked source files, this session"})
            self._may_share_code = True

    def _tracked_source(self, relative: str) -> Path:
        target = self._safe_path(relative)
        if relative.replace("\\", "/") not in self.list_files() or not target.is_file():
            raise PermissionError("Only tracked source and documentation files can be used.")
        return target

    def read_file(self, relative: str, start_line: int = 1) -> str:
        """Return numbered lines from ``start_line``, up to the size limit."""
        target = self._tracked_source(relative)
        self._share_code()
        lines = target.read_text(encoding="utf-8").splitlines()
        start = max(1, int(start_line))
        output, size = [], 0
        for number in range(start, len(lines) + 1):
            line = f"{number}: {lines[number - 1]}"
            size += len(line) + 1
            if size > MAX_READ_CHARS:
                output.append(f"... continue with start_line={number} of {len(lines)}")
                break
            output.append(line)
        return "\n".join(output)

    def search_code(self, query: str) -> str:
        query = str(query).strip().lower()
        if len(query) < 2:
            raise ValueError("Search text is too short.")
        self._share_code()
        matches = []
        for name in self.list_files():
            text = self._tracked_source(name).read_text(encoding="utf-8")
            for number, line in enumerate(text.splitlines(), 1):
                if query in line.lower():
                    matches.append(f"{name}:{number}: {line.strip()[:200]}")
        return "\n".join(matches[:60]) or "No matches."

    def _check_writable(self, relative: str) -> None:
        normalized = PurePosixPath(relative.replace("\\", "/")).as_posix().lower()
        if normalized in LOCKED_FILES or normalized.startswith(LOCKED_PREFIXES):
            raise PermissionError(f"JARVIS is not allowed to change its safety file: {relative}")

    def edit_file(self, relative: str, old_text: str, new_text: str) -> str:
        """Replace one exact piece of text, with backup and automatic syntax rollback."""
        self._check_writable(relative)
        target = self._tracked_source(relative)
        content = target.read_text(encoding="utf-8")
        if not old_text or content.count(old_text) != 1:
            raise ValueError("old_text must match exactly one place. Read the file and include more lines.")
        updated = content.replace(old_text, new_text)
        if target.suffix == ".py":
            compile(updated, relative, "exec")  # refuse broken code before asking
        self._authorize("edit_project_file", {"file": relative, "old": old_text, "new": new_text})
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = self.repository / BACKUP_DIR / stamp
        (backup / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup / relative)
        manifest = {"created_at": stamp, "files": [{"path": relative, "existed": True}]}
        (backup / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        target.write_text(updated, encoding="utf-8")
        return stamp

    def create_file(self, relative: str, content: str) -> str:
        """Add a new Python or Markdown file, for example a module for a new feature."""
        self._check_writable(relative)
        target = self._safe_path(relative)
        allowed_extensions = {
            ".py", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".ini",
            ".cfg", ".sh", ".ps1", ".bat", ".cmd", ".js", ".jsx", ".ts",
            ".tsx", ".html", ".htm", ".css", ".scss", ".java", ".kt", ".go",
            ".rs", ".c", ".h", ".cpp", ".hpp", ".cs", ".php", ".rb", ".sql",
            ".xml", ".properties", ".env.example",
        }
        if target.suffix.lower() not in allowed_extensions or target.exists():
            raise PermissionError("Only new files with a supported source/configuration extension can be created.")
        if target.suffix.lower() == ".py":
            compile(content, relative, "exec")
        self._authorize("create_project_file", {"file": relative, "content": content})
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return relative

    def apply_patch(self, patch: str) -> str:
        if not isinstance(patch, str) or not patch.strip() or len(patch) > 500_000:
            raise ValueError("Patch is empty or exceeds the 500 KB safety limit.")
        paths = self._changed_paths(patch)
        for path in paths:
            self._check_writable(path)
        check = self._git(["apply", "--check", "--"], patch)
        if check.returncode:
            raise RuntimeError("Git rejected the patch during validation.")

        self._authorize("apply_code_patch", {"files": paths, "patch": patch, "patch_bytes": len(patch.encode("utf-8"))})
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_root = self.repository / BACKUP_DIR / stamp
        backup_root.mkdir(parents=True, exist_ok=False)
        manifest = {"created_at": stamp, "files": []}

        for relative in paths:
            source = self._safe_path(relative)
            exists = source.is_file()
            manifest["files"].append({"path": relative, "existed": exists})
            if exists:
                destination = backup_root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)

        (backup_root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        applied = self._git(["apply", "--"], patch)
        if applied.returncode:
            raise RuntimeError(f"Patch application failed; backup retained at {backup_root}")
        return str(backup_root.relative_to(self.repository))

    def rollback(self, backup_id: str) -> None:
        # apply_patch reports ".jarvis_backups/<id>"; accept that form as well as the bare id.
        backup_id = str(backup_id).replace("\\", "/").removeprefix(f"{BACKUP_DIR}/")
        backup_root = (self.repository / BACKUP_DIR / backup_id).resolve()
        expected_root = (self.repository / BACKUP_DIR).resolve()
        if expected_root not in backup_root.parents or not backup_root.is_dir():
            raise ValueError("Unknown or invalid backup identifier.")
        manifest = json.loads((backup_root / "manifest.json").read_text(encoding="utf-8"))
        entries = manifest.get("files", [])
        paths = [item["path"] for item in entries]
        for relative in paths:
            self._safe_path(relative)
        self._authorize("rollback_code_changes", {"backup": backup_id, "files": paths})

        for item in entries:
            target = self._safe_path(item["path"])
            if item["existed"]:
                saved = backup_root / item["path"]
                if not saved.is_file():
                    raise RuntimeError(f"Backup file is missing: {item['path']}")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(saved, target)
            elif target.exists() and target.is_file():
                target.unlink()

    def run_approved_checks(self, run_tests: bool = False) -> str:
        tracked = self._git(["ls-files", "-z", "--", "*.py"]).stdout
        python_files = [item for item in tracked.split("\0") if item]
        if not python_files:
            raise RuntimeError("No tracked Python files were found to compile.")
        commands = [[sys.executable, "-m", "py_compile", *python_files]]
        if run_tests:
            commands.append([sys.executable, "-m", "unittest", "discover", "-s", "tests"])
        self._authorize("run_project_checks", {"commands": commands})
        outputs = []
        for command in commands:
            result = subprocess.run(
                command, cwd=self.repository, capture_output=True, text=True,
                timeout=300, check=False, shell=False,
            )
            outputs.append(f"$ {' '.join(command)}\n{result.stdout}{result.stderr}")
            if result.returncode:
                raise RuntimeError("\n".join(outputs))
        return "\n".join(outputs)
