"""Find the top YouTube result for a request and start playing it."""
from __future__ import annotations

import re
import urllib.parse
import urllib.request
import webbrowser

SEARCH_URL = "https://www.youtube.com/results?search_query="
VIDEO = re.compile(r'"videoRenderer":\{"videoId":"([\w-]{11})"')


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read(3_000_000).decode("utf-8", "replace")


def play(query: str, opener=None) -> str:
    """opener(url) shows the page; by default a new browser tab."""
    query = " ".join(str(query).split())
    if not query or len(query) > 200:
        raise ValueError("Say what to play.")
    search = SEARCH_URL + urllib.parse.quote_plus(query)
    try:
        match = VIDEO.search(fetch(search))
    except OSError:
        match = None
    url = f"https://www.youtube.com/watch?v={match[1]}" if match else search
    shown = opener(url) if opener else webbrowser.open(url, new=2)
    if not shown:
        raise RuntimeError("Windows could not open YouTube.")
    if match:
        return f"Opened the top YouTube result for {query!r}. Check that it is playing."
    return f"Opened YouTube search results for {query!r}. Click the best matching video yourself."
