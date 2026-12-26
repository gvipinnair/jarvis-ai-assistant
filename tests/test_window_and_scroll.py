import unittest
from unittest import mock

from screen_control import ScreenControlError, ScreenController


def window(title, left=0, top=0, width=1000, height=800):
    item = mock.MagicMock(left=left, top=top, width=width, height=height)
    item.title = title
    return item


def controller(desktop):
    result = ScreenController()
    result._desktop_modules = lambda: (desktop, None, None, None)
    return result


class WindowAndScrollTests(unittest.TestCase):
    def test_minimize_named_app_needs_no_focus(self):
        chrome, shell = window("News - Google Chrome"), window("Google Chrome - PowerShell")
        desktop = mock.MagicMock()
        desktop.getWindowsWithTitle.return_value = [chrome, shell]
        with mock.patch.object(ScreenController, "_focus_window", return_value=False):
            controller(desktop).window_control("minimize", "Chrome")
        chrome.minimize.assert_called_once_with()
        shell.minimize.assert_not_called()

    def test_missing_app_lists_what_is_open(self):
        desktop = mock.MagicMock()
        desktop.getWindowsWithTitle.return_value = [window("Untitled - Notepad")]
        with self.assertRaisesRegex(ScreenControlError, "Untitled - Notepad"):
            controller(desktop).window_control("minimize", "Chrome")

    def test_show_desktop(self):
        desktop = mock.MagicMock()
        controller(desktop).window_control("show_desktop")
        desktop.hotkey.assert_called_once_with("win", "d")

    def test_scroll_aims_inside_the_front_window(self):
        desktop = mock.MagicMock()
        desktop.size.return_value = mock.Mock(width=1920, height=1080)
        desktop.getActiveWindow.return_value = window("WhatsApp", left=900, top=100, width=1000, height=800)
        screen = controller(desktop)
        screen.scroll("down", pane="list")
        self.assertEqual(desktop.scroll.call_args.kwargs, {"x": 1080, "y": 500})
        screen.scroll("down", pane="main")
        self.assertEqual(desktop.scroll.call_args.kwargs, {"x": 1550, "y": 500})


if __name__ == "__main__":
    unittest.main()
