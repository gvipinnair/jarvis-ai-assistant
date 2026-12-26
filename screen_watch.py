"""Watch the screen continuously on this PC, without sending anything anywhere."""
from __future__ import annotations

import asyncio
import time

# A pixel differs when its grey level moves by more than this; the screen is
# "changing" when more than this share of pixels differ (a blinking cursor does not).
PIXEL_STEP, CHANGED_SHARE = 16, 0.003


def changed(before: bytes, after: bytes) -> bool:
    if len(before) != len(after) or not before:
        return True
    moved = sum(1 for a, b in zip(before, after) if abs(a - b) > PIXEL_STEP)
    return moved > len(before) * CHANGED_SHARE


async def wait_until_still(peek, quiet: float = 0.4, minimum: float = 0.3,
                           maximum: float = 2.5, interval: float = 0.1) -> float:
    """Return as soon as the screen has been still for ``quiet`` seconds.

    Replaces a fixed pause: quick pages continue at once, slow ones get longer.
    ``maximum`` stops a playing video from holding things up. Returns seconds waited.
    """
    start = still_since = time.monotonic()
    previous = await asyncio.to_thread(peek)
    while True:
        await asyncio.sleep(interval)
        current = await asyncio.to_thread(peek)
        now = time.monotonic()
        if changed(previous, current):
            still_since = now
        previous = current
        if now - start >= maximum or (now - start >= minimum and now - still_since >= quiet):
            return now - start
