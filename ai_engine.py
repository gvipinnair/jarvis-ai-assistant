
"""JARVIS Gemini AI Engine - Non-blocking Qt worker."""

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

        self.api_key = os.getenv("GEMINI_API_KEY")
        self.model_name = "gemini-3.5-flash-lite"

        self.client = None
        self.history = []

        self._stopping = threading.Event()

    @Slot()
    def initialize(self):
        """Initialize Gemini without blocking the Qt event loop."""

        try:
            if not self.api_key:
                raise ValueError(
                    "GEMINI_API_KEY missing from .env"
                )

            self.client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(
                    timeout=30000
                ),
            )

            self.status_changed.emit(
                "Gemini connected successfully."
            )

        except Exception as exc:
            self.error.emit(
                f"Gemini initialization failed: {exc}"
            )

    @Slot(str)
    def submit(self, question):
        """Process a question in the dedicated AI thread."""

        if self._stopping.is_set():
            return

        if self.client is None:
            self.error.emit(
                "Gemini is not initialized. Check API key and connection."
            )
            return

        question = question.strip()

        if not question:
            return

        try:
            self.status_changed.emit(
                "Gemini is thinking..."
            )

            contents = []

            for item in self.history:
                contents.append(
                    types.Content(
                        role=item["role"],
                        parts=[
                            types.Part.from_text(
                                text=item["text"]
                            )
                        ],
                    )
                )

            contents.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text=question
                        )
                    ],
                )
            )

            response = self.client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=(
                        "You are JARVIS, a helpful personal AI "
                        "assistant. Address the user as Boss. "
                        "Give accurate, concise and natural "
                        "spoken answers."
                    ),
                    temperature=0.4,
                    max_output_tokens=300,
                ),
            )

            answer = (response.text or "").strip()

            if not answer:
                raise RuntimeError(
                    "Gemini returned an empty response."
                )

            self.history.append(
                {
                    "role": "user",
                    "text": question,
                }
            )

            self.history.append(
                {
                    "role": "model",
                    "text": answer,
                }
            )

            self.history = self.history[-12:]

            self.status_changed.emit(
                "Gemini response received."
            )

            self.response_ready.emit(answer)

        except Exception as exc:

            self.error.emit(
                f"{type(exc).__name__}: {exc}"
            )

    def stop(self):
        """Prevent new requests during shutdown."""

        self._stopping.set()
