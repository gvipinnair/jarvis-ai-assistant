"""Typing must never be reported as done unless the text arrived."""
import time
import unittest

from screen_control import ScreenController, ScreenControlError


class FakeDesktop:
    """A clipboard plus one input box that may or may not have focus."""

    def __init__(self, box_focused):
        self.box_focused, self.clip, self.box, self.selected = box_focused, "old", "", False

    def hotkey(self, *keys):
        if not self.box_focused:
            return
        if keys == ("ctrl", "v"):
            self.box = self.clip if self.selected else self.box + self.clip
            self.selected = False
        elif keys == ("ctrl", "shift", "home"):
            self.selected = True
        elif keys == ("ctrl", "c") and self.selected:
            self.clip = self.box

    def press(self, key):
        if key == "enter" and self.box_focused:
            self.sent, self.box = self.box, ""
        self.selected = False
    def click(self, **kwargs): pass
    def size(self): return type("Size", (), {"width": 1920, "height": 1080})()
    def copy(self, value): self.clip = value
    def paste(self): return self.clip


def controller_for(desktop, title="WhatsApp"):
    controller = ScreenController()
    controller._has_capture = True
    controller._capture_at = time.monotonic()
    controller._desktop_modules = lambda: (desktop, None, None, desktop)
    controller.foreground_window_title = lambda: title
    controller._focus_window = lambda name: False
    return controller


class TypingTests(unittest.TestCase):
    def test_reports_verified_only_when_text_is_in_the_box(self):
        desktop = FakeDesktop(box_focused=True)
        result = controller_for(desktop).type_text("Hi Rahul", "WhatsApp", 500, 950)
        self.assertIn("Verified", result)
        self.assertEqual(desktop.box, "Hi Rahul")
        self.assertEqual(desktop.clip, "old")

    def test_longer_retry_replaces_the_draft(self):
        desktop = FakeDesktop(box_focused=True)
        controller = controller_for(desktop)
        controller.type_text("Hi br", "WhatsApp", 500, 950)
        controller._has_capture = True
        controller._capture_at = time.monotonic()
        controller.type_text("Hi brother, naan anupuren", "WhatsApp", 500, 950)
        self.assertEqual(desktop.box, "Hi brother, naan anupuren")

    def test_native_script_needs_an_explicit_request(self):
        desktop = FakeDesktop(box_focused=True)
        controller = controller_for(desktop)
        for text in ("நான் அனுப்புறேன்", "ഞാൻ വരാം"):
            with self.assertRaises(ValueError):
                controller.type_text(text, "WhatsApp", 500, 950)
        self.assertEqual(desktop.box, "")
        controller.type_text("நான்", "WhatsApp", 500, 950, native_script=True)
        self.assertEqual(desktop.box, "நான்")

    def test_sends_only_the_approved_draft(self):
        desktop = FakeDesktop(box_focused=True)
        controller = controller_for(desktop)
        controller._approval_callback = lambda action, details: True
        controller.type_text("naan nalaiku varen", "WhatsApp", 500, 950)
        controller._has_capture = True
        controller._capture_at = time.monotonic()
        with self.assertRaises(ScreenControlError):
            controller.send_whatsapp_message("something else", 500, 950)
        self.assertEqual(desktop.box, "naan nalaiku varen")
        controller._has_capture = True
        controller._capture_at = time.monotonic()
        self.assertIn("Sent", controller.send_whatsapp_message("naan nalaiku varen", 500, 950))
        self.assertEqual(desktop.sent, "naan nalaiku varen")

    def test_no_ctrl_c_when_the_click_leaves_whatsapp(self):
        desktop = FakeDesktop(box_focused=True)
        pressed = []
        desktop.hotkey = lambda *keys: pressed.append(keys)
        controller = controller_for(desktop)
        titles = iter(["WhatsApp", "WhatsApp"])
        controller.foreground_window_title = lambda: next(titles, "Windows PowerShell")
        with self.assertRaises(ScreenControlError):
            controller.type_text("hello", "WhatsApp", 500, 950)
        self.assertEqual(pressed, [])

    def test_risky_shortcuts_need_approval(self):
        controller = controller_for(FakeDesktop(box_focused=True), title="Documents - File Explorer")
        controller._approval_callback = lambda action, details: False
        for keys in (["shift", "delete"], ["delete"], ["ctrl", "enter"]):
            with self.assertRaises(PermissionError):
                controller.hotkey(keys)
        with self.assertRaises(ValueError):
            controller.hotkey(["win", "r"])

    def test_fails_when_nothing_arrives(self):
        with self.assertRaises(ScreenControlError):
            controller_for(FakeDesktop(box_focused=False)).type_text("hello", "WhatsApp", 500, 950)

    def test_types_nothing_into_the_wrong_window(self):
        desktop = FakeDesktop(box_focused=True)
        with self.assertRaises(ScreenControlError):
            controller_for(desktop, title="Notepad").type_text("hello", "WhatsApp", 500, 950)
        self.assertEqual(desktop.box, "")


if __name__ == "__main__":
    unittest.main()
