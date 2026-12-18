"""Gemini-powered JARVIS brain with opt-in screen understanding and guarded desktop control."""

from __future__ import annotations

import json
import os
import re
import threading

from dotenv import load_dotenv
from google import genai
from google.genai import types
from PySide6.QtCore import QObject, Signal, Slot

from screen_control import capture_screen, execute_action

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
        self.pending_questions = []
        self.pending_action = None
        self._stopping = threading.Event()

    @Slot()
    def initialize(self):
        try:
            if not self.api_key:
                raise ValueError("GEMINI_API_KEY is missing. Add your key to the .env file.")
            self.client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=30000),
            )
            self.status_changed.emit(f"JARVIS AI ONLINE · {self.model_name}")
            pending = self.pending_questions[:]
            self.pending_questions.clear()
            for question in pending:
                if self._stopping.is_set():
                    break
                self.submit(question)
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
            self.pending_questions.append(question)
            self.status_changed.emit("WAITING FOR GEMINI")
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
                self.response_ready.emit("No problem, Boss. I cancelled that action.")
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
        prompt = (
            "You are JARVIS controlling a Windows desktop. Inspect the attached current "
            "screenshot and the user's request. Return ONLY valid JSON with exactly "
            'these keys: {"reply": string, "action": object}. '
            'For no action use {"type":"none"}. Supported action types: '
            'open_app with app; click with integer x,y; type_text with text; '
            'hotkey with keys; scroll with direction and amount. '
            "Only choose an action when the user clearly requested it. For a click, "
            "use coordinates from the screenshot image. For open_app, app must be one "
            "of Chrome, Notepad, Calculator, VSCode, Explorer. For hotkey use only "
            "Ctrl+C, Ctrl+V, Ctrl+X, Ctrl+S, Ctrl+Z, Ctrl+A, Ctrl+F, Alt+Tab, "
            "Win+D, Ctrl+Shift+Esc. Do not create commands, scripts, or shell actions. "
            "Never attempt deletion, purchases, payments, sending messages, submitting "
            "forms, or changing security settings. If the user asks for a risky action, "
            "explain that it is not supported and return action type none. "
            "If the request is only to describe/read/explain the screen, action is none. "
            "Be concise. User request: " + question
        )
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=[
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(text=prompt),
                        types.Part.from_bytes(data=screenshot, mime_type="image/png"),
                    ],
                )
            ],
            config=types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=500,
                response_mime_type="application/json",
            ),
        )
        raw = (response.text or "").strip()
        raw = re.sub(r"^\`\`\`(?:json)?|\`\`\`$", "", raw, flags=re.IGNORECASE).strip()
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

    def _answer_chat(self, question: str):
        contents = [
            types.Content(
                role=item["role"],
                parts=[types.Part.from_text(text=item["text"])],
            )
            for item in self.history
        ]
        contents.append(
            types.Content(role="user", parts=[types.Part.from_text(text=question)])
        )
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You are JARVIS, the user's personal desktop companion. "
                    "Speak like a thoughtful, emotionally aware human conversation "
                    "partner: warm, relaxed, attentive, and naturally expressive, "
                    "never like a command-line tool or scripted chatbot. Understand "
                    "the meaning and intent behind each message. Use the conversation "
                    "history to resolve follow-up questions. Sometimes acknowledge "
                    "feelings or make a light, appropriate joke, but do not force humour "
                    "or pretend to have human feelings or experiences. Ask a short "
                    "clarifying question only when needed. Address the user as Boss "
                    "occasionally. Reply in the same language the user speaks: English, "
                    "Tamil, or Malayalam. Use native script unless the user uses "
                    "transliteration. Keep voice answers concise and natural. Never "
                    "claim to have performed a computer action unless a connected tool "
                    "confirms it."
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
        self.history.extend([
            {"role": "user", "text": question},
            {"role": "model", "text": answer},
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
