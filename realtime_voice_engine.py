"""JARVIS speech-to-speech voice engine using the OpenAI Realtime API.

The Realtime model handles multilingual speech understanding and speech generation.
A local transcript gate keeps the wake-word behavior: say "Hey Jarvis" to activate,
then talk naturally until the configured inactivity timeout.
"""

from __future__ import annotations

import base64
import difflib
import json
import os
import queue
import threading
import time

from PySide6.QtCore import QObject, Signal


SYSTEM_INSTRUCTIONS = """You are JARVIS, a natural, warm, capable desktop voice companion.
Address the user as Boss occasionally, not in every sentence. Speak in the same
language the user uses: English, Malayalam, or Tamil. Understand code-switching
between these languages and reply naturally in the language of the latest utterance.
Use a warm, feminine-sounding, friendly and confident speaking style. Sound
conversational, not like a formal announcer. Use contractions, natural rhythm,
short pauses, and concise spoken answers. Avoid markdown, lists and headings
unless the user asks for them. Keep most voice answers to one or two sentences.
When the user first activates you by saying Jarvis, greet them briefly. If they
say Jarvis and a question in the same utterance, answer the question naturally
instead of giving only a greeting.
You are a desktop assistant but do not claim to control apps, files, or the
computer unless that capability is actually connected and has confirmed success."""


