"""Songs must not wake a sleeping JARVIS, and a scroll must be large enough to see."""
import json
import unittest
from unittest import mock

import screen_control
from wake_word import WakeDetector


class Model:
    def __init__(self, score): self.score = score
    def predict(self, audio): return {"hey_jarvis": self.score}
    def reset(self): pass


class Recognizer:
    def __init__(self, text, conf): self.text, self.conf = text, conf
    def AcceptWaveform(self, pcm): return True
    def Result(self):
        words = [{"word": w, "conf": self.conf} for w in self.text.split()]
        return json.dumps({"text": self.text, "result": words})


def heard(asleep, score=0.0, text="", conf=1.0):
    return WakeDetector(Model(score), Recognizer(text, conf)).heard(b"\0\0", asleep)


class WakeTests(unittest.TestCase):
    def test_single_word_jarvis_wakes(self):
        self.assertEqual(heard(False, text="jarvis"), "Jarvis")
        self.assertEqual(heard(True, text="jarvis"), "Jarvis")

    def test_asleep_needs_to_be_much_surer(self):
        self.assertIsNotNone(heard(False, score=0.5))
        self.assertIsNone(heard(True, score=0.5))
        self.assertIsNone(heard(True, text="[unk] jarvis [unk]"))
        self.assertIsNone(heard(True, text="jarvis", conf=0.8))


class ScrollTests(unittest.TestCase):
    def test_windows_scroll_uses_full_wheel_notches_in_the_middle(self):
        desktop = mock.MagicMock()
        desktop.size.return_value = mock.Mock(width=1920, height=1080)
        controller = screen_control.ScreenController()
        controller._desktop_modules = lambda: (desktop, None, None, None)
        with mock.patch.object(screen_control.os, "name", "nt"):
            controller.scroll("down")
        desktop.scroll.assert_called_once_with(-600, x=960, y=540)


if __name__ == "__main__":
    unittest.main()
