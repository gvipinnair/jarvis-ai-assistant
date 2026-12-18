"""JARVIS futuristic PySide6 desktop interface."""

from __future__ import annotations

import math
import sys

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ai_engine import GeminiWorker
from voice_engine import VoiceWorker


class Reactor(QWidget):
    """Animated neon-purple reactor/orb. Its glow changes with assistant state."""

    PALETTES = {
        "standby": ("#8b5cf6", "#312e81"),
        "listening": ("#22d3ee", "#164e63"),
        "thinking": ("#c084fc", "#6b21a8"),
        "speaking": ("#f0abfc", "#86198f"),
        "sleep": ("#64748b", "#1e293b"),
        "error": ("#fb7185", "#881337"),
    }

    def __init__(self):
        super().__init__()
        self.setMinimumSize(280, 280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.phase = 0
        self.state = "standby"
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(35)

    def set_state(self, state):
        state = (state or "").lower()
        if "think" in state:
            self.state = "thinking"
        elif "speak" in state or "respond" in state:
            self.state = "speaking"
        elif "sleep" in state or "standby" in state or "stopped" in state:
            self.state = "sleep" if "sleep" in state else "standby"
        elif "error" in state or "fail" in state:
            self.state = "error"
        elif "online" in state or "listen" in state or "ready" in state:
            self.state = "listening"
        self.update()

    def _tick(self):
        self.phase = (self.phase + 2) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height()) - 30
        cx = self.width() / 2
        cy = self.height() / 2
        radius = max(40, side / 2 - 10)
        glow, dark = self.PALETTES[self.state]

        gradient = QRadialGradient(cx, cy, radius)
        gradient.setColorAt(0.0, QColor(glow))
        gradient.setColorAt(0.38, QColor(dark))
        gradient.setColorAt(1.0, QColor(5, 8, 24, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(int(cx - radius), int(cy - radius), int(radius * 2), int(radius * 2))

        for inset, width, alpha in ((2, 2.4, 220), (15, 1.4, 150), (31, 1.0, 90)):
            color = QColor(glow)
            color.setAlpha(alpha)
            painter.setPen(QPen(color, width))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(
                int(cx - radius + inset),
                int(cy - radius + inset),
                int((radius - inset) * 2),
                int((radius - inset) * 2),
            )

        arc_color = QColor("#f5d0fe")
        painter.setPen(QPen(arc_color, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(
            int(cx - radius + 8),
            int(cy - radius + 8),
            int((radius - 8) * 2),
            int((radius - 8) * 2),
            self.phase * 16,
            82 * 16,
        )
        painter.setPen(QPen(QColor(glow), 1.4))
        for i in range(48):
            angle = math.radians(i * 7.5 + self.phase * 0.35)
            inner = radius + 5
            outer = inner + (8 if i % 4 == 0 else 3)
            x1 = cx + math.cos(angle) * inner
            y1 = cy + math.sin(angle) * inner
            x2 = cx + math.cos(angle) * outer
            y2 = cy + math.sin(angle) * outer
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))

        painter.setPen(QColor("#ffffff"))
        painter.setFont(QFont("Segoe UI", 22, QFont.Weight.DemiBold))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "J.A.R.V.I.S.")


class InfoTile(QFrame):
    def __init__(self, eyebrow, value):
        super().__init__()
        self.setObjectName("infoTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        top = QLabel(eyebrow.upper())
        top.setObjectName("tileEyebrow")
        self.value = QLabel(value)
        self.value.setObjectName("tileValue")
        layout.addWidget(top)
        layout.addWidget(self.value)


class JarvisWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("JARVIS · Personal AI")
        self.resize(900, 820)
        self.setMinimumSize(650, 680)

        self.voice_thread = None
        self.voice_worker = None
        self.ai_thread = None
        self.ai_worker = None
        self._closing = False

        self.setStyleSheet("""
            QMainWindow, QWidget {
                background: #070817;
                color: #eeeaff;
                font-family: "Segoe UI";
            }
            QLabel { color: #eeeaff; }
            QLabel#brand { color: #f5d0fe; font-size: 25px; font-weight: 700; letter-spacing: 5px; }
            QLabel#subtitle { color: #8b8ba8; font-size: 10px; letter-spacing: 3px; }
            QLabel#status { color: #d8b4fe; font-size: 12px; font-weight: 700; letter-spacing: 2px; }
            QLabel#message { color: #e9e5ff; font-size: 15px; padding: 8px 24px; }
            QLabel#hint { color: #8585a6; font-size: 11px; }
            QFrame#infoTile {
                background: #111329;
                border: 1px solid #29264d;
                border-radius: 14px;
            }
            QLabel#tileEyebrow { color: #8585a6; font-size: 9px; letter-spacing: 2px; }
            QLabel#tileValue { color: #e9d5ff; font-size: 13px; font-weight: 600; }
            QPushButton {
                background: #21183d;
                color: #f3e8ff;
                border: 1px solid #8b5cf6;
                border-radius: 12px;
                padding: 13px 24px;
                font-size: 12px;
                font-weight: 700;
                letter-spacing: 1px;
            }
            QPushButton:hover { background: #38245e; border-color: #c084fc; }
            QPushButton:disabled { color: #5d5873; background: #151426; border-color: #34304b; }
            QPushButton#stopButton { background: #24172d; border-color: #9d4edd; }
        """)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(34, 26, 34, 28)
        root.setSpacing(14)

        header = QHBoxLayout()
        brand_col = QVBoxLayout()
        brand = QLabel("J.A.R.V.I.S.")
        brand.setObjectName("brand")
        subtitle = QLabel("PERSONAL ARTIFICIAL INTELLIGENCE")
        subtitle.setObjectName("subtitle")
        brand_col.addWidget(brand)
        brand_col.addWidget(subtitle)
        header.addLayout(brand_col)
        header.addStretch()
        self.status = QLabel("SYSTEM STANDBY")
        self.status.setObjectName("status")
        header.addWidget(self.status, alignment=Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)

        self.reactor = Reactor()
        root.addWidget(self.reactor, 1)

        self.message = QLabel('Hello, Boss. Say "Hey Jarvis" whenever you want to talk.')
        self.message.setObjectName("message")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setMinimumHeight(54)
        root.addWidget(self.message)

        self.transcript = QLabel("VOICE INTERFACE · ENGLISH · தமிழ் · മലയാളം")
        self.transcript.setObjectName("hint")
        self.transcript.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.transcript)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        tiles.addWidget(InfoTile("Voice languages", "English · Tamil · Malayalam"))
        tiles.addWidget(InfoTile("Wake phrase", '"Hey Jarvis" or "Jarvis"'))
        tiles.addWidget(InfoTile("Auto sleep", "After 5 minutes"))
        root.addLayout(tiles)

        controls = QHBoxLayout()
        controls.setSpacing(12)
        self.start_button = QPushButton("▶   START LISTENING")
        self.stop_button = QPushButton("■   STOP / SLEEP")
        self.stop_button.setObjectName("stopButton")
        self.start_button.clicked.connect(self.start_listening)
        self.stop_button.clicked.connect(self.stop_listening)
        self.stop_button.setEnabled(False)
        controls.addWidget(self.start_button)
        controls.addWidget(self.stop_button)
        root.addLayout(controls)

        footer = QLabel("JARVIS  ·  ALWAYS READY WHEN YOU NEED ME")
        footer.setObjectName("hint")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(footer)
        self.setCentralWidget(central)

    def _set_status(self, value):
        value = str(value or "READY").upper()
        self.status.setText(value[:42])
        self.reactor.set_state(value)

    def start_listening(self):
        if self.voice_thread is not None:
            return

        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self._set_status("STARTING")
        self.message.setText("Starting the AI engine and loading speech recognition...")

        if self.ai_thread is None:
            self.ai_thread = QThread(self)
            self.ai_worker = GeminiWorker()
            self.ai_worker.moveToThread(self.ai_thread)
            self.ai_thread.started.connect(self.ai_worker.initialize)
            self.ai_worker.status_changed.connect(self._on_ai_status)
            self.ai_worker.response_ready.connect(self.on_ai_response)
            self.ai_worker.error.connect(self.on_ai_error)
            self.ai_thread.finished.connect(self.ai_worker.deleteLater)
            self.ai_thread.start()

        self.voice_thread = QThread(self)
        self.voice_worker = VoiceWorker(
            device_index=int(__import__("os").getenv("JARVIS_MIC_DEVICE", "1")),
            model_size=__import__("os").getenv("WHISPER_MODEL", "base"),
            idle_sleep_seconds=int(__import__("os").getenv("JARVIS_IDLE_SLEEP_SECONDS", "300")),
            wake_word=__import__("os").getenv("JARVIS_WAKE_WORD", "jarvis"),
        )
        self.voice_worker.moveToThread(self.voice_thread)
        self.voice_thread.started.connect(self.voice_worker.run)
        self.voice_worker.status_changed.connect(self._on_voice_status)
        self.voice_worker.transcript_ready.connect(self.show_transcript)
        self.voice_worker.transcript_ready.connect(self.ai_worker.submit)
        self.voice_worker.woke_up.connect(self.on_wake)
        self.voice_worker.went_to_sleep.connect(self.on_sleep)
        self.voice_worker.error.connect(self.show_error)
        self.voice_worker.finished.connect(self.voice_thread.quit)
        self.voice_worker.finished.connect(self.voice_worker.deleteLater)
        self.voice_thread.finished.connect(self.on_listener_stopped)
        self.voice_thread.start()

    def show_transcript(self, text):
        self.transcript.setText(f'YOU SAID  ·  {text}')
        self._set_status("THINKING")
        self.message.setText("One moment, Boss...")

    def on_ai_response(self, answer):
        self._set_status("JARVIS SPEAKING")
        self.message.setText(answer)
        if self.voice_worker is not None:
            self.voice_worker.queue_speech(answer)

    def on_ai_error(self, error):
        self._set_status("AI ERROR")
        self.message.setText(str(error))
        if self.voice_worker is not None:
            self.voice_worker.cancel_ai_request(error)

    def _on_ai_status(self, status):
        if self.voice_worker is None and "ONLINE" in str(status).upper():
            self._set_status("AI READY")

    def _on_voice_status(self, status):
        self._set_status(status)

    def on_wake(self):
        self._set_status("LISTENING")
        self.message.setText("Yes, Boss. I'm listening.")
        
    def on_sleep(self):
        self._set_status("SLEEP MODE")
        self.message.setText('I am resting. Say "Hey Jarvis" whenever you need me.')

    def show_error(self, message):
        self._set_status("VOICE ERROR")
        self.message.setText(str(message))

    def stop_listening(self):
        if self.voice_worker is not None:
            self._set_status("STOPPING")
            self.message.setText("Stopping microphone listener...")
            self.voice_worker.stop()
        else:
            self._set_status("SLEEP MODE")
            self.message.setText('Voice listener is stopped. Press "START LISTENING" to restart.')

    def on_listener_stopped(self):
        self.voice_thread = None
        self.voice_worker = None
        self.start_button.setEnabled(not self._closing)
        self.stop_button.setEnabled(False)
        if not self._closing:
            self._set_status("SLEEP MODE")
            self.message.setText("Voice listener stopped.")

    def closeEvent(self, event):
        self._closing = True
        if self.voice_worker is not None:
            self.voice_worker.stop()
        if self.voice_thread is not None:
            self.voice_thread.quit()
            if not self.voice_thread.wait(12000):
                self._closing = False
                event.ignore()
                self.message.setText("Voice engine is still stopping. Please close again in a moment.")
                return

        if self.ai_worker is not None:
            self.ai_worker.stop()
        if self.ai_thread is not None:
            self.ai_thread.quit()
            if not self.ai_thread.wait(35000):
                self._closing = False
                event.ignore()
                self.message.setText("AI request is still finishing. Please close again in a moment.")
                return
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = JarvisWindow()
    window.show()
    sys.exit(app.exec())
