import asyncio
import itertools
import unittest

from screen_watch import changed, wait_until_still

STILL = bytes(1000)


class ScreenWatchTests(unittest.TestCase):
    def test_tiny_changes_are_ignored(self):
        self.assertFalse(changed(STILL, b"\xff" * 2 + STILL[2:]))
        self.assertTrue(changed(STILL, b"\xff" * 50 + STILL[50:]))
        self.assertTrue(changed(b"", STILL))

    def test_still_screen_returns_quickly(self):
        waited = asyncio.run(wait_until_still(lambda: STILL, quiet=0.1, minimum=0.05,
                                              maximum=2.0, interval=0.02))
        self.assertLess(waited, 1.0)

    def test_moving_screen_stops_at_maximum(self):
        frames = itertools.cycle([STILL, b"\xff" * 1000])
        waited = asyncio.run(wait_until_still(lambda: next(frames), quiet=0.1, minimum=0.05,
                                              maximum=0.3, interval=0.02))
        self.assertGreaterEqual(waited, 0.3)
        self.assertLess(waited, 1.5)


if __name__ == "__main__":
    unittest.main()
