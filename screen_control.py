"""Screen capture and tightly allow-listed Windows desktop actions for JARVIS."""

from __future__ import annotations

import os
import subprocess
import time

import mss
from mss.tools import to_png
import pyautogui


APP_ALLOWLIST = {
    "chrome": ["cmd", "/c", "start", "", "chrome"],
    "google chrome": ["cmd", "/c", "start", "", "chrome"],
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "vscode": ["cmd", "/c", "start", "", "code"],
    "visual studio code": ["cmd", "/c", "start", "", "code"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
}
HOTKEY_ALLOWLIST = {
    "ctrl+c": ("ctrl", "c"),
    "ctrl+v": ("ctrl", "v"),
    "ctrl+x": ("ctrl", "x"),
    "ctrl+s": ("ctrl", "s"),
    "ctrl+z": ("ctrl", "z"),
    "ctrl+a": ("ctrl", "a"),
    "ctrl+f": ("ctrl", "f"),
    "alt+tab": ("alt", "tab"),
    "win+d": ("win", "d"),
    "ctrl+shift+esc": ("ctrl", "shift", "esc"),
}


def capture_screen() -> bytes:
    """Capture the primary monitor as PNG bytes; called only for explicit screen requests."""
    with mss.mss() as capture:
        monitor = capture.monitors[1]
        shot = capture.grab(monitor)
        return to_png(shot.rgb, shot.size)


def execute_action(action: dict) -> str:
    """Execute only supported desktop actions. Never execute arbitrary shell commands."""
    kind = str(action.get("type", "none")).lower()

    if kind == "open_app":
        app = str(action.get("app", "")).strip().lower()
        command = APP_ALLOWLIST.get(app)
        if not command:
            return f"I can't open '{app}' because it is not on my approved app list."
        subprocess.Popen(command, shell=False)
        return f"Opening {app}."

    if kind == "click":
        x, y = int(action.get("x", -1)), int(action.get("y", -1))
        width, height = pyautogui.size()
        if not (0 <= x < width and 0 <= y < height):
            return "I couldn't click that location because the coordinates are outside the screen."
        pyautogui.click(x, y)
        return f"Clicked at screen position {x}, {y}."

    if kind == "type_text":
        value = str(action.get("text", ""))
        if not value or len(value) > 2000:
            return "The text is empty or too long to type."
        pyautogui.write(value, interval=0.015)
        return "Typed the requested text."

    if kind == "hotkey":
        combo = str(action.get("keys", "")).lower().replace(" ", "")
        keys = HOTKEY_ALLOWLIST.get(combo)
        if not keys:
            return f"The keyboard shortcut '{combo}' is not approved."
        pyautogui.hotkey(*keys)
        return f"Pressed {combo}."

    if kind == "scroll":
        direction = str(action.get("direction", "down")).lower()
        amount = max(1, min(abs(int(action.get("amount", 3))), 10))
        if direction not in ("up", "down"):
            return "Scroll direction must be up or down."
        pyautogui.scroll(amount if direction == "up" else -amount)
        return f"Scrolled {direction}."

    return "No desktop action was performed."
