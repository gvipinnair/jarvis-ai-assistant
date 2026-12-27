"""Links open as Chrome tabs; a new song reuses the YouTube tab."""
import unittest
from unittest import mock

import browser
from screen_control import ScreenController


class BrowserTests(unittest.TestCase):
    def test_uses_chrome_when_installed(self):
        with mock.patch.object(browser, "find_chrome", return_value="chrome.exe"), \
                mock.patch.object(browser.subprocess, "Popen") as popen:
            self.assertTrue(browser.open_tab("https://www.youtube.com"))
        self.assertEqual(popen.call_args[0][0], ["chrome.exe", "https://www.youtube.com"])

    def test_falls_back_to_default_browser(self):
        with mock.patch.object(browser, "find_chrome", return_value=None), \
                mock.patch.object(browser.webbrowser, "open", return_value=True) as opened:
            self.assertTrue(browser.open_tab("https://example.com"))
        opened.assert_called_once()

    def test_missing_instagram_app_opens_official_website(self):
        controller = ScreenController()
        with mock.patch("app_launcher.launch", side_effect=ValueError("not installed")), \
                mock.patch.object(browser, "open_tab", return_value=True) as opened, \
                mock.patch.object(controller, "show_browser") as show:
            result = controller.open_app("Instagram")
        self.assertIn("website", result)
        opened.assert_called_once_with("https://www.instagram.com/")
        show.assert_called_once()

    def test_unknown_app_searches_web_when_not_installed(self):
        controller = ScreenController()
        with mock.patch("app_launcher.launch", side_effect=ValueError("not installed")), \
                mock.patch.object(browser, "open_tab", return_value=True) as opened, \
                mock.patch.object(controller, "show_browser"):
            result = controller.open_app("SomeNewService")
        self.assertIn("searched", result)
        self.assertIn("SomeNewService", opened.call_args.args[0])

    def test_launcher_failures_still_fall_back_to_the_website(self):
        import subprocess
        failures = (
            subprocess.CalledProcessError(1, "powershell"),
            subprocess.TimeoutExpired("powershell", 30),
            RuntimeError("Listing applications needs Windows."),
            PermissionError("denied"),
        )
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):
                controller = ScreenController()
                with mock.patch("app_launcher.launch", side_effect=failure), \
                        mock.patch.object(browser, "open_tab", return_value=True) as opened, \
                        mock.patch.object(controller, "show_browser"):
                    result = controller.open_app("Instagram")
                self.assertIn("website", result)
                opened.assert_called_once_with("https://www.instagram.com/")

    def play(self, title):
        desktop = mock.MagicMock()
        controller = ScreenController()
        controller._focus_window = lambda name: True
        controller.foreground_window_title = lambda: title
        controller._desktop_modules = lambda: (desktop, None, None, mock.MagicMock())
        with mock.patch.object(browser, "open_tab", return_value=True) as tab:
            controller.play_url("https://www.youtube.com/watch?v=abcdefghijk")
        return desktop, tab

    def test_same_tab_when_youtube_is_in_front(self):
        desktop, tab = self.play("Song - YouTube - Google Chrome")
        desktop.hotkey.assert_any_call("ctrl", "l")
        desktop.press.assert_called_with("enter")
        tab.assert_not_called()

    def test_new_tab_otherwise(self):
        desktop, tab = self.play("YouTube tips - Notepad")
        desktop.hotkey.assert_not_called()
        tab.assert_called_once()


if __name__ == "__main__":
    unittest.main()
