"""Safe Git access for JARVIS using the user's existing Git installation.

Read-only inspection is available by default. Fetch, pull, commit and push each
require a separate approval callback. Credentials are never accepted as input
or written to project files; Git Credential Manager handles authentication.
"""
from __future__ import annotations

import subprocess
import os
import sys
from pathlib import Path
from typing import Callable


ApprovalCallback = Callable[[str, dict], bool]

PROTECTED_NAMES = {"id_rsa", "id_ed25519", "credentials.json", "service-account.json"}
PROTECTED_SUFFIXES = (".pem", ".key", ".p12", ".pfx")
PROTECTED_DIRS = {"secrets", "credentials", "keys", ".git"}


def is_protected_path(value: str | Path) -> bool:
    """True for environment files, keys and anything under a secrets-style folder."""
    path = Path(value)
    name = path.name.lower()
    parts = {part.lower() for part in path.parts}
    return (
        name.startswith(".env")
        or name in PROTECTED_NAMES
        or name.endswith(PROTECTED_SUFFIXES)
        or bool(parts & PROTECTED_DIRS)
    )


class GitAccess:
    def __init__(self, repository: str | Path | None = None, approval_callback: ApprovalCallback | None = None):
        configured = repository or os.getenv("JARVIS_REPO_PATH") or Path(__file__).resolve().parent
        self.repository = Path(configured).expanduser().resolve()
        self._approval_callback = approval_callback
        if not (self.repository / ".git").exists():
            raise ValueError(f"Not a Git working tree: {self.repository}")

    def _run(self, args: list[str], timeout: int = 30) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=self.repository,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            shell=False,
        )
        if result.returncode:
            # Never echo raw Git stderr: remote URLs or helpers can leak secrets.
            raise RuntimeError("Git command failed. Check Git Credential Manager and repository status locally.")
        return result.stdout.strip()

    def _authorize(self, action: str, details: dict) -> None:
        if self._approval_callback is None:
            raise PermissionError("Git write/network operation is locked: no approval handler.")
        if self._approval_callback(action, details) is not True:
            raise PermissionError(f"User did not approve Git operation: {action}")

    def status(self) -> str:
        return self._run(["status", "--short", "--branch"])

    def current_branch(self) -> str:
        return self._run(["branch", "--show-current"])

    def branch_info(self) -> dict:
        branch = self.current_branch()
        if not branch:
            return {"branch": None, "detached_head": self._run(["rev-parse", "--short", "HEAD"])}
        result = subprocess.run(["git", "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"], cwd=self.repository, capture_output=True, text=True, timeout=10, check=False, shell=False)
        return {"branch": branch, "upstream": result.stdout.strip() if result.returncode == 0 else None}

    def diff(self, staged: bool = False) -> str:
        return self._run(["diff", "--cached" if staged else "--"])

    def recent_commits(self, limit: int = 8) -> str:
        limit = max(1, min(int(limit), 30))
        return self._run(["log", f"-{limit}", "--oneline", "--decorate"])

    def remote_names(self) -> list[str]:
        # Return names only; never expose remote URLs that might contain credentials.
        output = self._run(["remote"])
        return [line for line in output.splitlines() if line.strip()]

    def fetch(self, remote: str = "origin") -> str:
        if remote not in self.remote_names():
            raise ValueError("Unknown Git remote.")
        self._authorize("git_fetch", {"remote": remote})
        return self._run(["fetch", "--prune", remote], timeout=120)

    def pull_ff_only(self, remote: str = "origin") -> str:
        if remote not in self.remote_names():
            raise ValueError("Unknown Git remote.")
        branch = self.current_branch()
        if not branch:
            raise RuntimeError("Detached HEAD: refusing to pull.")
        self._authorize("git_pull", {"remote": remote, "branch": branch, "mode": "fast-forward-only"})
        return self._run(["pull", "--ff-only", remote, branch], timeout=120)

    def stage_files(self, paths: list[str]) -> str:
        if not paths or len(paths) > 30:
            raise ValueError("Select between 1 and 30 explicit files.")
        safe_paths = []
        for value in paths:
            candidate = Path(value)
            if candidate.is_absolute() or ".." in candidate.parts or not candidate.parts:
                raise PermissionError("Unsafe Git path.")
            if is_protected_path(candidate):
                raise PermissionError("Refusing to stage an environment or credential file.")
            resolved = (self.repository / candidate).resolve()
            if self.repository not in resolved.parents or not resolved.is_file():
                raise ValueError(f"File is missing or outside the repository: {value}")
            safe_paths.append(candidate.as_posix())
        self._authorize("git_stage_files", {"files": safe_paths})
        return self._run(["add", "--", *safe_paths], timeout=60)

    def commit_staged(self, message: str) -> str:
        if not message.strip() or len(message) > 160:
            raise ValueError("Commit message must be 1–160 characters.")
        staged = self._run(["diff", "--cached", "--name-only", "-z"])
        files = [item for item in staged.split("\0") if item]
        if not files:
            raise RuntimeError("There are no staged files to commit.")
        for item in files:
            if is_protected_path(item):
                raise PermissionError("Refusing to commit an environment or credential file.")
        self._authorize("git_commit", {"message": message, "staged_files": files})
        return self._run(["commit", "-m", message], timeout=120)

    def publish(self, message: str, remote: str = "origin") -> str:
        """Test, commit and push the changed source files after a single approval."""
        if not message.strip() or len(message) > 160:
            raise ValueError("Commit message must be 1\u2013160 characters.")
        if remote not in self.remote_names():
            raise ValueError("Unknown Git remote.")
        branch = self.current_branch()
        if not branch:
            raise RuntimeError("Detached HEAD: refusing to push.")
        changed = self._run(["ls-files", "-z", "--modified", "--others", "--exclude-standard"])
        files = sorted({
            name for name in changed.split("\0")
            if Path(name).suffix.lower() in {".py", ".md", ".yml", ".yaml"}
            and (self.repository / name).is_file()
            and not is_protected_path(name)
        })
        if not files:
            raise RuntimeError("There are no code changes to publish.")
        self._authorize("publish_code_to_github", {"branch": branch, "message": message, "files": files})
        tests = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=self.repository, capture_output=True, text=True, timeout=300, check=False,
        )
        if tests.returncode:
            raise RuntimeError(f"Nothing was pushed because the tests failed: {tests.stderr[-1500:]}")
        self._run(["add", "--", *files], timeout=60)
        self._run(["commit", "-m", message, "--", *files], timeout=120)
        self._run(["push", remote, branch], timeout=180)
        return f"Tested, committed and pushed {len(files)} file(s) to {branch}."

    def push_current_branch(self, remote: str = "origin") -> str:
        if remote not in self.remote_names():
            raise ValueError("Unknown Git remote.")
        branch = self.current_branch()
        if not branch:
            raise RuntimeError("Detached HEAD: refusing to push.")
        self._authorize("git_push", {"remote": remote, "branch": branch})
        return self._run(["push", remote, branch], timeout=180)
