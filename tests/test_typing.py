"""Typing must never be reported as done unless the text arrived."""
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
            self.box += self.clip
        elif keys == ("ctrl", "a"):
            self.selected = True
        elif keys == ("ctrl", "c") and self.selected:
            self.clip = self.box

    def press(self, key): pass
    def click(self, **kwargs): pass
    def size(self): return type("Size", (), {"width": 1920, "height": 1080})()
    def copy(self, value): self.clip = value
    def paste(self): return self.clip


def controller_for(desktop, title="WhatsApp"):
    controller = ScreenController()
    controller._has_capture = True
    controller._desktop_modules = lambda: (desktop, None, None, desktop)
    controller.foreground_window_title = lambda: title
    controller._focus_window = lambda name: False
    return controller


class TypingTests(unittest.TestCase):
    def test_reports_verified_only_when_text_is_in_the_box(self):
        desktop = FakeDesktop(box_focused=True)
        result = controller_for(desktop).type_text("ഹായ് Rahul", "WhatsApp", 500, 950)
        self.assertIn("Verified", result)
        self.assertEqual(desktop.box, "ഹായ് Rahul")
        self.assertEqual(desktop.clip, "old")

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
