"""Permission-gated Windows desktop controls for JARVIS.

No screen capture or input action is permitted unless the caller supplies an
approval callback and that callback explicitly returns True for that action.
The realtime voice worker invokes this module only through visible, per-action approval.
"""
from __future__ import annotations

import time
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
