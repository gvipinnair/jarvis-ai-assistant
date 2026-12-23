"""Permission-gated Windows desktop controls for JARVIS.

No screen capture or input action is permitted unless the caller supplies an
approval callback and that callback explicitly returns True for that action.
The realtime voice worker uses confirmations for consequential input; allowlisted app launch and scrolling are routine actions.
"""
from __future__ import annotations

import time
import os
import shutil
import subprocess
import webbrowser
from urllib.parse import urlparse
from typing import Callable, Iterable


ApprovalCallback = Callable[[str, dict], bool]


class ScreenControlError(RuntimeError):
    """Raised when a desktop operation is unavailable or not approved."""


class ScreenController:
    """Small allowlisted screen-control surface with per-action approval."""

    def __init__(self, approval_callback: ApprovalCallback | None = None):
        self._approval_callback = approval_callback

    def _authorize(self, action: str, details: dict) -> None:
        callback = self._approval_callback
        if callback is None:
            raise PermissionError(
                "Screen control is locked: no interactive approval handler is configured."
            )
        if callback(action, details) is not True:
            raise PermissionError(f"User did not approve screen action: {action}")

    @staticmethod
    def _desktop_modules():
        try:
            import pyautogui
            import pyperclip
            import mss
            from PIL import Image
        except ImportError as exc:
            raise ScreenControlError(
                "Screen control dependencies are missing. Install requirements.txt."
            ) from exc
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.12
        return pyautogui, mss, Image, pyperclip

    def capture_screen(self) -> bytes:
        """Capture the primary display after explicit approval; return PNG bytes."""
        self._authorize("capture_screen", {"scope": "primary_display", "share_with_gemini": True})
        _, mss, Image, _ = self._desktop_modules()
        import io

        with mss.mss() as capture:
            shot = capture.grab(capture.monitors[1])
            image = Image.frombytes("RGB", shot.size, shot.rgb)
            output = io.BytesIO()
            image.save(output, format="PNG")
            return output.getvalue()

    def click(self, x: int, y: int, button: str = "left") -> None:
        """Click a screen coordinate after per-click approval."""
        if button not in {"left", "right", "middle"}:
            raise ValueError("Only left, right, and middle clicks are allowed.")
        if int(x) < 0 or int(y) < 0:
            raise ValueError("Click coordinates must be non-negative.")
        details = {"x": int(x), "y": int(y), "button": button}
        self._authorize("click", details)
        pyautogui, _, _, _ = self._desktop_modules()
        width, height = pyautogui.size()
        if not (int(x) < width and int(y) < height):
            raise ValueError("Click coordinates are outside the current screen.")
        pyautogui.click(x=int(x), y=int(y), button=button)

    def type_text(self, text: str) -> None:
        """Type literal text only after showing the exact text for approval."""
        if not isinstance(text, str) or not text:
            raise ValueError("Text must be a non-empty string.")
        if len(text) > 4000:
            raise ValueError("Text is too long for a single approved typing action.")
        self._authorize("type_text", {"text": text, "length": len(text)})
        pyautogui, _, _, pyperclip = self._desktop_modules()
        previous_clipboard = None
        try:
            previous_clipboard = pyperclip.paste()
        except Exception:
            pass
        try:
            pyperclip.copy(text)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.25)
        finally:
            if previous_clipboard is not None:
                try:
                    pyperclip.copy(previous_clipboard)
                except Exception:
                    pass

    def press_key(self, key: str) -> None:
        """Press one named key after approval; Enter is treated as consequential."""
        allowed = {
            "enter", "tab", "esc", "escape", "space", "backspace", "delete",
            "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
        }
        normalized = str(key).strip().lower()
        if normalized not in allowed:
            raise ValueError("That key is not in the JARVIS single-key allowlist.")
        self._authorize("press_key", {"key": normalized, "may_submit_or_send": normalized == "enter"})
        pyautogui, _, _, _ = self._desktop_modules()
        pyautogui.press(normalized)

    def hotkey(self, keys: Iterable[str]) -> None:
        """Send a short allowlisted key combination after explicit approval."""
        normalized = tuple(str(key).strip().lower() for key in keys)
        allowed = {
            "ctrl", "alt", "shift", "win", "tab", "esc", "escape",
            "c", "v", "x", "a", "s", "f", "w", "t", "n", "l",
        }
        if not 1 <= len(normalized) <= 3 or any(key not in allowed for key in normalized):
            raise ValueError("Hotkey is not in the JARVIS allowlist.")
        if {"ctrl", "alt", "delete"}.issubset(set(normalized)):
            raise ValueError("Secure system key combinations are blocked.")
        self._authorize("hotkey", {"keys": list(normalized)})
        pyautogui, _, _, _ = self._desktop_modules()
        pyautogui.hotkey(*normalized)

    def open_app(self, app: str) -> str:
        """Launch only a fixed set of common desktop applications."""
        name = " ".join(str(app).lower().split())
        commands = {
            "notepad": "notepad.exe",
            "calculator": "calc.exe",
            "file explorer": "explorer.exe",
            "explorer": "explorer.exe",
            "chrome": "chrome.exe",
            "google chrome": "chrome.exe",
            "edge": "msedge.exe",
            "microsoft edge": "msedge.exe",
            "vscode": "code",
            "visual studio code": "code",
            "terminal": "wt.exe",
            "task manager": "taskmgr.exe",
        }
        if name == "whatsapp":
            if os.name != "nt" or not webbrowser.open("whatsapp://", new=1):
                raise ScreenControlError("WhatsApp could not be opened through its registered Windows app link.")
            return "Opened WhatsApp."
        executable = commands.get(name)
        if not executable:
            raise ValueError("App is not in the JARVIS launch allowlist.")
        resolved = shutil.which(executable)
        if not resolved and os.name == "nt" and executable.lower().endswith(".exe"):
            resolved = executable
        if not resolved:
            raise ScreenControlError(f"{name} is not installed or not available on PATH.")
        subprocess.Popen([resolved], shell=False, close_fds=True)
        return f"Opened {name}."

    def open_url(self, url: str) -> str:
        """Open a normal web URL; reject executable and non-web URI schemes."""
        value = str(url).strip()
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Only complete HTTP or HTTPS URLs can be opened.")
        if len(value) > 2048 or any(ord(ch) < 32 for ch in value):
            raise ValueError("URL is invalid or too long.")
        if not webbrowser.open(value, new=2):
            raise ScreenControlError("Windows could not open the requested URL.")
        return f"Opened {parsed.hostname}."

    def scroll(self, direction: str, amount: int = 3, x: int | None = None, y: int | None = None) -> None:
        """Scroll a small, bounded amount. Scrolling is reversible routine navigation."""
        normalized = str(direction).strip().lower()
        if normalized not in {"up", "down"}:
            raise ValueError("Scroll direction must be up or down.")
        clicks = max(1, min(int(amount), 10)) * (1 if normalized == "up" else -1)
        pyautogui, _, _, _ = self._desktop_modules()
        if x is None and y is None:
            pyautogui.scroll(clicks)
            return
        if x is None or y is None:
            raise ValueError("Both x and y coordinates are required together.")
        width, height = pyautogui.size()
        if not (0 <= int(x) < width and 0 <= int(y) < height):
            raise ValueError("Scroll coordinates are outside the current screen.")
        pyautogui.scroll(clicks, x=int(x), y=int(y))
