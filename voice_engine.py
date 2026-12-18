
"""
JARVIS Voice Engine
Faster-Whisper + Wake Word + Windows SAPI Text-to-Speech

Compatible with the existing main.py:
- device_index
- model_size
- idle_sleep_seconds
- wake_word
- status_changed
- transcript_ready
- woke_up
- went_to_sleep
- error
- finished
- queue_speech()
- cancel_ai_request()
"""

from __future__ import annotations

import os
import queue
import re
import tempfile
import threading
import time

import speech_recognition as sr

from faster_whisper import WhisperModel
from PySide6.QtCore import QObject, Signal


class VoiceWorker(QObject):

    # Signals expected by main.py
    status_changed = Signal(str)
    transcript_ready = Signal(str)
    woke_up = Signal()
    went_to_sleep = Signal()
    error = Signal(str)
    finished = Signal()

    def __init__(
        self,
        device_index=1,
        model_size="base",
        idle_sleep_seconds=300,
        wake_word="hey jarvis",
    ):
        super().__init__()

        self.device_index = device_index
        self.model_size = model_size
        self.idle_sleep_seconds = idle_sleep_seconds
        self.wake_word = wake_word.lower().strip()

        self.device = "cpu"
        self.compute_type = "int8"
        self.sample_rate = 16000

        self.running = False
        self.listening = False

        self._stop_event = threading.Event()

        # Thread-safe TTS queue
        self.tts_queue = queue.Queue()

        # Used to interrupt pending speech
        self._speech_lock = threading.Lock()

    # ----------------------------------
    # STOP ENGINE
    # ----------------------------------

    def stop(self):

        self.running = False
        self._stop_event.set()

        self.status_changed.emit(
            "Stopping JARVIS..."
        )

    # ----------------------------------
    # TEXT TO SPEECH QUEUE
    # ----------------------------------

    def queue_speech(self, text):

        if not text:
            return

        self.tts_queue.put(str(text))

    # ----------------------------------
    # CANCEL PENDING SPEECH
    # ----------------------------------

    def cancel_ai_request(self, error=None):

        with self._speech_lock:

            while True:
                try:
                    self.tts_queue.get_nowait()
                except queue.Empty:
                    break

    # ----------------------------------
    # WINDOWS SPEECH ENGINE
    # ----------------------------------

    def _initialize_speaker(self):

        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()

            speaker = win32com.client.Dispatch(
                "SAPI.SpVoice"
            )

            speaker.Rate = 0
            speaker.Volume = 100

            return speaker, pythoncom

        except Exception as e:

            self.error.emit(
                f"TTS initialization error: {e}"
            )

            return None, None

    # ----------------------------------
    # PROCESS SPEECH QUEUE
    # ----------------------------------

    def _speak_pending(self, speaker):

        if speaker is None:
            return

        while not self._stop_event.is_set():

            try:
                text = self.tts_queue.get_nowait()
            except queue.Empty:
                break

            try:

                self.status_changed.emit(
                    "JARVIS SPEAKING"
                )

                # Synchronous speech prevents microphone
                # from capturing JARVIS's own voice.
                speaker.Speak(str(text), 0)

            except Exception as e:

                self.error.emit(
                    f"Speech error: {e}"
                )

    # ----------------------------------
    # MAIN WORKER
    # ----------------------------------

    def run(self):

        self.running = True
        self._stop_event.clear()

        speaker = None
        pythoncom = None

        try:

            self.status_changed.emit(
                "Loading Whisper model..."
            )

            model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type
            )

            speaker, pythoncom = self._initialize_speaker()

            recognizer = sr.Recognizer()

            recognizer.dynamic_energy_threshold = True
            recognizer.energy_threshold = 300
            recognizer.pause_threshold = 0.8
            recognizer.non_speaking_duration = 0.5

            with sr.Microphone(
                device_index=self.device_index,
                sample_rate=self.sample_rate
            ) as source:

                self.status_changed.emit(
                    "Calibrating microphone..."
                )

                recognizer.adjust_for_ambient_noise(
                    source,
                    duration=1
                )

                self.status_changed.emit(
                    'STANDBY - Say "Hey Jarvis"'
                )

                last_activity = time.monotonic()

                while (
                    self.running
                    and not self._stop_event.is_set()
                ):

                    # Speak queued AI responses first
                    self._speak_pending(speaker)

                    if self._stop_event.is_set():
                        break

                    # Sleep after inactivity
                    if (
                        self.listening
                        and time.monotonic() - last_activity
                        >= self.idle_sleep_seconds
                    ):

                        self.listening = False

                        self.went_to_sleep.emit()

                        self.status_changed.emit(
                            'SLEEP MODE - Say "Jarvis"'
                        )

                        continue

                    try:

                        audio = recognizer.listen(
                            source,
                            timeout=1,
                            phrase_time_limit=8
                        )

                    except sr.WaitTimeoutError:
                        continue

                    text = self._transcribe(
                        model,
                        audio
                    )

                    if not text:
                        continue

                    text = text.strip()

                    print(
                        f"[JARVIS RECOGNIZED]: {text}"
                    )

                    # --------------------------
                    # WAKE WORD DETECTION
                    # --------------------------

                    if not self.listening:

                        if self._contains_wake_word(text):

                            self.listening = True
                            last_activity = time.monotonic()

                            self.woke_up.emit()

                            self.status_changed.emit(
                                "ONLINE - Listening"
                            )

                            # Wake acknowledgement
                            if speaker is not None:
                                try:
                                    speaker.Speak(
                                        "Yes Boss, I am listening.",
                                        0
                                    )
                                except Exception as e:
                                    self.error.emit(
                                        f"Wake speech error: {e}"
                                    )

                            # Handle command if it was
                            # spoken with the wake word
                            command = self._remove_wake_word(
                                text
                            )

                            if command:

                                last_activity = time.monotonic()

                                self.transcript_ready.emit(
                                    command
                                )

                                self.status_changed.emit(
                                    "THINKING"
                                )

                        continue

                    # --------------------------
                    # COMMAND DETECTED
                    # --------------------------

                    last_activity = time.monotonic()

                    self.transcript_ready.emit(text)

                    self.status_changed.emit(
                        "THINKING"
                    )

        except Exception as e:

            self.error.emit(
                f"Voice engine error: {e}"
            )

        finally:

            self.running = False

            # Release COM resources
            if pythoncom is not None:
                try:
                    pythoncom.CoUninitialize()
                except Exception:
                    pass

            self.status_changed.emit(
                "JARVIS STOPPED"
            )

            self.finished.emit()

    # ----------------------------------
    # IMPROVED WHISPER TRANSCRIPTION
    # ----------------------------------

    def _transcribe(self, model, audio):

        temp_path = None

        try:

            wav_data = audio.get_wav_data(
                convert_rate=self.sample_rate,
                convert_width=2
            )

            with tempfile.NamedTemporaryFile(
                suffix=".wav",
                delete=False
            ) as temp_file:

                temp_path = temp_file.name

                temp_file.write(wav_data)

            segments, info = model.transcribe(

                temp_path,

                language="en",

                beam_size=5,

                best_of=5,

                temperature=0,

                condition_on_previous_text=False,

                vad_filter=True,

                initial_prompt=(
                    "A voice assistant named JARVIS. "
                    "Spoken commands include: "
                    "Hey Jarvis, what is the time? "
                    "What is the news? "
                    "Tell me today's date. "
                    "What is the weather? "
                    "Open Google. "
                    "Search the internet. "
                    "Explain Kubernetes. "
                    "Explain OpenShift."
                )
            )

            result = " ".join(
                segment.text.strip()
                for segment in segments
            )

            return result.strip()

        except Exception as e:

            self.error.emit(
                f"Whisper transcription error: {e}"
            )

            return ""

        finally:

            if (
                temp_path
                and os.path.exists(temp_path)
            ):

                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    # ----------------------------------
    # WAKE WORD MATCHING
    # ----------------------------------

    def _contains_wake_word(self, text):

        normalized = re.sub(
            r"[^a-z0-9\s]",
            " ",
            text.lower()
        )

        normalized = " ".join(
            normalized.split()
        )

        words = normalized.split()

        # Accept Jarvis even if Whisper misses "Hey"
        return "jarvis" in words

    # ----------------------------------
    # REMOVE WAKE WORD
    # ----------------------------------

    def _remove_wake_word(self, text):

        # Remove wake phrase only at the beginning
        pattern = (
            r"^\s*(?:hey|hi|hello|okay|ok)?\s*"
            r"jarvis\b[\s,!.:-]*"
        )

        command = re.sub(
            pattern,
            "",
            text,
            count=1,
            flags=re.IGNORECASE
        )

        return command.strip()
