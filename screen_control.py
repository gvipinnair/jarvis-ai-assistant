"""Windows desktop adapters with autonomous routine control and guarded consequential actions.

Routine observation, navigation, clicking, typing, and keyboard interaction run
without per-action prompts. Only explicitly consequential actions require approval.
"""
from __future__ import annotations

import time
import os
import re
import shutil
import subprocess
import webbrowser
from pathlib import Path

import app_launcher
import browser
from urllib.parse import quote_plus, urlparse
from typing import Callable, Iterable


ApprovalCallback = Callable[[str, dict], bool]

# Model image coordinates are normalized to this range, whatever the resolution.
COORDINATE_MAX = 1000
SCREEN_CAPTURE_MAX_AGE_SECONDS = 30
# Tamil and Malayalam script blocks.
NATIVE_SCRIPT = re.compile("[\u0b80-\u0bff\u0d00-\u0d7f]")
TERMINAL_WINDOWS = ("terminal", "powershell", "command prompt", "cmd.exe", "git bash")
# Enter can send, pay or execute in these, so it is never treated as plain navigation.
SENSITIVE_WINDOWS = TERMINAL_WINDOWS + (
    "whatsapp", "gmail", "outlook", "mail", "teams", "slack", "telegram", "discord",
    "messenger", "instagram", "pay", "bank", "checkout", "cart",
)
WINDOW_TITLES = {
    "chrome": "Google Chrome", "google chrome": "Google Chrome",
    "edge": "Edge", "microsoft edge": "Edge",
    "notepad": "Notepad", "calculator": "Calculator", "whatsapp": "WhatsApp",
    "vscode": "Visual Studio Code", "visual studio code": "Visual Studio Code",
    "youtube": "YouTube",
}


class ScreenControlError(RuntimeError):
    """Raised when a desktop operation is unavailable or not approved."""