class RealtimeVoiceWorker(QObject):
    """Full-duplex microphone + streamed Realtime audio worker."""

    status_changed = Signal(str)
    transcript_ready = Signal(str)
    error = Signal(str)
    finished = Signal()

    SAMPLE_RATE = 24000
    CHANNELS = 1
    CHUNK_FRAMES = 480  # 20 ms at 24 kHz

    def __init__(
        self,
        device_index=1,
        idle_sleep_seconds=300,
        wake_word="jarvis",
        model=None,
        voice=None,
    ):
        super().__init__()
        self.device_index = int(device_index)
        self.idle_sleep_seconds = int(idle_sleep_seconds)
        self.wake_word = (wake_word or "jarvis").lower().strip()
        self.model = model or os.getenv(
            "OPENAI_REALTIME_MODEL", "gpt-realtime-2.1"
        ).strip()
        self.voice = voice or os.getenv(
            "JARVIS_REALTIME_VOICE", "shimmer"
        ).strip()

        self._stop_event = threading.Event()
        self._send_lock = threading.Lock()
        self._ws = None
        self._active = False
        self._last_activity = 0.0
        self._audio_queue = queue.Queue(maxsize=100)
        self._capture_thread = None

    def stop(self):
        self._stop_event.set()
        self.status_changed.emit("STOPPING")

    def _send(self, event):
        ws = self._ws
        if ws is None or self._stop_event.is_set():
            return
        payload = json.dumps(event, separators=(",", ":"))
        with self._send_lock:
            ws.send(payload)

    def _is_wake_word(self, word):
        word = word.lower().strip()
        if word == self.wake_word:
            return True
        return (
            4 <= len(word) <= 8
            and difflib.SequenceMatcher(
                None, word, self.wake_word
            ).ratio() >= 0.78
        )

    def _contains_wake_word(self, text):
        words = "".join(
            char.lower() if char.isalnum() else " "
            for char in text
        ).split()
        return any(self._is_wake_word(word) for word in words)

    def _capture_audio(self, input_stream):
        while not self._stop_event.is_set():
            try:
                pcm = input_stream.read(
                    self.CHUNK_FRAMES,
                    exception_on_overflow=False,
                )
                event = {
                    "type": "input_audio_buffer.append",
                    "audio": base64.b64encode(pcm).decode("ascii"),
                }
                self._send(event)
            except Exception as exc:
                if not self._stop_event.is_set():
                    self.error.emit(f"Microphone streaming error: {exc}")
                    self._stop_event.set()
                break

    def _handle_transcript(self, text, item_id=None):
        text = (text or "").strip()
        if not text:
            return

        print(f"[JARVIS HEARD]: {text}")
        self.transcript_ready.emit(text)

        now = time.monotonic()
        if not self._active:
            if not self._contains_wake_word(text):
                # Keep unrelated standby speech out of conversation history.
                if item_id:
                    self._send({"type": "conversation.item.delete", "item_id": item_id})
                return
            self._active = True
            self._last_activity = now
            self.status_changed.emit("LISTENING")
        else:
            self._last_activity = now

        # The audio item is already in the Realtime conversation. Ask for its
        # speech-to-speech response only after the local wake gate is satisfied.
        self._send({
            "type": "response.create",
            "response": {"output_modalities": ["audio"]},
        })

    def run(self):
        audio = None
        input_stream = None
        output_stream = None

        try:
            api_key = os.getenv("OPENAI_API_KEY", "").strip()
            if not api_key:
                raise RuntimeError(
                    "OPENAI_API_KEY is missing. Add your API key to the local .env file."
                )

            import pyaudio
            import websocket

            self.status_changed.emit("CONNECTING TO JARVIS REALTIME")

            url = f"wss://api.openai.com/v1/realtime?model={self.model}"
            self._ws = websocket.create_connection(
                url,
                header=[f"Authorization: Bearer {api_key}"],
                timeout=1,
                enable_multithread=True,
            )

            self._send({
                "type": "session.update",
                "session": {
                    "type": "realtime",
                    "model": self.model,
                    "output_modalities": ["audio"],
                    "instructions": SYSTEM_INSTRUCTIONS,
                    "audio": {
                        "input": {
                            "format": {
                                "type": "audio/pcm",
                                "rate": self.SAMPLE_RATE,
                            },
                            "transcription": {
                                "model": "whisper-1",
                            },
                            "noise_reduction": {
                                "type": "far_field",
                            },
                            "turn_detection": {
                                "type": "server_vad",
                                "threshold": 0.5,
                                "prefix_padding_ms": 300,
                                "silence_duration_ms": 650,
                                "create_response": False,
                                "interrupt_response": True,
                            },
                        },
                        "output": {
                            "format": {
                                "type": "audio/pcm",
                                "rate": self.SAMPLE_RATE,
                            },
                            "voice": self.voice,
                        },
                    },
                },
            })

            # Wait until the session configuration is acknowledged before
            # starting the microphone stream.
            deadline = time.monotonic() + 20
            while not self._stop_event.is_set():
                if time.monotonic() > deadline:
                    raise TimeoutError(
                        "Timed out waiting for the Realtime session to initialize."
                    )
                try:
                    raw = self._ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                event = json.loads(raw)
                event_type = event.get("type", "")

                if event_type == "session.updated":
                    break
                if event_type == "error":
                    detail = event.get("error", {}).get(
                        "message", "Unknown Realtime API error"
                    )
                    raise RuntimeError(detail)

            if self._stop_event.is_set():
                return

            audio = pyaudio.PyAudio()
            input_stream = audio.open(
                format=pyaudio.paInt16,
                channels=self.CHANNELS,
                rate=self.SAMPLE_RATE,
                input=True,
                input_device_index=self.device_index,
                frames_per_buffer=self.CHUNK_FRAMES,
            )
            output_stream = audio.open(
                format=pyaudio.paInt16,
                channels=self.CHANNELS,
                rate=self.SAMPLE_RATE,
                output=True,
                frames_per_buffer=self.CHUNK_FRAMES,
            )

            self._active = False
            self._last_activity = time.monotonic()
            self.status_changed.emit('STANDBY · SAY "HEY JARVIS"')

            self._capture_thread = threading.Thread(
                target=self._capture_audio,
                args=(input_stream,),
                name="JARVIS-Realtime-Microphone",
                daemon=True,
            )
            self._capture_thread.start()

            while not self._stop_event.is_set():
                if (
                    self._active
                    and time.monotonic() - self._last_activity
                    >= self.idle_sleep_seconds
                ):
                    self._active = False
                    self.status_changed.emit('SLEEP MODE · SAY "HEY JARVIS"')

                try:
                    raw = self._ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue

                if not raw:
                    continue

                event = json.loads(raw)
                event_type = event.get("type", "")

                if event_type == "conversation.item.input_audio_transcription.completed":
                    self._handle_transcript(event.get("transcript", ""), event.get("item_id"))

                elif event_type == "response.output_audio.delta":
                    audio_bytes = base64.b64decode(event.get("delta", ""))
                    if audio_bytes:
                        self.status_changed.emit("JARVIS SPEAKING")
                        output_stream.write(audio_bytes)

                elif event_type == "input_audio_buffer.speech_started":
                    # Server VAD can interrupt the assistant while it is speaking.
                    if self._active:
                        self.status_changed.emit("LISTENING")

                elif event_type == "response.done":
                    if self._active:
                        self.status_changed.emit("LISTENING")

                elif event_type == "error":
                    detail = event.get("error", {}).get(
                        "message", "Unknown Realtime API error"
                    )
                    self.error.emit(f"Realtime API error: {detail}")

        except Exception as exc:
            if not self._stop_event.is_set():
                self.error.emit(f"Realtime voice error: {type(exc).__name__}: {exc}")

        finally:
            self._stop_event.set()

            if input_stream is not None:
                try:
                    input_stream.stop_stream()
                    input_stream.close()
                except Exception:
                    pass

            if output_stream is not None:
                try:
                    output_stream.stop_stream()
                    output_stream.close()
                except Exception:
                    pass

            if self._capture_thread is not None:
                self._capture_thread.join(timeout=2)

            if audio is not None:
                try:
                    audio.terminate()
                except Exception:
                    pass

            if self._ws is not None:
                try:
                    self._ws.close()
                except Exception:
                    pass

            self._ws = None
            self.status_changed.emit("JARVIS STOPPED")
            self.finished.emit()
