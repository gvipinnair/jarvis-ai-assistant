"""Open links the way a person would: as a new tab in Chrome when it is installed."""
from __future__ import annotations

import os
import shutil
import subprocess
import webbrowser
from pathlib import Path


def find_chrome() -> str | None:
    found = shutil.which("chrome.exe")
    if found or os.name != "nt":
        return found
    for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        path = Path(os.environ.get(root, "")) / "Google/Chrome/Application/chrome.exe"
        if os.environ.get(root) and path.is_file():
            return str(path)
    return None


def open_tab(url: str) -> bool:
    """New tab in the running Chrome; the default browser otherwise (JARVIS_BROWSER=default)."""
    chrome = None if os.getenv("JARVIS_BROWSER", "chrome").lower() == "default" else find_chrome()
    if chrome:
        try:
            # Chrome hands the URL to its open window as a new tab and comes forward.
            subprocess.Popen([chrome, url], shell=False, close_fds=True)
            return True
        except OSError:
            pass
    return webbrowser.open(url, new=2)
