"""Closing hits only the named app; WhatsApp typing never selects the whole screen."""
import unittest
from unittest import mock

from screen_control import ScreenController, ScreenControlError


class Window:
    def __init__(self, title):
        self.title, self.closed = title, False

    def close(self):
        self.closed = True


def controller(desktop, title="WhatsApp"):
    result = ScreenController()
    result._desktop_modules = lambda: (desktop, None, None, desktop)
    result.foreground_window_title = lambda: title
    return result


class CloseAndSearchTests(unittest.TestCase):
    def test_closes_only_the_named_app(self):
        windows = [Window("(2) WhatsApp"), Window("Windows PowerShell"), Window("JARVIS"),
                   Window("WhatsApp - Google Search - Google Chrome")]
        desktop = mock.MagicMock()
        desktop.getWindowsWithTitle.return_value = windows
        controller(desktop).close_app("whatsapp")
        self.assertEqual([w.closed for w in windows], [True, False, False, False])

    def test_refuses_terminals_and_blind_close_shortcuts(self):
        for name in ("powershell", "terminal", "jarvis"):
            with self.assertRaises(ScreenControlError):
                controller(mock.MagicMock()).close_app(name)
        desktop = mock.MagicMock()
        for keys, title in ((["alt", "f4"], "WhatsApp"), (["ctrl", "w"], "Windows PowerShell")):
            with self.assertRaises(ValueError):
                controller(desktop, title).hotkey(keys)
        desktop.hotkey.assert_not_called()

    def test_search_uses_the_keyboard_and_never_select_all(self):
        desktop = mock.MagicMock()
        desktop.paste.return_value = "Sultan"
        controller(desktop).whatsapp_search("Sultan")
        desktop.hotkey.assert_any_call("ctrl", "f")
        self.assertNotIn(mock.call("ctrl", "a"), desktop.hotkey.call_args_list)
        desktop.click.assert_not_called()


class WindowControlTests(unittest.TestCase):
    def test_minimizes_but_never_closes_the_terminal(self):
        desktop = mock.MagicMock()
        desktop.getActiveWindow.return_value.title = "Windows PowerShell"
        screen = controller(desktop, "Windows PowerShell")
        screen.window_control("minimize")
        desktop.getActiveWindow.return_value.minimize.assert_called_once()
        with self.assertRaises(ScreenControlError):
            screen.window_control("close")
        with self.assertRaises(ScreenControlError):
            screen.click(981, 23)
        desktop.getActiveWindow.return_value.close.assert_not_called()
        desktop.click.assert_not_called()


if __name__ == "__main__":
    unittest.main()
