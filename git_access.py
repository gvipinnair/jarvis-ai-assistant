"""Safe Git access for JARVIS using the user's existing Git installation.

Read-only inspection is available by default. Fetch, pull, commit and push each
require a separate approval callback. Credentials are never accepted as input
or written to project files; Git Credential Manager handles authentication.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable


ApprovalCallback = Callable[[str, dict], bool]


class GitAccess:
    def __init__(self, repository: str | Path, approval_callback: ApprovalCallback | None = None):
        self.repository = Path(repository).expanduser().resolve()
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
            # Do not echo credential-helper output or environment details.
            message = result.stderr.strip().splitlines()
            raise RuntimeError(message[-1] if message else "Git command failed.")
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

    def commit_staged(self, message: str) -> str:
        if not message.strip() or len(message) > 160:
            raise ValueError("Commit message must be 1–160 characters.")
        self._authorize("git_commit", {"message": message})
        return self._run(["commit", "-m", message], timeout=120)

    def push_current_branch(self, remote: str = "origin") -> str:
        if remote not in self.remote_names():
            raise ValueError("Unknown Git remote.")
        branch = self.current_branch()
        if not branch:
            raise RuntimeError("Detached HEAD: refusing to push.")
        self._authorize("git_push", {"remote": remote, "branch": branch})
        return self._run(["push", remote, branch], timeout=180)
