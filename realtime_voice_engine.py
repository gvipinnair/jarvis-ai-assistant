"""Gemini Live speech-to-speech engine for the JARVIS desktop companion.

Uses Google's official Gen AI SDK over the v1beta Live API. Audio input is
16 kHz PCM and generated audio is 24 kHz PCM.
"""
from __future__ import annotations

import asyncio
import os
import threading
import time

from PySide6.QtCore import QObject, Signal


SYSTEM_INSTRUCTIONS = """You are JARVIS, a natural, warm, capable desktop voice companion.
Address the user as Boss occasionally, not in every sentence. Speak in the same
language the user uses: English, Malayalam, or Tamil. Understand code-switching
between these languages and reply naturally in the language of the latest utterance.
Use a warm, feminine-sounding, friendly and confident speaking style. Sound
conversational, not like a formal announcer. Use natural rhythm and concise spoken
answers. Avoid markdown, lists and headings unless the user asks for them.
Keep most voice answers to one or two sentences.

Wake behavior is important: while in standby, do not answer background speech,
media, or conversation. Only activate when the user clearly says "Hey Jarvis"
or "Jarvis". If the user says the wake word and a question in the same utterance,
answer that question naturally. After activation, continue the conversation
without requiring the wake word again. If there has been no user speech for five
minutes, return to standby and wait for the wake word again.

You are a desktop assistant but do not claim to control apps, files, or the
computer unless that capability is actually connected and has confirmed success."""


class _StopRequested(Exception):
    """Internal TaskGroup cancellation used for a clean worker shutdown."""


