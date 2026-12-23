"""Gemini Live speech-to-speech engine with local wake-word gating.

Microphone audio is processed locally by openWakeWord while JARVIS is asleep.
Audio is sent to Gemini only after the local "Hey Jarvis" detector activates.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import threading
import time
import wave
from pathlib import Path
from collections import deque
import numpy as np


def _prepare_local_ack(output_rate: int) -> bytes | None:
    """Create/load a tiny offline Windows SAPI acknowledgement as PCM16 mono."""
    if os.name != "nt":
        return None
    cache_dir = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "JARVIS" / "cache"
    cache_file = cache_dir / "wake_ack.wav"
    try:
        if not cache_file.exists() or cache_file.stat().st_size < 44:
            cache_dir.mkdir(parents=True, exist_ok=True)
            escaped_path = str(cache_file).replace("'", "''")
            script = (
                "$ErrorActionPreference='Stop'; "
                "Add-Type -AssemblyName System.Speech; "
                "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.SetOutputToWaveFile('{escaped_path}'); "
                "$s.Speak('Yes Boss, I am listening'); $s.Dispose()"
            )
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass", "-Command", script],
                check=True, capture_output=True, timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        with wave.open(str(cache_file), "rb") as wav:
            channels, width, source_rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
            frames = wav.readframes(wav.getnframes())
        if width != 2 or channels not in (1, 2):
            raise ValueError("Expected 16-bit mono/stereo PCM from Windows SAPI")
        samples = np.frombuffer(frames, dtype=np.int16)
        if channels == 2:
            samples = samples.reshape(-1, 2).astype(np.int32).mean(axis=1).astype(np.int16)
        if source_rate != output_rate and samples.size:
            new_length = max(1, round(samples.size * output_rate / source_rate))
            samples = np.interp(
                np.linspace(0, samples.size - 1, new_length),
                np.arange(samples.size), samples,
            ).astype(np.int16)
        return samples.tobytes()
    except Exception as exc:
        print(f"[JARVIS] Offline wake acknowledgement unavailable: {type(exc).__name__}: {exc}")
        return None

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
        # Pin playback to the tested TV/speaker device; Windows default output can differ.
        self.output_device_index = int(os.getenv("JARVIS_SPEAKER_DEVICE", "3"))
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
            print(f"[JARVIS] Opening speaker output device {self.output_device_index} at {self.OUTPUT_RATE} Hz, mono PCM16...")
            output_stream = await asyncio.to_thread(
                audio.open, format=pyaudio.paInt16, channels=1,
                rate=self.OUTPUT_RATE, output=True,
                output_device_index=self.output_device_index,
                frames_per_buffer=960,
            )

            self._stage = "preparing offline wake acknowledgement"
            local_ack_pcm = await asyncio.to_thread(_prepare_local_ack, self.OUTPUT_RATE)
            if local_ack_pcm:
                print("[JARVIS] Offline acknowledgement cached and ready.")
            else:
                print("[JARVIS] Offline acknowledgement disabled; Gemini voice remains active.")

            self._stage = f"connecting to Gemini Live model {self.model}"
            print(f"[JARVIS] Connecting to Gemini Live ({self.model})...")
            async with client.aio.live.connect(model=self.model, config=config) as session:
                self._stage = "listening for Hey Jarvis"
                print("[JARVIS] Gemini Live connected. Waiting for Hey Jarvis.")
                self._session = session
                mic_queue = asyncio.Queue(maxsize=12)
                speaker_queue = asyncio.Queue(maxsize=100)
                ack_queue = asyncio.Queue(maxsize=1)
                ack_muted = threading.Event()
                speaker_buffer = bytearray()
                pre_roll = deque(maxlen=12)  # retain up to 960 ms around wake phrase
                wake_detected_at = None
                first_gemini_audio = False
                self._last_activity = time.monotonic()
                self._active.clear()
                self.status_changed.emit('STANDBY · SAY "HEY JARVIS"')

                async def capture_microphone():
                    nonlocal wake_detected_at, first_gemini_audio
                    while not self._stop_event.is_set():
                        pcm = await asyncio.to_thread(
                            input_stream.read, self.CHUNK_FRAMES,
                            exception_on_overflow=False,
                        )
                        # Drop speaker loopback while the local acknowledgement plays.
                        if ack_muted.is_set():
                            continue
                        if not self._active.is_set():
                            pre_roll.append(pcm)
                            prediction = await asyncio.to_thread(
                                wake_model.predict,
                                np.frombuffer(pcm, dtype=np.int16),
                            )
                            score = max(prediction.values()) if prediction else 0.0
                            if score >= float(os.getenv("JARVIS_WAKE_THRESHOLD", "0.45")):
                                wake_detected_at = time.monotonic()
                                first_gemini_audio = False
                                print(f"[JARVIS] Wake word detected (score={score:.3f}).")
                                self._active.set()
                                self._last_activity = wake_detected_at
                                self.status_changed.emit("LISTENING")
                                for old_pcm in list(pre_roll):
                                    await mic_queue.put({"data": old_pcm, "mime_type": "audio/pcm;rate=16000"})
                                pre_roll.clear()
                                if local_ack_pcm:
                                    ack_muted.set()
                                    try:
                                        ack_queue.put_nowait(local_ack_pcm)
                                    except asyncio.QueueFull:
                                        ack_muted.clear()
                        else:
                            if mic_queue.full():
                                try:
                                    mic_queue.get_nowait()
                                except asyncio.QueueEmpty:
                                    pass
                            await mic_queue.put({"data": pcm, "mime_type": "audio/pcm;rate=16000"})

                send_lock = asyncio.Lock()

                async def send_microphone():
                    while not self._stop_event.is_set():
                        packet = await mic_queue.get()
                        if self._active.is_set():
                            async with send_lock:
                                await session.send_realtime_input(audio=packet)

                async def receive_gemini():
                    nonlocal first_gemini_audio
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
                                        if not first_gemini_audio and wake_detected_at is not None:
                                            elapsed = time.monotonic() - wake_detected_at
                                            print(f"[JARVIS] First Gemini audio arrived {elapsed:.2f}s after wake detection.")
                                            first_gemini_audio = True
                                        print(f"[JARVIS] Gemini audio received: {len(data.data)} bytes ({getattr(data, 'mime_type', 'unknown format')}).")
                                        await speaker_queue.put(bytes(data.data))
                            outgoing = getattr(content, "output_transcription", None)
                            if outgoing and getattr(outgoing, "text", None):
                                print(f"[JARVIS] Gemini reply: {outgoing.text.strip()}")
                                self.transcript_ready.emit(outgoing.text.strip())

                async def play_speaker():
                    # Gemini may deliver uneven audio packet sizes. Buffer into
                    # consistent 40 ms PCM frames to prevent speaker underruns.
                    frame_bytes = int(self.OUTPUT_RATE * 0.04) * 2
                    while not self._stop_event.is_set():
                        try:
                            local_ack = ack_queue.get_nowait()
                        except asyncio.QueueEmpty:
                            local_ack = None
                        if local_ack is not None:
                            speaker_buffer.clear()
                            self.status_changed.emit("JARVIS SPEAKING")
                            print("[JARVIS] Playing cached offline acknowledgement.")
                            ack_started = time.monotonic()
                            await asyncio.to_thread(output_stream.write, local_ack)
                            await asyncio.sleep(0.25)
                            ack_muted.clear()
                            print(f"[JARVIS] Local acknowledgement completed in {time.monotonic() - ack_started:.2f}s.")
                            continue

                        timed_out = False
                        try:
                            chunk = await asyncio.wait_for(speaker_queue.get(), timeout=0.04)
                            speaker_buffer.extend(chunk)
                        except asyncio.TimeoutError:
                            timed_out = True

                        if not self._active.is_set():
                            speaker_buffer.clear()
                            continue

                        while len(speaker_buffer) >= frame_bytes:
                            pcm = bytes(speaker_buffer[:frame_bytes])
                            del speaker_buffer[:frame_bytes]
                            self.status_changed.emit("JARVIS SPEAKING")
                            print(f"[JARVIS] Playing audio frame: {len(pcm)} bytes.")
                            await asyncio.to_thread(output_stream.write, pcm)

                        # Flush a final short packet after a brief quiet gap.
                        if timed_out and speaker_buffer:
                            pcm = bytes(speaker_buffer)
                            speaker_buffer.clear()
                            self.status_changed.emit("JARVIS SPEAKING")
                            await asyncio.to_thread(output_stream.write, pcm)

                        if self._active.is_set() and speaker_queue.empty() and not speaker_buffer:
                            self.status_changed.emit("LISTENING")

                async def monitor_idle():
                    while not self._stop_event.is_set():
                        await asyncio.sleep(0.25)
                        if (self._active.is_set() and
                                time.monotonic() - self._last_activity >= self.idle_sleep_seconds):
                            self._active.clear()
                            ack_muted.clear()
                            wake_detected_at = None
                            pre_roll.clear()
                            while not ack_queue.empty():
                                try:
                                    ack_queue.get_nowait()
                                except asyncio.QueueEmpty:
                                    break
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
                    # Gemini Live expects the PCM sample rate in the MIME type.
                    # Send valid 16 kHz silence often enough to prevent the server
                    # from treating the locally gated standby period as inactivity.
                    silence = b"\x00" * (self.CHUNK_FRAMES * 2)
                    while not self._stop_event.is_set():
                        if not self._active.is_set():
                            async with send_lock:
                                await session.send_realtime_input(
                                    audio={"data": silence, "mime_type": "audio/pcm;rate=16000"}
                                )
                        await asyncio.sleep(3)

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
