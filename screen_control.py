"""Windows desktop adapters with autonomous routine control and guarded consequential actions.

Routine observation, navigation, clicking, typing, and keyboard interaction run
without per-action prompts. Only explicitly consequential actions require approval.
"""
from __future__ import annotations

import time
import os
import shutil
import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import urlparse
from typing import Callable, Iterable


ApprovalCallback = Callable[[str, dict], bool]


class ScreenControlError(RuntimeError):
    """Raised when a desktop operation is unavailable or not approved."""


class ScreenController:
    """Allowlisted desktop control; prompts only for consequential operations."""

    def __init__(self, approval_callback: ApprovalCallback | None = None):
        self._approval_callback = approval_callback
        self._last_capture_size: tuple[int, int] | None = None

    @staticmethod
    def _enable_windows_dpi_awareness() -> None:
        """Make Windows APIs, screenshots, and mouse coordinates use physical pixels."""
        if os.name != "nt":
            return
        try:
            import ctypes
            # PER_MONITOR_AWARE_V2; must be set before initializing GUI libraries.
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                try:
                    import ctypes
                    ctypes.windll.user32.SetProcessDPIAware()
                except Exception:
                    pass

    def _map_capture_coordinates(self, x: int, y: int, width: int, height: int) -> tuple[int, int]:
        """Map coordinates from the latest screenshot into the current desktop space."""
        source = self._last_capture_size
        if source is None:
            raise ScreenControlError("Capture the screen immediately before clicking or scrolling.")
        source_width, source_height = source
        if not (0 <= int(x) < source_width and 0 <= int(y) < source_height):
            raise ValueError(
                f"Coordinates ({x}, {y}) are outside the latest screenshot "
                f"({source_width}x{source_height})."
            )
        # Pixel-center scaling avoids landing one pixel beyond the right/bottom edge.
        mapped_x = min(width - 1, max(0, round((int(x) + 0.5) * width / source_width - 0.5)))
        mapped_y = min(height - 1, max(0, round((int(y) + 0.5) * height / source_height - 0.5)))
        return mapped_x, mapped_y

    def _confirm_consequential(self, action: str, details: dict) -> None:
        callback = self._approval_callback
        if callback is None:
            raise PermissionError(
                "This consequential action needs explicit spoken approval, but no approval handler is configured."
            )
        if callback(action, details) is not True:
            raise PermissionError(f"User did not approve consequential action: {action}")

    @staticmethod
    def _desktop_modules():
        ScreenController._enable_windows_dpi_awareness()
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
        """Capture the display and remember its exact pixel dimensions for later clicks."""
        pyautogui, _, _, _ = self._desktop_modules()
        import io

        screenshot = pyautogui.screenshot()
        self._last_capture_size = (int(screenshot.width), int(screenshot.height))
        current = pyautogui.size()
        print(
            f"[JARVIS] Display detected: screenshot={screenshot.width}x{screenshot.height}, "
            f"desktop={current.width}x{current.height}"
        )
        output = io.BytesIO()
        screenshot.save(output, format="PNG")
        return output.getvalue()

    def click(self, x: int, y: int, button: str = "left", consequential: bool = False) -> None:
        """Click a visible coordinate; confirm only consequential actions."""
        if button not in {"left", "right", "middle"}:
            raise ValueError("Only left, right, and middle clicks are allowed.")
        if int(x) < 0 or int(y) < 0:
            raise ValueError("Click coordinates must be non-negative.")
        if consequential:
            self._confirm_consequential(
                "click_consequential",
                {"x": int(x), "y": int(y), "button": button},
            )
        pyautogui, _, _, _ = self._desktop_modules()
        current = pyautogui.size()
        mapped_x, mapped_y = self._map_capture_coordinates(
            int(x), int(y), int(current.width), int(current.height)
        )
        print(
            f"[JARVIS] Click coordinate mapped: screenshot=({x},{y}) -> "
            f"desktop=({mapped_x},{mapped_y}); current={current.width}x{current.height}"
        )
        pyautogui.click(x=mapped_x, y=mapped_y, button=button)

    def type_text(self, text: str) -> None:
        """Type literal text into the focused field without a per-action prompt."""
        if not isinstance(text, str) or not text:
            raise ValueError("Text must be a non-empty string.")
        if len(text) > 4000:
            raise ValueError("Text is too long for a single approved typing action.")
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
        """Press an allowlisted key; Enter requires approval because it may submit or send."""
        allowed = {
            "enter", "tab", "esc", "escape", "space", "backspace", "delete",
            "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
        }
        normalized = str(key).strip().lower()
        if normalized not in allowed:
            raise ValueError("That key is not in the JARVIS single-key allowlist.")
        if normalized == "enter":
            self._confirm_consequential(
                "press_enter",
                {"key": normalized, "may_submit_or_send": True},
            )
        pyautogui, _, _, _ = self._desktop_modules()
        pyautogui.press(normalized)

    def hotkey(self, keys: Iterable[str]) -> None:
        """Send an allowlisted shortcut; Ctrl+Enter requires approval because it may submit."""
        normalized = tuple(str(key).strip().lower() for key in keys)
        allowed = {
            "ctrl", "alt", "shift", "win", "tab", "esc", "escape",
            "c", "v", "x", "a", "s", "f", "w", "t", "n", "l",
        }
        if not 1 <= len(normalized) <= 3 or any(key not in allowed for key in normalized):
            raise ValueError("Hotkey is not in the JARVIS allowlist.")
        if {"ctrl", "alt", "delete"}.issubset(set(normalized)):
            raise ValueError("Secure system key combinations are blocked.")
        if "enter" in normalized and ("ctrl" in normalized or "alt" in normalized):
            self._confirm_consequential(
                "submit_shortcut",
                {"keys": list(normalized), "may_submit_or_send": True},
            )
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
        if not resolved and os.name == "nt" and name in {"chrome", "google chrome"}:
            candidates = [
                Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
                Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
            ]
            resolved = next((str(path) for path in candidates if path.is_file()), None)
            if not resolved:
                try:
                    import winreg
                    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                        try:
                            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as key:
                                candidate, _ = winreg.QueryValueEx(key, None)
                            if Path(candidate).is_file():
                                resolved = candidate
                                break
                        except OSError:
                            continue
                except ImportError:
                    pass
        if not resolved and os.name == "nt" and executable.lower().endswith(".exe"):
            resolved = executable
        if not resolved:
            raise ScreenControlError(f"{name} was not found. Check that it is installed.")
        try:
            subprocess.Popen([resolved], shell=False, close_fds=True)
        except OSError as exc:
            raise ScreenControlError(f"Windows could not launch {name}: {exc}") from exc
        return f"Opened {name}."

    def open_url(self, url: str) -> str:
        """Open a normal web URL; reject executable and non-web URI schemes."""
        value = str(url).strip()
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Only complete HTTP or HTTPS URLs without embedded credentials can be opened.")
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
        current = pyautogui.size()
        mapped_x, mapped_y = self._map_capture_coordinates(
            int(x), int(y), int(current.width), int(current.height)
        )
        pyautogui.scroll(clicks, x=mapped_x, y=mapped_y)