class RealtimeVoiceWorker(QObject):
    """Full-duplex microphone + Gemini Live audio worker."""

    status_changed = Signal(str)
    transcript_ready = Signal(str)
    error = Signal(str)
    finished = Signal()

    INPUT_RATE = 16000
    OUTPUT_RATE = 24000
    CHANNELS = 1
    CHUNK_FRAMES = 1024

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
        self.model = model or os.getenv("GEMINI_LIVE_MODEL", "gemini-4-live").strip()
        self.voice = voice or os.getenv("JARVIS_LIVE_VOICE", "Zephyr").strip()
        self._stop_event = threading.Event()
        self._active = False
        self._last_activity = 0.0
        self._session = None

    def stop(self):
        self._stop_event.set()
        self.status_changed.emit("STOPPING")

    def _contains_wake_word(self, text):
        words = "".join(ch.lower() if ch.isalnum() else " " for ch in text).split()
        return self.wake_word in words or "jarvis" in words

    def run(self):
        try:
            asyncio.run(self._run_live())
        except Exception as exc:
            if not self._stop_event.is_set():
                self.error.emit(f"Gemini Live error: {type(exc).__name__}: {exc}")
        finally:
            self._session = None
            self.status_changed.emit("JARVIS STOPPED")
            self.finished.emit()

    async def _run_live(self):
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is missing. Add your Google AI Studio key to .env."
            )

        try:
            import pyaudio
            from google import genai
        except ImportError as exc:
            raise RuntimeError(
                "Missing dependency. Run: pip install -r requirements.txt"
            ) from exc

        client = genai.Client(
            api_key=api_key,
            http_options={"api_version": "v1beta"},
        )
        audio = pyaudio.PyAudio()
        input_stream = None
        output_stream = None

        config = {
            "response_modalities": ["AUDIO"],
            "system_instruction": SYSTEM_INSTRUCTIONS,
            "speech_config": {
                "voice_config": {
                    "prebuilt_voice_config": {"voice_name": self.voice}
                }
            },
            "input_audio_transcription": {},
            "output_audio_transcription": {},
            # Do not let automatic VAD trigger an answer before the local wake gate.
            "realtime_input_config": {
                "automatic_activity_detection": {
                    "disabled": True,
                }
            },
        }

        try:
            self.status_changed.emit(f"CONNECTING TO GEMINI LIVE · {self.model}")
            input_stream = await asyncio.to_thread(
                audio.open,
                format=pyaudio.paInt16,
                channels=self.CHANNELS,
                rate=self.INPUT_RATE,
                input=True,
                input_device_index=self.device_index,
                frames_per_buffer=self.CHUNK_FRAMES,
            )
            output_stream = await asyncio.to_thread(
                audio.open,
                format=pyaudio.paInt16,
                channels=self.CHANNELS,
                rate=self.OUTPUT_RATE,
                output=True,
                frames_per_buffer=self.CHUNK_FRAMES,
            )

            async with client.aio.live.connect(
                model=self.model,
                config=config,
            ) as session:
                self._session = session
                self._active = False
                self._last_activity = time.monotonic()
                self.status_changed.emit('STANDBY · SAY "HEY JARVIS"')

                mic_queue = asyncio.Queue(maxsize=8)
                speaker_queue = asyncio.Queue()

                async def capture_microphone():
                    while not self._stop_event.is_set():
                        pcm = await asyncio.to_thread(
                            input_stream.read,
                            self.CHUNK_FRAMES,
                            exception_on_overflow=False,
                        )
                        if mic_queue.full():
                            try:
                                mic_queue.get_nowait()
                            except asyncio.QueueEmpty:
                                pass
                        await mic_queue.put({
                            "data": pcm,
                            "mime_type": "audio/pcm",
                        })

                async def send_microphone():
                    while not self._stop_event.is_set():
                        packet = await mic_queue.get()
                        if self._active:
                            await session.send_realtime_input(audio=packet)

                async def receive_gemini():
                    while not self._stop_event.is_set():
                        async for response in session.receive():
                            server_content = response.server_content
                            if server_content is None:
                                continue

                            input_text = getattr(
                                server_content, "input_transcription", None
                            )
                            if input_text and getattr(input_text, "text", None):
                                transcript = input_text.text.strip()
                                if transcript:
                                    self.transcript_ready.emit(transcript)
                                    now = time.monotonic()
                                    if not self._active:
                                        if self._contains_wake_word(transcript):
                                            self._active = True
                                            self._last_activity = now
                                            self.status_changed.emit("LISTENING")
                                    else:
                                        self._last_activity = now
                                        self.status_changed.emit("THINKING")

                            if getattr(server_content, "interrupted", False):
                                while not speaker_queue.empty():
                                    try:
                                        speaker_queue.get_nowait()
                                    except asyncio.QueueEmpty:
                                        break

                            model_turn = getattr(server_content, "model_turn", None)
                            if model_turn:
                                for part in model_turn.parts:
                                    inline_data = getattr(part, "inline_data", None)
                                    if inline_data and isinstance(inline_data.data, bytes):
                                        if self._active:
                                            await speaker_queue.put(inline_data.data)

                            output_text = getattr(
                                server_content, "output_transcription", None
                            )
                            if output_text and getattr(output_text, "text", None):
                                # Text is emitted for optional UI/debug consumers.
                                self.transcript_ready.emit(output_text.text.strip())

                async def play_speaker():
                    while not self._stop_event.is_set():
                        pcm = await speaker_queue.get()
                        if self._active:
                            self.status_changed.emit("JARVIS SPEAKING")
                            await asyncio.to_thread(output_stream.write, pcm)
                            if self._active:
                                self.status_changed.emit("LISTENING")

                async def monitor_idle():
                    while not self._stop_event.is_set():
                        await asyncio.sleep(0.25)
                        if (
                            self._active
                            and time.monotonic() - self._last_activity
                            >= self.idle_sleep_seconds
                        ):
                            self._active = False
                            while not speaker_queue.empty():
                                try:
                                    speaker_queue.get_nowait()
                                except asyncio.QueueEmpty:
                                    break
                            self.status_changed.emit('SLEEP MODE · SAY "HEY JARVIS"')

                async def stop_watcher():
                    while not self._stop_event.is_set():
                        await asyncio.sleep(0.1)
                    raise _StopRequested()

                try:
                    async with asyncio.TaskGroup() as tasks:
                        tasks.create_task(capture_microphone())
                        tasks.create_task(send_microphone())
                        tasks.create_task(receive_gemini())
                        tasks.create_task(play_speaker())
                        tasks.create_task(monitor_idle())
                        tasks.create_task(stop_watcher())
                except* _StopRequested:
                    pass
        finally:
            self._session = None
            for stream in (input_stream, output_stream):
                if stream is not None:
                    try:
                        stream.stop_stream()
                        stream.close()
                    except Exception:
                        pass
            try:
                audio.terminate()
            except Exception:
                pass
            try:
                client.close()
            except Exception:
                pass
