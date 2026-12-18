"""Gemini-powered JARVIS brain, running outside the GUI thread."""

from __future__ import annotations

import os
import threading

from dotenv import load_dotenv
from google import genai
from google.genai import types
from PySide6.QtCore import QObject, Signal, Slot

load_dotenv()


class GeminiWorker(QObject):
    response_ready = Signal(str)
    error = Signal(str)
    status_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        self.client = None
        self.history = []
        self._stopping = threading.Event()

    @Slot()
    def initialize(self):
        try:
            if not self.api_key:
                raise ValueError(
                    "GEMINI_API_KEY is missing. Add your key to the .env file."
                )

            self.client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=30000),
            )
            self.status_changed.emit(f"JARVIS AI ONLINE · {self.model_name}")
        except Exception as exc:
            self.error.emit(f"Gemini initialization failed: {exc}")

    @Slot(str)
    def submit(self, question: str):
        if self._stopping.is_set():
            return

        question = (question or "").strip()
        if not question:
            return

        if self.client is None:
            self.error.emit(
                "Gemini is not connected. Check GEMINI_API_KEY in your .env file."
            )
            return

        try:
            self.status_changed.emit("THINKING")

            contents = [
                types.Content(
                    role=item["role"],
                    parts=[types.Part.from_text(text=item["text"])],
                )
                for item in self.history
            ]
            contents.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=question)],
                )
            )

            response = self.client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=(
                        "You are JARVIS, a capable, warm, concise desktop AI assistant. "
                        "Address the user as Boss when it feels natural. "
                        "Reply in the same language the user speaks: English, Tamil, "
                        "or Malayalam. For Tamil and Malayalam, use the correct native "
                        "script unless the user speaks in transliteration. "
                        "Keep spoken answers natural and avoid markdown tables or "
                        "long lists unless the user asks for detail. Never claim to "
                        "have performed a computer action unless a connected tool "
                        "actually confirms it."
                    ),
                    temperature=0.35,
                    max_output_tokens=450,
                ),
            )

            answer = (response.text or "").strip()
            if not answer:
                raise RuntimeError("Gemini returned an empty response.")

            if self._stopping.is_set():
                return

            self.history.extend(
                [
                    {"role": "user", "text": question},
                    {"role": "model", "text": answer},
                ]
            )
            self.history = self.history[-12:]
            self.response_ready.emit(answer)
            self.status_changed.emit("READY")
        except Exception as exc:
            self.error.emit(f"{type(exc).__name__}: {exc}")

    def stop(self):
        self._stopping.set()
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
