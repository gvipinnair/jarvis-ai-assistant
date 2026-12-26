"""Buttons, boxes and links of the front window, read from Windows UI Automation.

Aiming at a listed control is far more reliable than guessing pixels in a screenshot.
"""
from __future__ import annotations

import os
import time

INTERACTIVE = {
    "ButtonControl", "EditControl", "HyperlinkControl", "ListItemControl", "MenuItemControl",
    "CheckBoxControl", "TabItemControl", "ComboBoxControl", "RadioButtonControl", "TreeItemControl",
}


def front_window_elements(limit: int = 90, seconds: float = 3.0) -> list[dict]:
    """name, kind, screen rectangle and password flag; empty when unavailable."""
    if os.name != "nt":
        return []
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            window = auto.GetForegroundControl()
            deadline = time.monotonic() + seconds
            found: list[dict] = []
            stack = [(window, 0)]
            while stack and len(found) < limit and time.monotonic() < deadline:
                control, depth = stack.pop()
                try:
                    kind = control.ControlTypeName
                    if kind in INTERACTIVE and not control.IsOffscreen:
                        box = control.BoundingRectangle
                        name = (control.Name or "").strip()
                        if box.width() > 2 and box.height() > 2 and (name or kind == "EditControl"):
                            found.append({
                                "name": name[:80], "kind": kind.removesuffix("Control"),
                                "rect": (box.left, box.top, box.right, box.bottom),
                                "password": kind == "EditControl" and bool(control.IsPassword),
                            })
                    if depth < 30:
                        stack.extend((child, depth + 1) for child in reversed(control.GetChildren()))
                except Exception:
                    continue
            return found
    except Exception as exc:
        print(f"[JARVIS] Could not list on-screen controls: {type(exc).__name__}: {exc}")
        return []
