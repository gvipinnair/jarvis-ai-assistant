"""Procedural, original Iron-Man-inspired mechanical sounds for JARVIS.

No downloaded movie audio or extra packages are required. WAV effects are generated
locally once and played asynchronously on Windows; elsewhere this module is silent.
"""
from __future__ import annotations

import math
import os
import random
import struct
import wave
from pathlib import Path

try:
    import winsound
except ImportError:  # Non-Windows development and CI
    winsound = None


class ReactorSounds:
    """Small local sound palette, with conservative volume and no background loops."""

    RATE = 22050
    NAMES = ("startup", "thinking", "speaking", "action", "shutdown")

    def __init__(self):
        self.enabled = os.getenv("JARVIS_SOUNDS", "1").strip().lower() not in {"0", "false", "no", "off"}
        try:
            self.volume = max(0.0, min(0.35, float(os.getenv("JARVIS_SOUND_VOLUME", "0.16"))))
        except ValueError:
            self.volume = 0.16
        self.folder = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "JARVIS" / "sounds"
        self._last_event = None

    def play(self, name: str):
        if not self.enabled or winsound is None or name not in self.NAMES:
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f"reactor_{name}.wav"
            if not path.exists() or path.stat().st_size < 44:
                self._write_effect(path, name)
            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        except (OSError, RuntimeError, ValueError) as exc:
            # Audio decoration must never interrupt the voice assistant.
            print(f"[JARVIS] Sound effect skipped: {type(exc).__name__}: {exc}")

    def _write_effect(self, path: Path, name: str):
        durations = {
            "startup": 1.55, "thinking": 0.34, "speaking": 0.22,
            "action": 0.28, "shutdown": 0.85,
        }
        duration = durations[name]
        count = int(self.RATE * duration)
        rng = random.Random(1701 + self.NAMES.index(name))
        samples = bytearray()
        for i in range(count):
            t = i / self.RATE
            p = i / max(1, count - 1)
            fade_in = min(1.0, t / 0.025)
            fade_out = min(1.0, (duration - t) / (0.12 if name in ("startup", "shutdown") else 0.055))
            env = max(0.0, min(fade_in, fade_out))
            if name == "startup":
                # Rising reactor charge with a soft metallic strike and airy electrical shimmer.
                f = 72 + 210 * p
                tone = math.sin(2 * math.pi * (72 * t + 105 * t * t / duration))
                tone += 0.34 * math.sin(2 * math.pi * (f * 1.51) * t)
                tone += 0.12 * math.sin(2 * math.pi * (f * 2.03) * t)
                hit = math.exp(-((t - 0.22) / 0.018) ** 2) * math.sin(2 * math.pi * 920 * t)
                noise = (rng.random() * 2 - 1) * 0.07 * (1 - p)
                value = (0.42 * tone + 0.20 * hit + noise) * env
            elif name == "thinking":
                # Quiet servo spin-up: short low sweep with a restrained metallic tick.
                tone = math.sin(2 * math.pi * (115 * t - 32 * t * t))
                tick = math.exp(-((t - 0.075) / 0.009) ** 2) * math.sin(2 * math.pi * 1250 * t)
                value = (0.30 * tone + 0.12 * tick) * env
            elif name == "speaking":
                # Tiny two-note energy chime, deliberately softer than the voice.
                value = (0.22 * math.sin(2 * math.pi * 660 * t)
                         + 0.12 * math.sin(2 * math.pi * 990 * t)) * env
            elif name == "action":
                # Brief mechanical latch / welding-like spark burst, not a continuous loop.
                sweep = math.sin(2 * math.pi * (180 * t + 420 * t * t))
                crackle = (rng.random() * 2 - 1) * math.exp(-t * 15)
                click = math.exp(-((t - 0.045) / 0.008) ** 2) * math.sin(2 * math.pi * 1500 * t)
                value = (0.22 * sweep + 0.12 * crackle + 0.10 * click) * env
            else:
                # Falling pitch and fading power-down hum.
                tone = math.sin(2 * math.pi * (210 * t - 95 * t * t / duration))
                value = (0.38 * tone + 0.10 * math.sin(2 * math.pi * 2 * (210 * t - 95 * t * t / duration))) * env
            sample = int(max(-1.0, min(1.0, value * self.volume)) * 32767)
            samples.extend(struct.pack("<h", sample))
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self.RATE)
            wav.writeframes(samples)
