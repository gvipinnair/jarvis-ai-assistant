"""Playing a song opens the video itself, or the results as a fallback."""
import unittest
from unittest import mock

import youtube


class YouTubeTests(unittest.TestCase):
    def play(self, page):
        with mock.patch.object(youtube, "fetch", side_effect=page if isinstance(page, Exception) else None,
                               return_value=page), \
                mock.patch.object(youtube.webbrowser, "open", return_value=True) as opened:
            youtube.play("vaathi coming")
        return opened.call_args[0][0]

    def test_opens_first_video(self):
        page = '{"videoRenderer":{"videoId":"abcdefghijk"}} {"videoRenderer":{"videoId":"zzzzzzzzzzz"}}'
        self.assertEqual(self.play(page), "https://www.youtube.com/watch?v=abcdefghijk")

    def test_falls_back_to_search_results(self):
        for page in ("<html>consent</html>", OSError("offline")):
            self.assertEqual(self.play(page), youtube.SEARCH_URL + "vaathi+coming")


if __name__ == "__main__":
    unittest.main()
