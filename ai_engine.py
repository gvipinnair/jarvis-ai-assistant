"""OpenAI-powered JARVIS brain, running outside the GUI thread."""

from __future__ import annotations

import os
import threading

from dotenv import load_dotenv
from openai import OpenAI
from PySide6.QtCore import QObject, Signal, Slot

load_dotenv()

SYSTEM_PROMPT = """You are JARVIS, the user's personal desktop companion.
Speak naturally, warmly and concisely, like a capable human assistant.
Address the user as Boss occasionally, not in every sentence.
Reply in the same language the user speaks: English, Tamil or Malayalam.
For Tamil and Malayalam, use native script unless the user uses transliteration.
Keep voice answers concise and easy to say aloud. Avoid markdown, tables and
long lists unless requested. Use conversation history to understand follow-ups.
Never claim to have performed a computer action unless a connected tool confirms it.
You do not currently have permission to control the computer; explain this honestly
when asked to perform an action that has not been implemented."""

class OpenAIWorker(QObject):
    response_ready = Signal(str)
    error = Signal(str)
    status_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.model_name = os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip()
        self.client = None
        self.history = []
        self.pending_questions = []
        self._stopping = threading.Event()

    @Slot()
    def initialize(self):
        try:
            if not self.api_key:
                raise ValueError("OPENAI_API_KEY is missing. Add your OpenAI API key to .env.")
            self.client = OpenAI(api_key=self.api_key, timeout=45.0, max_retries=2)
            self.status_changed.emit(f"OPENAI ONLINE · {self.model_name}")
            pending = self.pending_questions[:]
            self.pending_questions.clear()
            for question in pending:
                if self._stopping.is_set():
                    break
                self.submit(question)
        except Exception as exc:
            self.error.emit(f"OpenAI initialization failed: {exc}")

    @Slot(str)
    def submit(self, question: str):
        question = (question or "").strip()
        if not question or self._stopping.is_set():
            return
        if self.client is None:
            self.pending_questions.append(question)
            self.status_changed.emit("WAITING FOR OPENAI")
            return
        try:
            self.status_changed.emit("THINKING")
            conversation = self.history[-20:] + [{"role": "user", "content": question}]
            response = self.client.responses.create(
                model=self.model_name,
                instructions=SYSTEM_PROMPT,
                input=conversation,
                max_output_tokens=350,
            )
            answer = (response.output_text or "").strip()
            if not answer:
                raise RuntimeError("OpenAI returned an empty response.")
            if self._stopping.is_set():
                return
            self.history.extend([
                {"role": "user", "content": question},
                {"role": "assistant", "content": answer},
            ])
            self.history = self.history[-20:]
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
