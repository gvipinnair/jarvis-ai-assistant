"""Bounds autonomous work so a failing task cannot loop forever."""
from __future__ import annotations

import json


class ActionBudget:
    def __init__(self, max_actions: int = 30, max_repeats: int = 3):
        self.max_actions = max_actions
        self.max_repeats = max_repeats
        self.reset()

    def reset(self) -> None:
        self._total = 0
        self._seen: dict[str, int] = {}

    def spend(self, name: str, arguments: dict) -> None:
        key = json.dumps([name, arguments], sort_keys=True, default=str)
        self._total += 1
        self._seen[key] = self._seen.get(key, 0) + 1
        if self._total > self.max_actions:
            raise RuntimeError(
                "Action limit reached for this request. Stop, tell the user what is done "
                "and what is not, and ask how to continue."
            )
        # Scrolling and navigation keys are legitimately repeated.
        if name not in {"scroll_screen", "press_key", "capture_screen"} and self._seen[key] > self.max_repeats:
            raise RuntimeError(
                "The same action was tried too many times. Use a different approach "
                "or report the obstacle to the user."
            )
