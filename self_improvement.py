"""Approval-gated code repair primitives for JARVIS.

This module accepts unified Git patches, rejects protected paths, creates local
backups, checks the patch before applying it, and provides rollback. It does not
generate patches, run arbitrary shell commands, or push changes to GitHub.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


ApprovalCallback = Callable[[str, dict], bool]
PROTECTED_PARTS = {
    ".git", ".venv", ".venv312", "__pycache__", ".env", "secrets",
    "credentials", "credential", "keys", "certs",
}
BACKUP_DIR = ".jarvis_backups"


class SelfRepair:
    def __init__(self, repository: str | Path, approval_callback: ApprovalCallback | None = None):
        self.repository = Path(repository).expanduser().resolve()
        self._approval_callback = approval_callback
        if not (self.repository / ".git").exists():
            raise ValueError(f"Not a Git working tree: {self.repository}")

    def _authorize(self, action: str, details: dict) -> None:
        if self._approval_callback is None:
            raise PermissionError("Self-repair is locked: no interactive approval handler.")
        if self._approval_callback(action, details) is not True:
            raise PermissionError(f"User did not approve self-repair action: {action}")

    def _git(self, args: list[str], patch: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args],
            cwd=self.repository,
            input=patch,
            text=True,
            capture_output=True,
            timeout=60,
            check=False,
            shell=False,
        )

    @staticmethod
    def _changed_paths(patch: str) -> list[str]:
        paths = []
        for line in patch.splitlines():
            if line.startswith("+++ b/"):
                paths.append(line[6:].strip())
        if not paths:
            raise ValueError("Patch contains no recognised file changes.")
        unique = list(dict.fromkeys(paths))
        for value in unique:
            path = Path(value)
            if path.is_absolute() or ".." in path.parts or any(part.lower() in PROTECTED_PARTS for part in path.parts):
                raise PermissionError(f"Patch touches a protected or unsafe path: {value}")
        return unique

    def apply_patch(self, patch: str) -> str:
        if not isinstance(patch, str) or not patch.strip() or len(patch) > 500_000:
            raise ValueError("Patch is empty or exceeds the 500 KB safety limit.")
        paths = self._changed_paths(patch)
        check = self._git(["apply", "--check", "--"], patch)
        if check.returncode:
            raise RuntimeError(check.stderr.strip() or "Patch validation failed.")

        self._authorize("apply_code_patch", {"files": paths, "patch_bytes": len(patch.encode("utf-8"))})
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_root = self.repository / BACKUP_DIR / stamp
        backup_root.mkdir(parents=True, exist_ok=False)
        manifest = {"created_at": stamp, "files": []}

        for relative in paths:
            source = self.repository / relative
            exists = source.is_file()
            manifest["files"].append({"path": relative, "existed": exists})
            if exists:
                destination = backup_root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)

        (backup_root / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        applied = self._git(["apply", "--"], patch)
        if applied.returncode:
            raise RuntimeError(applied.stderr.strip() or f"Patch failed; backup retained at {backup_root}")
        return str(backup_root.relative_to(self.repository))

    def rollback(self, backup_id: str) -> None:
        backup_root = (self.repository / BACKUP_DIR / backup_id).resolve()
        expected_root = (self.repository / BACKUP_DIR).resolve()
        if expected_root not in backup_root.parents or not backup_root.is_dir():
            raise ValueError("Unknown or invalid backup identifier.")
        manifest_path = backup_root / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        paths = [item["path"] for item in manifest.get("files", [])]
        self._authorize("rollback_code_changes", {"backup": backup_id, "files": paths})

        for item in manifest.get("files", []):
            target = self.repository / item["path"]
            if item["existed"]:
                saved = backup_root / item["path"]
                if not saved.is_file():
                    raise RuntimeError(f"Backup file is missing: {item['path']}")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(saved, target)
            elif target.exists() and target.is_file():
                target.unlink()

    def run_approved_checks(self, run_tests: bool = False) -> str:
        commands = [["python", "-m", "compileall", "-q", "."]]
        if run_tests:
            commands.append(["python", "-m", "pytest", "-q"])
        self._authorize("run_project_checks", {"commands": commands})
        outputs = []
        for command in commands:
            result = subprocess.run(
                command,
                cwd=self.repository,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
                shell=False,
            )
            outputs.append(f"$ {' '.join(command)}\n{result.stdout}{result.stderr}")
            if result.returncode:
                raise RuntimeError("\n".join(outputs))
        return "\n".join(outputs)
