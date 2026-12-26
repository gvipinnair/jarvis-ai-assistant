"""Local wake word: "Jarvis" on its own, or "Hey Jarvis". No audio leaves the PC.

openWakeWord only knows "Hey Jarvis", so a small offline Vosk recogniser listens
for the single word. While JARVIS is asleep both need to be much surer, so that
songs and videos do not bring it back.
"""
from __future__ import annotations

import json

import numpy as np


def load_recognizer(rate: int = 16000):
    """Vosk restricted to one word; None if it cannot be loaded (first use downloads 40 MB)."""
    try:
        from vosk import KaldiRecognizer, Model, SetLogLevel

        SetLogLevel(-1)
        recognizer = KaldiRecognizer(Model(lang="en-us"), rate, '["jarvis", "[unk]"]')
        recognizer.SetWords(True)
        return recognizer
    except Exception as exc:
        print(f"[JARVIS] Single word 'Jarvis' unavailable, say 'Hey Jarvis' ({type(exc).__name__}: {exc}).")
        return None


class WakeDetector:
    def __init__(self, model, recognizer=None, threshold: float = 0.45):
        self.model, self.recognizer, self.threshold = model, recognizer, threshold

    def heard(self, pcm: bytes, asleep: bool = False) -> str | None:
        """Describe what woke JARVIS, or None."""
        prediction = self.model.predict(np.frombuffer(pcm, dtype=np.int16))
        score = max(prediction.values()) if prediction else 0.0
        needed = max(self.threshold, 0.75) if asleep else self.threshold
        if score >= needed:
            return f"Hey Jarvis, score={score:.2f}"
        if self.recognizer is None or not self.recognizer.AcceptWaveform(pcm):
            return None
        result = json.loads(self.recognizer.Result())
        words = [w for w in result.get("result", []) if w.get("word") == "jarvis"]
        if not words:
            return None
        # Asleep, the word must be clear and said by itself, not one word of a lyric.
        if asleep and (result.get("text", "").strip() != "jarvis" or words[0].get("conf", 0) < 0.95):
            return None
        return "Jarvis" if words[0].get("conf", 0) >= 0.7 else None

    def reset(self) -> None:
        self.model.reset()
        if self.recognizer is not None:
            self.recognizer.Reset()