class ScreenController:
    """Allowlisted desktop control; prompts only for consequential operations."""

    def __init__(self, approval_callback: ApprovalCallback | None = None):
        self._approval_callback = approval_callback
        self._has_capture = False
        self._capture_at: float | None = None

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

    def _map_coordinates(self, x: int, y: int, width: int, height: int) -> tuple[int, int]:
        """Map 0-1000 image coordinates onto the current desktop."""
        if not self._has_capture or self._capture_at is None:
            raise ScreenControlError("Capture a fresh screenshot immediately before a coordinate action.")
        if time.monotonic() - self._capture_at > SCREEN_CAPTURE_MAX_AGE_SECONDS:
            self._has_capture = False
            self._capture_at = None
            raise ScreenControlError("That screenshot is stale. Capture the screen again before acting.")
        if not (0 <= int(x) <= COORDINATE_MAX and 0 <= int(y) <= COORDINATE_MAX):
            raise ValueError(f"Coordinates ({x}, {y}) must be between 0 and {COORDINATE_MAX}.")
        return (
            round(int(x) * (width - 1) / COORDINATE_MAX),
            round(int(y) * (height - 1) / COORDINATE_MAX),
        )

    @staticmethod
    def foreground_window_title() -> str:
        """Title of the focused window, or an empty string when unknown."""
        if os.name != "nt":
            return ""
        try:
            import ctypes
            user32 = ctypes.windll.user32
            handle = user32.GetForegroundWindow()
            buffer = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(handle, buffer, 512)
            # "(3) WhatsApp" changes as messages arrive and would void a confirmation.
            return re.sub(r"^\(\d+\)\s*", "", buffer.value)
        except Exception:
            return ""

    @staticmethod
    def _matches(title: str, words: tuple[str, ...]) -> bool:
        lowered = title.lower()
        return any(re.search(rf"\b{re.escape(word)}\b", lowered) for word in words)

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
        pyautogui.PAUSE = 0.04
        return pyautogui, mss, Image, pyperclip

    def capture_screen(self) -> bytes:
        """Capture the primary display as a JPEG."""
        pyautogui, _, _, _ = self._desktop_modules()
        import io

        screenshot = pyautogui.screenshot().convert("RGB")
        # Smaller frames are lighter on the live session; clicks use 0-1000 anyway.
        size = int(os.getenv("JARVIS_SCREEN_SIZE", "1440"))
        screenshot.thumbnail((size, size))
        output = io.BytesIO()
        screenshot.save(output, format="JPEG", quality=80)
        self._has_capture = True
        self._capture_at = time.monotonic()
        return output.getvalue()

    def peek(self) -> bytes:
        """Tiny grey copy of the screen for noticing changes. Not usable for clicking."""
        pyautogui, _, _, _ = self._desktop_modules()
        return pyautogui.screenshot().convert("L").resize((192, 108)).tobytes()

    def live_frame(self) -> bytes:
        """A light frame for the live view. It does not count as a fresh capture for clicks."""
        pyautogui, _, _, _ = self._desktop_modules()
        import io

        frame = pyautogui.screenshot().convert("RGB")
        frame.thumbnail((768, 768))
        output = io.BytesIO()
        frame.save(output, format="JPEG", quality=70)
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
        if int(x) >= 900 and int(y) <= 50 and self._matches(self.foreground_window_title(), TERMINAL_WINDOWS):
            raise ScreenControlError(
                "Not clicked: that is the terminal's title bar and closing it stops JARVIS. Use window_control."
            )
        current = pyautogui.size()
        mapped_x, mapped_y = self._map_coordinates(x, y, current.width, current.height)
        self._has_capture = False
        self._capture_at = None
        print(f"[JARVIS] Click ({x},{y})/1000 -> desktop ({mapped_x},{mapped_y})")
        pyautogui.click(x=mapped_x, y=mapped_y, button=button)

    def _require_window(self, window: str) -> None:
        """Make sure the intended application has focus before typing into it."""
        title = self.foreground_window_title()
        if not title and os.name != "nt":
            return
        if window.lower() not in title.lower():
            self._focus_window(window)
            time.sleep(0.5)
            title = self.foreground_window_title()
        if window.lower() not in title.lower():
            raise ScreenControlError(
                f"Nothing was typed: {window} is not the focused window (focused: {title or 'unknown'})."
            )

    def type_text(self, text: str, window: str | None = None,
                  x: int | None = None, y: int | None = None,
                  native_script: bool = False) -> str:
        """Paste text into an input box.

        ``window`` names the application that must be focused and ``x``/``y`` the
        input box to click first. In WhatsApp the box is read back, so success is
        only reported when the text is really there, and ``text`` replaces the whole
        draft so that retries and longer dictation never pile up duplicates.
        Tamil and Malayalam are typed in English letters unless ``native_script``.
        """
        if not isinstance(text, str) or not text:
            raise ValueError("Text must be a non-empty string.")
        if len(text) > 4000:
            raise ValueError("Text is too long for a single approved typing action.")
        if (x is None) != (y is None):
            raise ValueError("Both x and y coordinates are required together.")
        if (not native_script and os.getenv("JARVIS_TYPING_SCRIPT", "latin").lower() != "native"
                and NATIVE_SCRIPT.search(text)):
            raise ValueError(
                "Nothing was typed: write the whole message in English letters (Tanglish or "
                "Manglish), keeping the same spoken words. Do not translate it into English."
            )
        pyautogui, _, _, pyperclip = self._desktop_modules()
        if window:
            self._require_window(str(window).strip())
        title = self.foreground_window_title()
        if self._matches(title, TERMINAL_WINDOWS):
            self._confirm_consequential("type_in_terminal", {"window": title, "text": text})
        whatsapp = "whatsapp" in f"{window or ''} {title}".lower()
        if whatsapp and x is None:
            raise ScreenControlError(
                "Nothing was typed: give x and y of the WhatsApp message or search box."
            )
        if x is not None:
            current = pyautogui.size()
            mapped_x, mapped_y = self._map_coordinates(x, y, current.width, current.height)
            self._has_capture = False
            self._capture_at = None
            pyautogui.click(x=mapped_x, y=mapped_y)
            time.sleep(0.4)
            if whatsapp:
                self._require_window("WhatsApp")

        previous_clipboard = None
        try:
            previous_clipboard = pyperclip.paste()
        except Exception:
            pass
        try:
            if whatsapp:
                return self._paste_verified(pyautogui, pyperclip, text)
            pyperclip.copy(text)
            time.sleep(0.1)
            pyautogui.hotkey("ctrl", "v")
            # Some apps read the clipboard late; do not restore it too early.
            time.sleep(0.8)
            return "Paste sent but NOT verified. Check the screenshot shows the text before saying it was typed."
        finally:
            if previous_clipboard is not None:
                try:
                    pyperclip.copy(previous_clipboard)
                except Exception:
                    pass

    @staticmethod
    def _select_field(pyautogui) -> None:
        """Select what is in the focused box. Unlike ctrl+a, it does not grab the whole app."""
        pyautogui.hotkey("ctrl", "end")
        pyautogui.hotkey("ctrl", "shift", "home")

    def _read_field(self, pyautogui, pyperclip) -> str:
        marker = "jarvis-not-copied"
        pyperclip.copy(marker)
        self._select_field(pyautogui)
        pyautogui.hotkey("ctrl", "c")
        time.sleep(0.3)
        value = pyperclip.paste()
        pyautogui.hotkey("ctrl", "end")  # drop the selection, cursor at the end
        return "" if value == marker else value.replace("\r\n", "\n").strip()

    def _paste_verified(self, pyautogui, pyperclip, text: str) -> str:
        """Replace the focused box with text and read it back."""
        self._select_field(pyautogui)
        pyperclip.copy(text)
        time.sleep(0.1)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.8)
        if self._read_field(pyautogui, pyperclip) != text.replace("\r\n", "\n").strip():
            raise ScreenControlError(
                "The WhatsApp box does NOT contain exactly this text, so the click missed the box. "
                "Look at a new screenshot and aim at the box, or use whatsapp_search to find a chat."
            )
        return "Verified: the text is in the WhatsApp box. It has not been sent."

    def whatsapp_search(self, name: str) -> str:
        """Type a contact name into the chat-list search using the keyboard, no aiming needed."""
        name = " ".join(str(name).split())
        if not name or len(name) > 100:
            raise ValueError("Say which contact to look for.")
        pyautogui, _, _, pyperclip = self._desktop_modules()
        self._require_window("WhatsApp")
        previous = None
        try:
            previous = pyperclip.paste()
        except Exception:
            pass
        try:
            # WhatsApp search is a custom UI field; clipboard read-back can select
            # the wrong control. Enter the query once, then verify the result list
            # from the fresh screenshot before opening a chat.
            pyautogui.hotkey("ctrl", "f")
            time.sleep(0.45)
            pyperclip.copy(name)
            self._select_field(pyautogui)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.9)
        finally:
            if previous is not None:
                pyperclip.copy(previous)
        return f"Entered {name!r} in WhatsApp search. Inspect the screenshot and click only the exact matching chat."

    def window_control(self, action: str, app: str | None = None) -> str:
        """Minimize, maximize, restore or close a window without aiming at its buttons."""
        action = str(action).strip().lower()
        if action == "show_desktop":
            pyautogui, _, _, _ = self._desktop_modules()
            pyautogui.hotkey("win", "d")
            return "Showed the desktop."
        if action not in {"minimize", "maximize", "restore", "close"}:
            raise ValueError("Use minimize, maximize, restore, close or show_desktop.")
        if app and action == "close":
            return self.close_app(app)
        pyautogui, _, _, _ = self._desktop_modules()
        if app:
            # Act on the window directly: Windows often refuses to give a background
            # program the focus, and these actions do not need it.
            windows = self._windows_of(pyautogui, app)
            for window in windows:
                getattr(window, action)()
            return f"Sent {action} to {len(windows)} {app} window(s)."
        window = pyautogui.getActiveWindow()
        if window is None:
            raise ScreenControlError("No window is in front.")
        title = window.title
        if action == "close" and (title.strip().lower() == "jarvis" or self._matches(title, TERMINAL_WINDOWS)):
            raise ScreenControlError("Not closed: that is the terminal or JARVIS itself.")
        getattr(window, action)()
        return f"Sent {action} to the window {title!r}."

    def _windows_of(self, pyautogui, app: str) -> list:
        """One application's open windows, matched by title."""
        name = " ".join(str(app).lower().split())
        wanted = WINDOW_TITLES.get(name, name).lower()
        found, titles = [], []
        for window in pyautogui.getWindowsWithTitle(""):
            title = re.sub(r"^\(\d+\)\s*", "", window.title.replace("\u200b", "")).strip()
            if title:
                titles.append(title)
                if len(wanted) >= 3 and wanted in title.lower() and not self._matches(title, TERMINAL_WINDOWS):
                    found.append(window)
        if not found:
            raise ScreenControlError(f"No open {app} window. Open windows: {'; '.join(titles[:12]) or 'none'}")
        # "report - Notepad" is Notepad; a page that merely mentions it is not.
        own = [w for w in found if w.title.replace("\u200b", "").strip().lower().endswith(wanted)]
        return own or found

    def _scroll_point(self, pyautogui, pane: str | None) -> tuple[int, int]:
        """A point inside the front window: its main area, or its left-hand list."""
        screen = pyautogui.size()
        across = 0.18 if str(pane or "").strip().lower() == "list" else (0.65 if pane else 0.5)
        try:
            window = pyautogui.getActiveWindow()
            left, top, width, height = window.left, window.top, window.width, window.height
        except Exception:
            left = None
        if not isinstance(left, int) or width < 200 or height < 200:
            left, top, width, height = 0, 0, screen.width, screen.height
        x = max(1, min(screen.width - 2, left + int(width * across)))
        y = max(1, min(screen.height - 2, top + height // 2))
        return x, y

    def close_app(self, app: str) -> str:
        """Close one application's windows, never a terminal or JARVIS itself."""
        name = " ".join(str(app).lower().split())
        wanted = WINDOW_TITLES.get(name, name)
        wanted = "microsoft edge" if wanted == "Edge" else wanted.lower()
        if len(wanted) < 3 or wanted == "jarvis" or self._matches(wanted, TERMINAL_WINDOWS):
            raise ScreenControlError("Terminals and JARVIS itself are not closed by voice.")

        def clean(title: str) -> str:
            return re.sub(r"^\(\d+\)\s*", "", title.replace("\u200b", "")).strip().lower()

        pyautogui, _, _, _ = self._desktop_modules()
        closed = 0
        for window in pyautogui.getWindowsWithTitle(""):
            title = clean(window.title)
            if (title == wanted or title.endswith(f" - {wanted}")) and not self._matches(title, TERMINAL_WINDOWS):
                window.close()
                closed += 1
        if not closed:
            raise ScreenControlError(f"No open {name} window was found.")
        return f"Asked {closed} {name} window(s) to close."

    def send_whatsapp_message(self, message: str, x: int, y: int) -> str:
        """Send the draft in the WhatsApp box, only if it is exactly the approved text."""
        expected = str(message).replace("\r\n", "\n").strip()
        if not expected:
            raise ValueError("Message must not be empty.")
        self._confirm_consequential("send_whatsapp_message", {"message": expected})
        pyautogui, _, _, pyperclip = self._desktop_modules()
        self._require_window("WhatsApp")
        current = pyautogui.size()
        mapped_x, mapped_y = self._map_coordinates(x, y, current.width, current.height)
        self._has_capture = False
        self._capture_at = None

        previous = None
        try:
            previous = pyperclip.paste()
        except Exception:
            pass
        try:
            pyautogui.click(x=mapped_x, y=mapped_y)
            time.sleep(0.4)
            self._require_window("WhatsApp")
            if self._read_field(pyautogui, pyperclip) != expected:
                raise ScreenControlError("Not sent: the box does not contain the approved message.")
            pyautogui.press("enter")
            time.sleep(0.8)
            if self._read_field(pyautogui, pyperclip) == expected:
                raise ScreenControlError("Not sent: the message is still in the box after Enter.")
            return "Sent: the message left the WhatsApp box. Check the screenshot shows it in the chat."
        finally:
            if previous is not None:
                pyperclip.copy(previous)

    def press_key(self, key: str, intent: str = "submit") -> None:
        """Press an allowlisted key.

        Enter needs approval unless it is only for searching or navigating and the
        focused window is known and cannot send, pay or execute.
        """
        allowed = {
            "enter", "tab", "esc", "escape", "space", "backspace", "delete",
            "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
            "playpause", "nexttrack", "prevtrack", "volumeup", "volumedown", "volumemute",
        }
        normalized = " ".join(str(key).strip().lower().replace("_", " ").replace("-", " ").split())

        # Natural-language browser navigation aliases are shortcuts, not single keys.
        # Route them through the existing shortcut allowlist rather than weakening it.
        browser_navigation = {
            "browser back": ("alt", "left"),
            "go back": ("alt", "left"),
            "back": ("alt", "left"),
            "browser forward": ("alt", "right"),
            "go forward": ("alt", "right"),
            "forward": ("alt", "right"),
            "browser refresh": ("ctrl", "r"),
            "refresh browser": ("ctrl", "r"),
            "reload browser": ("ctrl", "r"),
        }
        shortcut = browser_navigation.get(normalized)
        if shortcut:
            title = self.foreground_window_title()
            if title and not self._matches(title, ("chrome", "edge", "firefox", "browser")):
                raise ScreenControlError(
                    f"Browser navigation was requested, but the focused window is {title!r}. "
                    "Bring the browser forward and retry."
                )
            self.hotkey(shortcut)
            return
        if normalized not in allowed:
            raise ValueError("That key is not in the JARVIS single-key allowlist.")
        if normalized == "enter":
            title = self.foreground_window_title()
            harmless = (
                str(intent).lower() in {"search", "navigate"}
                and bool(title)
                and not self._matches(title, SENSITIVE_WINDOWS)
            )
            if not harmless:
                self._confirm_consequential("press_enter", {"window": title, "may_submit_or_send": True})
        if normalized == "delete":
            title = self.foreground_window_title()
            if "explorer" in title.lower():
                self._confirm_consequential("delete_files", {"window": title})
        pyautogui, _, _, _ = self._desktop_modules()
        pyautogui.press(normalized)

    def hotkey(self, keys: Iterable[str]) -> None:
        """Send a keyboard shortcut; ones that send, delete or run text need approval."""
        normalized = tuple(str(key).strip().lower() for key in keys)
        allowed = {
            "ctrl", "alt", "shift", "win", "tab", "esc", "escape", "enter", "space",
            "delete", "backspace", "up", "down", "left", "right", "home", "end",
            "pageup", "pagedown", "+", "-",
            *"abcdefghijklmnopqrstuvwxyz0123456789", *(f"f{n}" for n in range(1, 13)),
        }
        if not 1 <= len(normalized) <= 3 or any(key not in allowed for key in normalized):
            raise ValueError("That is not a supported keyboard shortcut.")
        pressed = set(normalized)
        if {"ctrl", "alt", "delete"} <= pressed or pressed & {"win"} and pressed & {"r", "x"}:
            raise ValueError("Secure and command-running key combinations are blocked.")
        title = self.foreground_window_title()
        in_terminal = self._matches(title, TERMINAL_WINDOWS)
        if {"alt", "f4"} <= pressed:
            raise ValueError("Alt+F4 closes whatever is in front. Use close_app with the app name.")
        closes = "ctrl" in pressed and pressed & {"w", "f4"}
        if closes and (in_terminal or title.strip().lower() == "jarvis"):
            raise ValueError("That would close the terminal or JARVIS. Use close_app with the app name.")
        risky = (
            "enter" in pressed
            or {"shift", "delete"} <= pressed
            or ("delete" in pressed and "explorer" in title.lower())
            or (in_terminal and (pressed & {"v"} or {"ctrl", "c"} <= pressed))
        )
        if risky:
            self._confirm_consequential("press_shortcut", {"keys": list(normalized), "window": title})
        pyautogui, _, _, _ = self._desktop_modules()
        pyautogui.hotkey(*normalized)

    @staticmethod
    def _focus_window(title: str) -> bool:
        """Bring an already open window forward; True only if it really came forward."""
        if os.name != "nt":
            return False
        try:
            import ctypes
            import pyautogui
            user32 = ctypes.windll.user32
            windows = pyautogui.getWindowsWithTitle(title)
        except Exception:
            return False
        for window in windows:
            try:
                if window.isMinimized:
                    window.restore()
                # Windows ignores focus requests from background programs unless
                # a key is down, so hold Alt while asking.
                user32.keybd_event(0x12, 0, 0, 0)
                try:
                    user32.SetForegroundWindow(window._hWnd)
                finally:
                    user32.keybd_event(0x12, 0, 2, 0)
                time.sleep(0.2)
                if title.lower() not in ScreenController.foreground_window_title().lower():
                    window.minimize()
                    window.restore()
                    time.sleep(0.3)
                if title.lower() not in ScreenController.foreground_window_title().lower():
                    user32.SwitchToThisWindow(window._hWnd, True)
                    time.sleep(0.3)
                if title.lower() in ScreenController.foreground_window_title().lower():
                    return True
            except Exception:
                continue
        return False

    def show_browser(self) -> None:
        """A new tab is no use behind other windows, so bring the browser forward."""
        if os.name != "nt":
            return
        time.sleep(1.0)
        if not self._matches(self.foreground_window_title(), ("chrome", "edge", "firefox")):
            self._focus_window("Google Chrome")

    def play_url(self, url: str) -> bool:
        """Show a video in the YouTube tab already open, else in a new tab."""
        self._focus_window("YouTube")
        title = self.foreground_window_title()
        if "youtube" not in title.lower() or not self._matches(title, ("chrome", "edge")):
            opened = browser.open_tab(url)
            self.show_browser()
            return opened
        pyautogui, _, _, pyperclip = self._desktop_modules()
        previous = None
        try:
            previous = pyperclip.paste()
        except Exception:
            pass
        try:
            pyperclip.copy(url)
            pyautogui.hotkey("ctrl", "l")
            time.sleep(0.2)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.3)
            pyautogui.press("enter")
            time.sleep(0.3)
        finally:
            if previous is not None:
                pyperclip.copy(previous)
        return True

    def open_app(self, app: str) -> str:
        """Open a common application directly, or any other one from the Start menu."""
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
        if name in WINDOW_TITLES and self._focus_window(WINDOW_TITLES[name]):
            return f"Switched to the open {name} window."
        if name == "whatsapp":
            if os.name != "nt" or not webbrowser.open("whatsapp://", new=1):
                raise ScreenControlError("WhatsApp could not be opened through its registered Windows app link.")
            return "Opened WhatsApp."
        if name == "youtube":
            if not browser.open_tab("https://www.youtube.com"):
                raise ScreenControlError("Windows could not open YouTube.")
            return "Opened YouTube in a new tab."
        executable = commands.get(name)
        if not executable:
            try:
                return app_launcher.launch(name)
            except (ValueError, FileNotFoundError):
                # Treat an unavailable app name as a web destination, like a person
                # would: prefer a known official site, otherwise search the web.
                websites = {
                    "instagram": "https://www.instagram.com/",
                    "facebook": "https://www.facebook.com/",
                    "gmail": "https://mail.google.com/",
                    "google": "https://www.google.com/",
                    "youtube": "https://www.youtube.com/",
                    "linkedin": "https://www.linkedin.com/",
                    "x": "https://x.com/",
                    "twitter": "https://x.com/",
                    "chatgpt": "https://chatgpt.com/",
                    "whatsapp": "https://web.whatsapp.com/",
                    "reddit": "https://www.reddit.com/",
                    "github": "https://github.com/",
                    "outlook": "https://outlook.live.com/mail/",
                    "spotify": "https://open.spotify.com/",
                    "netflix": "https://www.netflix.com/",
                }
                destination = websites.get(name)
                if destination:
                    if not browser.open_tab(destination):
                        raise ScreenControlError(f"Could not open the website for {app}.")
                    self.show_browser()
                    return f"{app} is not installed; opened its website in the browser. Check the page and sign in if needed."
                search_url = "https://www.google.com/search?q=" + quote_plus(str(app).strip())
                if not browser.open_tab(search_url):
                    raise ScreenControlError(f"{app} was not found as an installed app and the browser could not be opened.")
                self.show_browser()
                return f"{app} was not found as an installed app; searched for it in the browser. Inspect the results and choose the official site."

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

    def search_web(self, query: str) -> str:
        """Search the web for a spoken query without guessing a website domain."""
        value = " ".join(str(query).split())
        if not value or len(value) > 500 or any(ord(ch) < 32 for ch in value):
            raise ValueError("Search query must contain 1 to 500 printable characters.")
        target = "https://www.google.com/search?q=" + quote_plus(value)
        if not browser.open_tab(target):
            raise ScreenControlError("The browser could not open the search results.")
        self.show_browser()
        return f"Searching the web for {value!r}."

    def open_url(self, url: str) -> str:
        """Open a normal web URL; reject executable and non-web URI schemes."""
        value = str(url).strip()
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Only complete HTTP or HTTPS URLs without embedded credentials can be opened.")
        if len(value) > 2048 or any(ord(ch) < 32 for ch in value):
            raise ValueError("URL is invalid or too long.")
        if not browser.open_tab(value):
            raise ScreenControlError("Windows could not open the requested URL.")
        self.show_browser()
        return f"Opened {parsed.hostname}."

    def scroll(self, direction: str, amount: int = 5, x: int | None = None,
               y: int | None = None, speed: str = "normal",
               app: str | None = None, pane: str | None = None) -> None:
        """Scroll once using a bounded slow, normal or fast wheel movement."""
        normalized = str(direction).strip().lower()
        if normalized not in {"up", "down"}:
            raise ValueError("Scroll direction must be up or down.")
        pace = str(speed or "normal").strip().lower()
        if pace not in {"slow", "normal", "fast"}:
            raise ValueError("Scroll speed must be slow, normal or fast.")
        requested = max(1, min(int(amount), 30))
        if pace == "slow":
            requested = min(requested, 3)
        elif pace == "normal":
            requested = min(requested, 8)
        else:
            requested = max(16, requested)
        # Windows counts a wheel notch as 120; without this nothing visibly moves.
        notch = 120 if os.name == "nt" else 1
        clicks = requested * notch * (1 if normalized == "up" else -1)
        pyautogui, _, _, _ = self._desktop_modules()
        current = pyautogui.size()
        if app:
            wanted = WINDOW_TITLES.get(" ".join(app.lower().split()), app)
            if not self._focus_window(wanted):
                raise ScreenControlError(f"Not scrolled: {app} could not be brought to the front.")
        if x is None and y is None:
            # The wheel goes to whatever is under the mouse, so aim inside the front window.
            point_x, point_y = self._scroll_point(pyautogui, pane)
            pyautogui.scroll(clicks, x=point_x, y=point_y)
            return
        if x is None or y is None:
            raise ValueError("Both x and y coordinates are required together.")
        mapped_x, mapped_y = self._map_coordinates(x, y, current.width, current.height)
        self._has_capture = False
        self._capture_at = None
        pyautogui.scroll(clicks, x=mapped_x, y=mapped_y)
