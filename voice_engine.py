"""Continuous microphone listener powered by Faster-Whisper.

The listener stays active in wake mode, recognizes the wake phrase, and then
transcribes spoken commands. It intentionally does not execute commands yet.
"""
from __future__ import annotations

import os
import tempfile
import threading
import wave

import speech_recognition as sr
from faster_whisper import WhisperModel
from PySide6.QtCore import QObject, Signal


class VoiceWorker(QObject):
    status_changed = Signal(str)
    transcript_ready = Signal(str)
    woke_up = Signal()
    went_to_sleep = Signal()
    error = Signal(str)
    finished = Signal()

    def __init__(
        self,
        device_index: int = 1,
        model_size: str = "base",
        idle_sleep_seconds: int = 300,
        wake_word: str = "jarvis",
    ):
        super().__init__()
        self.device_index = device_index
        self.model_size = model_size
        self.idle_sleep_seconds = idle_sleep_seconds
        self.wake_word = wake_word.casefold()
        self._stop_event = threading.Event()
        self._awake = False
        self._last_activity = 0.0

    def stop(self):
        self._stop_event.set()

    @staticmethod
    def _write_wav(audio: sr.AudioData) -> str:
        raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
        handle = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        path = handle.name
        handle.close()
        try:
            with wave.open(path, "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(16000)
                wav_file.writeframes(raw)
        except Exception:
            if os.path.exists(path):
                os.remove(path)
            raise
        return path

    def _transcribe(self, model: WhisperModel, audio: sr.AudioData) -> str:
        path = self._write_wav(audio)
        try:
            segments, _info = model.transcribe(
                path,
                language=None,
                beam_size=3,
                vad_filter=True,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
        finally:
            if os.path.exists(path):
                os.remove(path)

    def run(self):
        import time

        try:
            self.status_changed.emit("Loading Faster-Whisper base model...")
            model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
            )
            recognizer = sr.Recognizer()
            recognizer.dynamic_energy_threshold = True
            recognizer.pause_threshold = 0.8
            recognizer.non_speaking_duration = 0.4

            self.status_changed.emit("Wake-word standby — say Jarvis.")
            with sr.Microphone(device_index=self.device_index, sample_rate=16000) as source:
                recognizer.adjust_for_ambient_noise(source, duration=1)
                while not self._stop_event.is_set():
                    if self._awake and time.monotonic() - self._last_activity >= self.idle_sleep_seconds:
                        self._awake = False
                        self.went_to_sleep.emit()
                        self.status_changed.emit("Sleep mode — say Jarvis to wake me.")
                    try:
                        audio = recognizer.listen(
                            source,
                            timeout=1.0,
                            phrase_time_limit=8 if self._awake else 4,
                        )
                    except sr.WaitTimeoutError:
                        continue

                    text = self._transcribe(model, audio)
                    if not text:
                        continue

                    if not self._awake:
                        if self.wake_word in text.casefold():
                            self._awake = True
                            self._last_activity = time.monotonic()
                            self.woke_up.emit()
                            self.status_changed.emit("Online — listening for Boss.")
                            remainder = text.casefold().replace(self.wake_word, "").strip(" ,.!?")
                            if remainder:
                                self.transcript_ready.emit(remainder)
                        continue

                    self._last_activity = time.monotonic()
                    if self.wake_word in text.casefold():
                        text = text.casefold().replace(self.wake_word, "").strip(" ,.!?")
                    if text:
                        self.transcript_ready.emit(text)
                        self.status_changed.emit("Online — listening...")
        except Exception as exc:
            self.error.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self.finished.emit()
