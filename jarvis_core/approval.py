"""Spoken confirmation for consequential actions.

A Live API tool call blocks the model until it gets a response, so the assistant
cannot ask a question while an action is waiting. Instead the action is refused
with ``ConfirmationRequired``, JARVIS asks aloud, and the stored action is run
only after the user's next utterance is a clear yes.
"""
from __future__ import annotations

import json
import time
import unicodedata

# An answer approves only if every word is a yes-word or filler, with at least one yes-word.
YES_WORDS = {
    "yes", "yeah", "yep", "sure", "ok", "okay", "approve", "approved", "confirm", "proceed",
    "send", "go", "do", "aama", "aamaa", "ama", "amam", "sari", "seri", "anuppu", "anupu",
    "anuppunga", "anupunga", "anuppidu", "pannu", "pannunga", "ayakku", "ayacholu", "athe",
    "അതെ", "ശരി", "ചെയ്തോളൂ", "അയച്ചോളൂ", "അയക്കൂ",
    "ஆமா", "ஆமாம்", "ஆம்", "சரி", "செய்", "செய்யுங்க", "அனுப்பு", "அனுப்புங்க", "பண்ணு", "பண்ணுங்க",
}
FILLER_WORDS = {"jarvis", "please", "it", "ahead", "that", "the", "message", "now", "boss", "அதை", "அத"}
NO_WORDS = {
    "no", "nope", "not", "cancel", "stop", "dont", "venda", "vendam", "vendaam", "illa", "illai",
    "வேண்டாம்", "வேணாம்", "இல்லை", "இல்ல", "വേണ്ട", "ഇല്ല",
}


class ConfirmationRequired(PermissionError):
    """The action is stored and waits for the user's spoken decision."""


def _normalize(text: str) -> str:
    text = str(text).casefold().replace("'", "").replace("\u2019", "")
    # Keep letters and combining marks (Malayalam/Tamil vowel signs are marks).
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text)
    return " ".join(kept.split())


def _fingerprint(action: str, details: dict) -> str:
    return json.dumps([action, details], sort_keys=True, default=str)


class ConfirmationGate:
    def __init__(self, timeout_seconds: float = 90.0, clock=time.monotonic):
        self.timeout_seconds = timeout_seconds
        self._clock = clock
        self.on_change = lambda text: None  # shows or hides the on-screen question
        self.clear()

    def clear(self) -> None:
        self._action = None       # fingerprint awaiting a decision
        self._call = None         # (tool name, arguments) to replay
        self._grant = None        # fingerprint allowed exactly once
        self._heard: list[str] = []
        self._armed = False       # True once JARVIS finished asking
        self._created = 0.0
        self._pressed_yes = False
        self.on_change("")

    @property
    def pending(self) -> bool:
        if self._action is not None and self._clock() - self._created > self.timeout_seconds:
            self.clear()
        return self._action is not None

    def press_yes(self) -> None:
        """The user clicked Yes on screen; no speech recognition is involved."""
        if self.pending:
            self._pressed_yes = True

    def has_answer(self) -> bool:
        words = set(_normalize("".join(self._heard)).split())
        return self._pressed_yes or bool(words & {_normalize(w) for w in YES_WORDS | NO_WORDS})

    def authorize(self, action: str, details: dict) -> bool:
        """Approval callback for the adapters: True, or raise ConfirmationRequired."""
        wanted = _fingerprint(action, details)
        if self._grant == wanted:
            self._grant = None
            return True
        self.clear()
        self._action = wanted
        self._created = self._clock()
        print(f"[JARVIS] Confirmation needed for {action}: {details}")
        shown = "\n".join(f"{key}: {value}" for key, value in details.items())
        self.on_change(f"Allow {action.replace('_', ' ')}?\n{shown[:900]}")
        raise ConfirmationRequired(
            f"{action} needs the user's confirmation. Tell the user exactly what will happen "
            f"({json.dumps(details, ensure_ascii=False, default=str)[:600]}), ask yes or no, "
            "then wait. After they answer yes, call confirm_pending_action."
        )

    def bind_call(self, name: str, arguments: dict) -> None:
        if self._action is not None and self._call is None:
            self._call = (name, dict(arguments))

    def heard(self, transcript: str) -> None:
        if self._armed:
            self._heard.append(str(transcript))

    def turn_complete(self) -> None:
        """Only speech after JARVIS has asked can count as an answer."""
        if self._action is not None and not self._armed:
            self._armed = True
            self._heard.clear()

    def approve_pending(self) -> tuple[str, dict]:
        """Return the stored call if the user clearly said yes; otherwise raise."""
        if self._action is None or self._call is None:
            raise PermissionError("There is no action waiting for confirmation.")
        if self._clock() - self._created > self.timeout_seconds:
            self.clear()
            raise PermissionError("The confirmation expired. Ask again before retrying.")
        heard = "yes" if self._pressed_yes else "".join(self._heard)
        words = set(_normalize(heard).split())
        if words & {_normalize(word) for word in NO_WORDS}:
            self.clear()
            raise PermissionError("The user said no. Do not perform the action.")
        yes = {_normalize(word) for word in YES_WORDS}
        filler = {_normalize(word) for word in FILLER_WORDS}
        if not words & yes or words - yes - filler:
            print(f"[JARVIS] Not accepted as a confirmation: {heard!r}. Say 'yes send it' or 'aama anuppu'.")
            self._heard.clear()
            raise PermissionError("No clear yes was heard. Ask the user to say yes or no.")
        call = self._call
        self._grant, self._action, self._call = self._action, None, None
        self._pressed_yes = False
        self.on_change("")
        return call
