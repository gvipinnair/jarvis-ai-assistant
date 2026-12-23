"""Gemini Live speech-to-speech engine with local wake-word gating.

Microphone audio is processed locally by openWakeWord while JARVIS is asleep.
Audio is sent to Gemini only after the local "Hey Jarvis" detector activates.
"""
from __future__ import annotations

import asyncio
import os
import queue
import threading
import time
from collections import deque
import numpy as np

from PySide6.QtCore import QObject, Signal


SYSTEM_INSTRUCTIONS = """You are JARVIS, a natural, warm, capable desktop voice companion.
Address the user as Boss occasionally, not in every sentence. Speak in the same
language the user uses: English, Malayalam, or Tamil. Understand code-switching
between these languages and reply naturally in the language of the latest utterance.
Use a warm, feminine-sounding, friendly and confident speaking style. Sound
conversational, not like a formal announcer. Use natural rhythm and concise spoken
answers. Avoid markdown, lists and headings unless the user asks for them.
Keep most voice answers to one or two sentences.
You are a desktop assistant but do not claim to control apps, files, or the
computer unless that capability is actually connected and has confirmed success."""


class _StopRequested(Exception):
    """Internal signal used to shut down the asyncio task group."""


class RealtimeVoiceWorker(QObject):
    """Full-duplex microphone + Gemini Live audio worker."""

    status_changed = Signal(str)
    transcript_ready = Signal(str)
    error = Signal(str)
    finished = Signal()

    INPUT_RATE = 16000
    OUTPUT_RATE = 24000
    CHANNELS = 1
    CHUNK_FRAMES = 1280  # 80 ms, required by openWakeWord at 16 kHz

    def __init__(self, device_index=1, idle_sleep_seconds=300,
                 wake_word="jarvis", model=None, voice=None):
        super().__init__()
        self.device_index = int(device_index)
        self.idle_sleep_seconds = int(idle_sleep_seconds)
        self.wake_word = (wake_word or "jarvis").lower().strip()
        self.model = model or os.getenv("GEMINI_LIVE_MODEL", "gemini-3.8-live").strip()
        self.voice = voice or os.getenv("JARVIS_LIVE_VOICE", "Aoede").strip()
        self._stop_event = threading.Event()
        self._active = threading.Event()
        self._last_activity = 0.0
        self._session = None
        self._stage = "startup"

    def stop(self):
        self._stop_event.set()
        self.status_changed.emit("STOPPING")

    def run(self):
        try:
            asyncio.run(self._run_live())
        except Exception as exc:
            if not self._stop_event.is_set():
                message = f"Gemini Live error during {self._stage}: {type(exc).__name__}: {exc}"
                print(f"[JARVIS] {message}")
                self.error.emit(message)
        finally:
            self._session = None
            self.status_changed.emit("JARVIS STOPPED")
            self.finished.emit()

    async def _run_live(self):
        self._stage = "checking API key"
        print("[JARVIS] Checking Gemini API key...")
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is missing. Add your Google AI Studio key to .env.")

        try:
            import pyaudio
            from google import genai
            from openwakeword.model import Model as WakeWordModel
        except ImportError as exc:
            raise RuntimeError("Missing dependency. Run: pip install -r requirements.txt") from exc

        client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        audio = pyaudio.PyAudio()
        input_stream = output_stream = None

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
        }

        try:
            self._stage = "loading wake-word model"
            print("[JARVIS] Loading local Hey Jarvis wake-word model...")
            self.status_changed.emit("LOADING LOCAL WAKE-WORD MODEL")
            wake_model = await asyncio.to_thread(
                WakeWordModel,
                wakeword_models=["hey_jarvis"],
                inference_framework="onnx",
            )
            self._stage = f"opening microphone device {self.device_index}"
            print(f"[JARVIS] Opening microphone device {self.device_index}...")
            input_stream = await asyncio.to_thread(
                audio.open, format=pyaudio.paInt16, channels=1,
                rate=self.INPUT_RATE, input=True,
                input_device_index=self.device_index,
                frames_per_buffer=self.CHUNK_FRAMES,
            )
            self._stage = "opening speaker output"
            print("[JARVIS] Opening speaker output...")
            output_stream = await asyncio.to_thread(
                audio.open, format=pyaudio.paInt16, channels=1,
                rate=self.OUTPUT_RATE, output=True,
                frames_per_buffer=1920,  # 80 ms output buffer to tolerate Windows scheduling jitter
            )

            self._stage = f"connecting to Gemini Live model {self.model}"
            print(f"[JARVIS] Connecting to Gemini Live ({self.model})...")
            async with client.aio.live.connect(model=self.model, config=config) as session:
                self._stage = "listening for Hey Jarvis"
                print("[JARVIS] Gemini Live connected. Waiting for Hey Jarvis.")
                self._session = session
                mic_queue = asyncio.Queue(maxsize=12)
                speaker_queue = asyncio.Queue(maxsize=100)
                speaker_buffer = bytearray()
                pre_roll = deque(maxlen=12)  # retain up to 960 ms around wake phrase
                self._last_activity = time.monotonic()
                self._active.clear()
                self.status_changed.emit('STANDBY · SAY "HEY JARVIS"')

                async def capture_microphone():
                    while not self._stop_event.is_set():
                        pcm = await asyncio.to_thread(
                            input_stream.read, self.CHUNK_FRAMES,
                            exception_on_overflow=False,
                        )
                        if not self._active.is_set():
                            pre_roll.append(pcm)
                            prediction = await asyncio.to_thread(
                                wake_model.predict,
                                np.frombuffer(pcm, dtype=np.int16),
                            )
                            score = max(prediction.values()) if prediction else 0.0
                            if score >= float(os.getenv("JARVIS_WAKE_THRESHOLD", "0.45")):
                                print(f"[JARVIS] Wake word detected (score={score:.3f}).")
                                self._active.set()
                                self._last_activity = time.monotonic()
                                self.status_changed.emit("LISTENING")
                                for old_pcm in list(pre_roll):
                                    await mic_queue.put({"data": old_pcm, "mime_type": "audio/pcm"})
                                pre_roll.clear()
                        else:
                            if mic_queue.full():
                                try:
                                    mic_queue.get_nowait()
                                except asyncio.QueueEmpty:
                                    pass
                            await mic_queue.put({"data": pcm, "mime_type": "audio/pcm"})

                async def send_microphone():
                    while not self._stop_event.is_set():
                        packet = await mic_queue.get()
                        if self._active.is_set():
                            await session.send_realtime_input(audio=packet)

                async def receive_gemini():
                    while not self._stop_event.is_set():
                        async for response in session.receive():
                            content = response.server_content
                            if content is None:
                                continue
                            incoming = getattr(content, "input_transcription", None)
                            if incoming and getattr(incoming, "text", None):
                                transcript = incoming.text.strip()
                                if transcript:
                                    print(f"[JARVIS] Heard: {transcript}")
                                    self.transcript_ready.emit(transcript)
                                    self._last_activity = time.monotonic()
                                    self.status_changed.emit("THINKING")
                            if getattr(content, "interrupted", False):
                                speaker_buffer.clear()
                                while not speaker_queue.empty():
                                    try:
                                        speaker_queue.get_nowait()
                                    except asyncio.QueueEmpty:
                                        break
                            model_turn = getattr(content, "model_turn", None)
                            if model_turn:
                                for part in model_turn.parts:
                                    data = getattr(part, "inline_data", None)
                                    if data and isinstance(data.data, (bytes, bytearray)):
                                        print(f"[JARVIS] Gemini audio received: {len(data.data)} bytes ({getattr(data, 'mime_type', 'unknown format')}).")
                                        await speaker_queue.put(bytes(data.data))
                            # A turn boundary is the only safe point to flush a
                            # short final PCM tail. Never flush just because the
                            # network paused briefly between audio packets.
                            if getattr(content, "turn_complete", False):
                                await speaker_queue.put(None)
                            outgoing = getattr(content, "output_transcription", None)
                            if outgoing and getattr(outgoing, "text", None):
                                print(f"[JARVIS] Gemini reply: {outgoing.text.strip()}")
                                self.transcript_ready.emit(outgoing.text.strip())

                playback_queue = queue.Queue(maxsize=150)

                def speaker_output_worker():
                    while True:
                        pcm = playback_queue.get()
                        if pcm is None:
                            break
                        try:
                            output_stream.write(pcm, exception_on_underflow=False)
                        except Exception as exc:
                            print(f"[JARVIS] Speaker output error: {type(exc).__name__}: {exc}")
                            self.error.emit(f"Speaker output error: {exc}")

                speaker_thread = threading.Thread(
                    target=speaker_output_worker,
                    name="JARVIS-Speaker",
                    daemon=True,
                )
                speaker_thread.start()

                async def queue_playback(pcm):
                    # Keep the asyncio receive loop independent from PortAudio.
                    # The dedicated speaker thread performs all blocking writes.
                    while not self._stop_event.is_set():
                        try:
                            playback_queue.put_nowait(pcm)
                            return
                        except queue.Full:
                            await asyncio.sleep(0.005)

                async def play_speaker():
                    # Network packets are accumulated into fixed 80 ms PCM frames.
                    # A dedicated thread writes them continuously to PortAudio,
                    # avoiding per-frame asyncio executor scheduling jitter.
                    frame_bytes = int(self.OUTPUT_RATE * 0.08) * 2
                    while not self._stop_event.is_set():
                        item = await speaker_queue.get()

                        if not self._active.is_set():
                            speaker_buffer.clear()
                            continue

                        if item is None:
                            if speaker_buffer:
                                tail = bytes(speaker_buffer)
                                speaker_buffer.clear()
                                tail = tail.ljust(frame_bytes, b"\\x00")
                                self.status_changed.emit("JARVIS SPEAKING")
                                await queue_playback(tail)
                            self.status_changed.emit("LISTENING")
                            continue

                        speaker_buffer.extend(item)
                        while len(speaker_buffer) >= frame_bytes:
                            pcm = bytes(speaker_buffer[:frame_bytes])
                            del speaker_buffer[:frame_bytes]
                            self.status_changed.emit("JARVIS SPEAKING")
                            await queue_playback(pcm)

                async def monitor_idle():
                    while not self._stop_event.is_set():
                        await asyncio.sleep(0.25)
                        if (self._active.is_set() and
                                time.monotonic() - self._last_activity >= self.idle_sleep_seconds):
                            self._active.clear()
                            pre_roll.clear()
                            while not speaker_queue.empty():
                                try:
                                    speaker_queue.get_nowait()
                                except asyncio.QueueEmpty:
                                    break
                            while not mic_queue.empty():
                                try:
                                    mic_queue.get_nowait()
                                except asyncio.QueueEmpty:
                                    break
                            wake_model.reset()
                            self.status_changed.emit('SLEEP MODE · SAY "HEY JARVIS"')

                async def keep_session_alive():
                    # The Live API may close an otherwise healthy WebSocket when
                    # it receives no client messages while local wake-word detection
                    # is running. Send a short SILENCE frame periodically; never send
                    # microphone audio to Gemini until the local wake word activates.
                    silence = b"\x00" * (self.CHUNK_FRAMES * 2)
                    while not self._stop_event.is_set():
                        if not self._active.is_set():
                            await session.send_realtime_input(
                                audio={"data": silence, "mime_type": "audio/pcm"}
                            )
                        await asyncio.sleep(15)

                async def stop_watcher():
                    while not self._stop_event.is_set():
                        await asyncio.sleep(0.1)
                    raise _StopRequested()

                tasks = [
                    asyncio.create_task(capture_microphone()),
                    asyncio.create_task(send_microphone()),
                    asyncio.create_task(receive_gemini()),
                    asyncio.create_task(play_speaker()),
                    asyncio.create_task(monitor_idle()),
                    asyncio.create_task(keep_session_alive()),
                    asyncio.create_task(stop_watcher()),
                ]
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    if not task.cancelled() and task.exception():
                        raise task.exception()
        finally:
            self._session = None
            playback_queue_ref = locals().get("playback_queue")
            speaker_thread_ref = locals().get("speaker_thread")
            if playback_queue_ref is not None:
                try:
                    playback_queue_ref.put_nowait(None)
                except Exception:
                    pass
            if speaker_thread_ref is not None and speaker_thread_ref.is_alive():
                speaker_thread_ref.join(timeout=1.0)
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
