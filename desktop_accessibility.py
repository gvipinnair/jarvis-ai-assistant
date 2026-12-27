"""Fail-closed optional Windows UI Automation for named desktop controls."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib, json, os, re
from typing import Any

from screen_control import TERMINAL_WINDOWS

EDITABLE_TYPES = {"Edit", "Document", "ComboBox"}
# Field names that hold secrets even when the app does not mark them as password boxes.
SECRET_FIELD_NAME = re.compile(
    r"pass(word|code|phrase)|\bpin\b|\bcvv\b|\bcvc\b|security code|verification code|one[- ]time|\botp\b|card number",
    re.I,
)
# pywinauto's send-keys syntax treats these characters as commands, not text.
_KEY_SYNTAX = set("{}()+^%~")


class AccessibilityError(RuntimeError):
    """UI Automation could not safely complete an operation."""


def escape_keys(text: str) -> str:
    """Make ``text`` type literally with pywinauto's ``type_keys``.

    Without this, text such as ``{ENTER}`` or ``~`` presses Enter, ``%{F4}`` presses
    Alt+F4 and an unbalanced ``(`` raises an error. Typing must never press keys.
    """
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError("Text must not contain tabs, new lines or other control characters.")
    return "".join("{" + ch + "}" if ch in _KEY_SYNTAX else ch for ch in text)

@dataclass(frozen=True)
class ElementSnapshot:
    snapshot_id: str
    window_title: str
    elements: tuple[dict[str, Any], ...]

class WindowsAccessibility:
    """Observe and operate named controls; IDs expire after every action."""
    def __init__(self, backend=None, max_elements=250, approval_callback=None):
        self._backend, self.max_elements, self._snapshot = backend, max(1, min(int(max_elements), 500)), None
        self._approval_callback = approval_callback

    def _desktop(self):
        if os.name != "nt" and self._backend is None:
            raise AccessibilityError("Windows UI Automation is available only on Windows.")
        if self._backend is not None: return self._backend
        try:
            from pywinauto import Desktop
            return Desktop(backend="uia")
        except ImportError as exc:
            raise AccessibilityError("Install requirements.txt to enable Windows accessibility.") from exc

    @staticmethod
    def _rect(control):
        r=control.rectangle()
        return {"left":int(r.left),"top":int(r.top),"right":int(r.right),"bottom":int(r.bottom)}

    @staticmethod
    def _password(control, info):
        """True for password fields; editable fields whose state is unknown count as passwords.

        pywinauto has no ``is_password`` attribute, so the real answer comes from the UI
        Automation element itself. Without this check the password block never triggered.
        """
        flag = getattr(info, "is_password", None)  # test doubles and other backends
        if flag is None:
            try:
                flag = bool(info.element.CurrentIsPassword)
            except AttributeError:
                flag = False
            except Exception:
                return True  # UI Automation could not answer: fail closed
        if flag:
            return True
        kind = str(getattr(info, "control_type", "") or "")
        return kind in EDITABLE_TYPES and bool(SECRET_FIELD_NAME.search(str(getattr(info, "name", "") or "")))

    @staticmethod
    def _id(title, info):
        raw=title+"|"+repr(tuple(getattr(info,"runtime_id",()) or ()))+"|"+str(info.name or "").strip()+"|"+str(info.control_type or "")
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def observe(self):
        try:
            win=self._desktop().get_active()
            if win is None or not win.is_visible(): raise AccessibilityError("No visible foreground window.")
            title=str(win.window_text() or "")[:300]; items=[]
            for ctl in win.descendants():
                if len(items)>=self.max_elements: break
                try:
                    info=ctl.element_info; name=str(info.name or "").strip(); kind=str(info.control_type or "")
                    if not name and kind not in {"Edit","Document","ComboBox"}: continue
                    rect=self._rect(ctl)
                    if rect["right"]<=rect["left"] or rect["bottom"]<=rect["top"]: continue
                    items.append({"id":self._id(title,info),"name":name[:200],"type":kind[:60],
                                  "enabled":bool(info.enabled),"visible":bool(info.visible),
                                  "password":self._password(ctl,info),"rect":rect})
                except Exception: continue
            token=hashlib.sha256(json.dumps([title,items],sort_keys=True).encode()).hexdigest()[:20]
            self._snapshot=ElementSnapshot(token,title,tuple(items)); return self._snapshot
        except AccessibilityError: raise
        except Exception as exc: raise AccessibilityError(f"Could not inspect foreground window: {type(exc).__name__}: {exc}") from exc

    def _resolve(self, element_id):
        snap=self._snapshot
        if snap is None: raise AccessibilityError("Observe the foreground window before acting.")
        item=next((x for x in snap.elements if x["id"]==str(element_id)),None)
        if item is None: raise AccessibilityError("Control ID is stale or unknown. Observe again.")
        try:
            win=self._desktop().get_active()
            if win is None or str(win.window_text() or "")[:300]!=snap.window_title:
                raise AccessibilityError("Foreground window changed. Observe again.")
            for ctl in win.descendants():
                info=ctl.element_info
                if self._id(snap.window_title,info)==item["id"]:
                    if self._rect(ctl)!=item["rect"] or not info.visible or not info.enabled:
                        raise AccessibilityError("Control moved or changed state. Observe again.")
                    if self._password(ctl,info): raise AccessibilityError("Password fields are blocked.")
                    return ctl,item
        except AccessibilityError: raise
        except Exception as exc: raise AccessibilityError(f"Could not revalidate control: {type(exc).__name__}: {exc}") from exc
        raise AccessibilityError("Control no longer exists. Observe again.")

    def list_controls(self):
        s=self.observe()
        return {"snapshot_id":s.snapshot_id,"window":s.window_title,"elements":list(s.elements)}

    def click(self, element_id):
        ctl,item=self._resolve(element_id)
        import re
        risky = re.search(r"\b(send|submit|delete|remove|purchase|buy|pay|checkout|transfer|publish|post|confirm)\b", item["name"], re.I)
        if risky:
            if self._approval_callback is None or self._approval_callback(
                "click_consequential_control", {"control": item["name"], "window": self._snapshot.window_title}
            ) is not True:
                raise PermissionError(f"Explicit approval is required to activate {item['name']!r}.")
        try: ctl.click_input()
        except Exception as exc: raise AccessibilityError(f"Click failed: {type(exc).__name__}: {exc}") from exc
        self._snapshot=None
        return f"Clicked {item['name'] or item['type']!r}; observe again to verify the result."

    def type_text(self, element_id, text):
        if not isinstance(text,str) or not text or len(text)>4000: raise ValueError("Text must contain 1–4000 characters.")
        keys=escape_keys(text)
        ctl,item=self._resolve(element_id)
        if item["type"] not in EDITABLE_TYPES: raise AccessibilityError("Only verified editable controls accept text.")
        window=self._snapshot.window_title
        if any(re.search(rf"\b{re.escape(word)}\b",window.lower()) for word in TERMINAL_WINDOWS):
            # Same rule as screen_control: text typed into a terminal waits for approval first.
            if self._approval_callback is None or self._approval_callback(
                "type_in_terminal", {"window": window, "text": text}
            ) is not True:
                raise PermissionError("Explicit approval is required to type into a terminal.")
        try: ctl.set_focus(); ctl.type_keys(keys,with_spaces=True,set_foreground=False)
        except Exception as exc: raise AccessibilityError(f"Typing failed: {type(exc).__name__}: {exc}") from exc
        self._snapshot=None
        return f"Typed into {item['name'] or 'selected field'}; observe again before claiming success."
