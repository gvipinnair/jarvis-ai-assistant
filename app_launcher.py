"""Open any application that appears in the Windows Start menu."""
from __future__ import annotations

import json
import os
import re
import subprocess

# The Run dialog would turn typed text into commands without a confirmation.
BLOCKED = {"run"}


def start_apps() -> list[tuple[str, str]]:
    """(name, AppID) pairs for every Start menu entry."""
    if os.name != "nt":
        raise RuntimeError("Listing applications needs Windows.")
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
        capture_output=True, encoding="utf-8", errors="replace", timeout=30, check=True,
    )
    data = json.loads(result.stdout or "[]")
    return [(item["Name"], item["AppID"]) for item in (data if isinstance(data, list) else [data])]


def find_app(wanted: str, apps: list[tuple[str, str]]) -> tuple[str, str]:
    """Best match by exact name, then start of name, then whole words."""
    query = " ".join(str(wanted).lower().split())
    if len(query) < 2:
        raise ValueError("Say the application name.")
    usable = [a for a in apps if "uninstall" not in a[0].lower() and a[0].lower() not in BLOCKED]
    for match in (
        lambda name: name == query,
        lambda name: name.startswith(query),
        lambda name: re.search(rf"\b{re.escape(query)}\b", name),
    ):
        found = [a for a in usable if match(a[0].lower())]
        if found:
            return min(found, key=lambda a: len(a[0]))
    raise ValueError(f"No installed application called {wanted!r} was found in the Start menu.")


def launch(wanted: str) -> str:
    name, app_id = find_app(wanted, start_apps())
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"], shell=False, close_fds=True)
    return f"Opened {name}."
