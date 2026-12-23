"""OpenAI-powered JARVIS brain with screen understanding and guarded desktop control."""

from __future__ import annotations

import base64
import json
import os
import re
import threading

from dotenv import load_dotenv
from openai import OpenAI
from PySide6.QtCore import QObject, Signal, Slot

from screen_control import capture_screen, execute_action

load_dotenv()

SYSTEM_PROMPT = """You are JARVIS, the user's personal desktop companion.
Speak naturally, warmly and concisely, like a capable human assistant.
Address the user as Boss occasionally, not in every sentence.
Reply in the same language the user speaks: English, Tamil or Malayalam.
For Tamil and Malayalam, use native script unless the user uses transliteration.
Keep voice answers concise and easy to say aloud. Avoid markdown, tables and
long lists unless requested. Use conversation history to understand follow-ups.
Never claim to have performed a computer action unless a connected tool confirms it.
You can inspect the desktop only when the user explicitly asks you to do so.
"""

SCREEN_PROMPT = """You are JARVIS, a careful Windows desktop assistant.
Inspect the supplied screenshot and the user's request. Return only a JSON object
with exactly two keys: "reply" (string) and "action" (object).
For no action, use {"type":"none"}.
Supported actions:
- open_app: {"type":"open_app","app":"Chrome|Notepad|Calculator|VSCode|Explorer"}
- click: {"type":"click","x":integer,"y":integer}
- type_text: {"type":"type_text","text":"..."}
- hotkey: {"type":"hotkey","keys":"Ctrl+C|Ctrl+V|Ctrl+X|Ctrl+S|Ctrl+Z|Ctrl+A|Ctrl+F|Alt+Tab|Win+D|Ctrl+Shift+Esc"}
- scroll: {"type":"scroll","direction":"up|down","amount":integer}
Only select an action when the user clearly asks you to perform it.
Use coordinates from the screenshot for clicks.
Never attempt deletion, purchases, payments, sending messages, submitting forms,
or changing security settings. Do not invent shell commands or scripts.
If the request is only to describe, read, or explain the screen, action must be none.
Be concise. The application will ask the user to confirm every non-empty action.
"""


class OpenAIWorker(QObject):
    response_ready = Signal(str)
    error = Signal(str)
    status_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.model_name = os.getenv("OPENAI_MODEL", "gpt-6-luna").strip()
        self.client = None
        self.history = []
        self.pending_questions = []
        self.pending_action = None
        self._stopping = threading.Event()

    @Slot()
    def initialize(self):
        try:
            if not self.api_key:
                raise ValueError(
                    "OPENAI_API_KEY is missing. Add your OpenAI API key to .env."
                )

            self.client = OpenAI(
                api_key=self.api_key,
                timeout=45.0,
                max_retries=2,
            )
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
        if self._stopping.is_set():
            return

        question = (question or "").strip()
        if not question:
            return

        if self.client is None:
            self.pending_questions.append(question)
            self.status_changed.emit("WAITING FOR OPENAI")
            return

        normalized = re.sub(r"[^a-z ]", "", question.lower()).strip()

        if self.pending_action is not None:
            if normalized in {"confirm", "yes", "yes confirm", "do it", "go ahead"}:
                action = self.pending_action
                self.pending_action = None
                try:
                    result = execute_action(action)
                    self.response_ready.emit(result)
                except Exception as exc:
                    self.error.emit(f"Desktop action failed: {exc}")
                return

            if normalized in {"cancel", "no", "dont", "don't", "stop"}:
                self.pending_action = None
                self.response_ready.emit(
                    "No problem, Boss. I cancelled that action."
                )
                return

            self.pending_action = None

        try:
            self.status_changed.emit("THINKING")
            if self._is_screen_request(question):
                self._handle_screen_request(question)
            else:
                self._answer_chat(question)
        except Exception as exc:
            self.error.emit(f"{type(exc).__name__}: {exc}")

    @staticmethod
    def _is_screen_request(question: str) -> bool:
        text = question.lower()
        triggers = (
            "on my screen", "look at my screen", "see my screen",
            "what is on the screen", "what's on the screen", "read my screen",
            "screen right now", "click ", "type ", "press ", "scroll ",
            "open chrome", "open notepad", "open calculator", "open vscode",
            "open visual studio code", "open file explorer",
        )
        return any(trigger in text for trigger in triggers)

    def _handle_screen_request(self, question: str):
        self.status_changed.emit("ANALYSING SCREEN")
        screenshot = capture_screen()
        image_data = base64.b64encode(screenshot).decode("ascii")

        response = self.client.responses.create(
            model=self.model_name,
            instructions=SCREEN_PROMPT,
            input=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "User request: " + question,
                        },
                        {
                            "type": "input_image",
                            "image_url": "data:image/png;base64," + image_data,
                        },
                    ],
                }
            ],
            text={"format": {"type": "json_object"}},
            max_output_tokens=500,
        )

        raw = (response.output_text or "").strip()
        if not raw:
            raise RuntimeError("OpenAI returned an empty screen-analysis response.")

        result = json.loads(raw)
        reply = str(result.get("reply", "I have checked your screen."))
        action = result.get("action") or {"type": "none"}

        if not isinstance(action, dict):
            action = {"type": "none"}

        if str(action.get("type", "none")).lower() != "none":
            self.pending_action = action
            self.response_ready.emit(
                reply + " I can do that now. Say 'confirm' to proceed or 'cancel' to stop."
            )
        else:
            self.response_ready.emit(reply)
            self.status_changed.emit("READY")

    def _answer_chat(self, question: str):
        conversation = self.history[-20:] + [
            {"role": "user", "content": question}
        ]

        response = self.client.responses.create(
            model=self.model_name,
            instructions=SYSTEM_PROMPT,
            input=conversation,
            max_output_tokens=450,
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

    def stop(self):
        self._stopping.set()
        self.pending_action = None
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
