"""JARVIS voice engine: Faster-Whisper, wake word and Windows SAPI TTS."""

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
        wake_word="jarvis",
    ):
        super().__init__()
        self.device_index = device_index
        self.model_size = model_size
        self.idle_sleep_seconds = int(idle_sleep_seconds)
        self.wake_word = (wake_word or "jarvis").lower().strip()
        self.device = os.getenv("WHISPER_DEVICE", "cpu")
        self.compute_type = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
        self.sample_rate = 16000
        self.running = False
        self.listening = False
        self._stop_event = threading.Event()
        self.tts_queue = queue.Queue()
        self._speech_lock = threading.Lock()

    def stop(self):
        self.running = False
        self._stop_event.set()
        self.status_changed.emit("STOPPING")

    def queue_speech(self, text):
        if text and not self._stop_event.is_set():
            self.tts_queue.put(str(text))

    def cancel_ai_request(self, error=None):
        with self._speech_lock:
            while True:
                try:
                    self.tts_queue.get_nowait()
                except queue.Empty:
                    break

    def _initialize_speaker(self):
        """Initialize SAPI on this worker thread and prefer an installed female voice."""
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            speaker.Rate = 0
            speaker.Volume = 100

            try:
                voices = speaker.GetVoices()
                preferred = None
                fallback = None
                for index in range(voices.Count):
                    token = voices.Item(index)
                    description = str(token.GetDescription())
                    gender = ""
                    try:
                        gender = str(token.GetAttribute("Gender")).lower()
                    except Exception:
                        pass
                    if fallback is None:
                        fallback = token
                    if "female" in gender or "zira" in description.lower or "female" in description.lower:
                        preferred = token
                        break
                if preferred is not None:
                    speaker.Voice = preferred
                elif fallback is not None:
                    speaker.Voice = fallback
            except Exception:
                pass

            return speaker, pythoncom
        except Exception as exc:
            self.error.emit(f"TTS initialization error: {exc}")
            return None, None

    def _discard_tts_audio(self, source):
        """Drop audio buffered by the microphone while Windows SAPI was speaking."""
        if source is None or source.stream is None:
            return
        try:
            # At 16 kHz, six 1024-frame reads discard roughly 0.38 seconds.
            for _ in range(6):
                if self._stop_event.is_set():
                    break
                source.stream.read(1024)
        except Exception:
            # Some audio backends do not expose a readable blocking stream.
            pass

    def _speak_text(self, speaker, text, source=None):
        if speaker is None or not text:
            return
        try:
            self.status_changed.emit("JARVIS SPEAKING")
            # Keep capture paused during playback, then flush buffered speaker audio.
            speaker.Speak(str(text), 0)
            self._discard_tts_audio(source)
        except Exception as exc:
            self.error.emit(f"Speech error: {exc}")

    def _speak_pending(self, speaker, source=None):
        if speaker is None:
            return

        while not self._stop_event.is_set():
            try:
                text = self.tts_queue.get_nowait()
            except queue.Empty:
                break
            self._speak_text(speaker, text, source)

        if not self._stop_event.is_set():
            self.status_changed.emit("LISTENING" if self.listening else 'STANDBY · SAY "HEY JARVIS"')

    def run(self):
        self.running = True
        self._stop_event.clear()
        speaker = None
        pythoncom = None

        try:
            self.status_changed.emit("LOADING WHISPER MODEL")
            model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
            )
            speaker, pythoncom = self._initialize_speaker()

            recognizer = sr.Recognizer()
            recognizer.dynamic_energy_threshold = True
            recognizer.energy_threshold = 300
            recognizer.pause_threshold = 0.8
            recognizer.non_speaking_duration = 0.5

            with sr.Microphone(
                device_index=self.device_index,
                sample_rate=self.sample_rate,
            ) as source:
                self.status_changed.emit("CALIBRATING MICROPHONE")
                recognizer.adjust_for_ambient_noise(source, duration=1)
                self.status_changed.emit('STANDBY · SAY "HEY JARVIS"')
                last_activity = time.monotonic()

                while self.running and not self._stop_event.is_set():
                    self._speak_pending(speaker, source)
                    if self._stop_event.is_set():
                        break

                    if (
                        self.listening
                        and time.monotonic() - last_activity >= self.idle_sleep_seconds
                    ):
                        self.listening = False
                        self.went_to_sleep.emit()
                        self.status_changed.emit('SLEEP MODE · SAY "HEY JARVIS"')
                        continue

                    try:
                        audio = recognizer.listen(
                            source,
                            timeout=1,
                            phrase_time_limit=10,
                        )
                    except sr.WaitTimeoutError:
                        continue

                    text = self._transcribe(model, audio).strip()
                    if not text:
                        continue

                    print(f"[JARVIS RECOGNIZED]: {text}")

                    if not self.listening:
                        if self._contains_wake_word(text):
                            self.listening = True
                            last_activity = time.monotonic()
                            self.woke_up.emit()
                            self.status_changed.emit("ONLINE")
                            self._speak_text(speaker, "Yes Boss, I'm listening.", source)

                            command = self._remove_wake_word(text)
                            if command:
                                last_activity = time.monotonic()
                                self.transcript_ready.emit(command)
                                self.status_changed.emit("THINKING")
                        continue

                    last_activity = time.monotonic()
                    self.transcript_ready.emit(text)
                    self.status_changed.emit("THINKING")

        except Exception as exc:
            self.error.emit(f"Voice engine error: {exc}")
        finally:
            self.running = False
            if pythoncom is not None:
                try:
                    pythoncom.CoUninitialize()
                except Exception:
                    pass
            self.status_changed.emit("JARVIS STOPPED")
            self.finished.emit()

    def _transcribe(self, model, audio):
        temp_path = None
        try:
            wav_data = audio.get_wav_data(
                convert_rate=self.sample_rate,
                convert_width=2,
            )
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_file:
                temp_path = temp_file.name
                temp_file.write(wav_data)

            # language=None lets Whisper detect English, Tamil or Malayalam per utterance.
            segments, _info = model.transcribe(
                temp_path,
                language=None,
                task="transcribe",
                beam_size=5,
                temperature=0,
                condition_on_previous_text=False,
                vad_filter=True,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
        except Exception as exc:
            self.error.emit(f"Whisper transcription error: {exc}")
            return ""
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass

    def _contains_wake_word(self, text):
        normalized = re.sub(r"[^a-z0-9\s]", " ", text.lower())
        return "jarvis" in normalized.split()

    def _remove_wake_word(self, text):
        pattern = r"^\s*(?:(?:hey|hi|hello|okay|ok)\s+)?jarvis\b[\s,!.:-]*"
        return re.sub(pattern, "", text, count=1, flags=re.IGNORECASE).strip()
