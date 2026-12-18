
import sys

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from voice_engine import VoiceWorker
from ai_engine import GeminiWorker


class Reactor(QWidget):

    def __init__(self):
        super().__init__()

        self.setMinimumSize(360, 360)
        self.phase = 0

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_phase)
        self.timer.start(40)

    def update_phase(self):
        self.phase = (self.phase + 2) % 360
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        side = min(self.width(), self.height()) - 36
        x = (self.width() - side) / 2
        y = (self.height() - side) / 2

        for inset, width in ((0, 3), (18, 2), (38, 1)):
            p.setPen(QPen(Qt.GlobalColor.cyan, width))
            p.drawEllipse(
                int(x + inset),
                int(y + inset),
                int(side - 2 * inset),
                int(side - 2 * inset),
            )

        p.setPen(QPen(Qt.GlobalColor.cyan, 2))
        p.drawArc(
            int(x + 8),
            int(y + 8),
            int(side - 16),
            int(side - 16),
            self.phase * 16,
            105 * 16,
        )

        p.setPen(Qt.GlobalColor.white)
        p.setFont(QFont("Segoe UI", 23, QFont.Weight.DemiBold))
        p.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignCenter,
            "J.A.R.V.I.S.",
        )


class JarvisWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("JARVIS")
        self.resize(620, 700)

        self.setStyleSheet("""
            QMainWindow, QWidget {
                background: #050d18;
                color: #bcefff;
            }

            QLabel {
                color: #bcefff;
            }

            QPushButton {
                background: #0b2638;
                color: #8feaff;
                border: 1px solid #16bfe5;
                border-radius: 8px;
                padding: 12px 22px;
                font-size: 14px;
            }

            QPushButton:hover {
                background: #12405a;
            }

            QPushButton:disabled {
                color: #527080;
                border-color: #294653;
            }
        """)

        self.voice_thread = None
        self.voice_worker = None

        # --------------------------------
        # GEMINI AI THREAD
        # --------------------------------

        self.ai_thread = QThread(self)
        self.ai_worker = GeminiWorker()

        self.ai_worker.moveToThread(self.ai_thread)

        # IMPORTANT: initialize(), not run()
        self.ai_thread.started.connect(
            self.ai_worker.initialize
        )

        self.ai_worker.response_ready.connect(
            self.on_ai_response
        )

        self.ai_worker.error.connect(
            self.on_ai_error
        )

        self.ai_worker.status_changed.connect(
            self.on_ai_status
        )

        self.ai_thread.finished.connect(
            self.ai_worker.deleteLater
        )

        self.ai_thread.start()

        # --------------------------------
        # GUI
        # --------------------------------

        self.status = QLabel("STANDBY")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setFont(
            QFont("Segoe UI", 12, QFont.Weight.Bold)
        )

        self.reactor = Reactor()

        self.message = QLabel(
            'Press "START LISTENING", then say "Jarvis".'
        )
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)

        self.start_button = QPushButton("START LISTENING")
        self.sleep_button = QPushButton("STOP / SLEEP")

        self.start_button.clicked.connect(
            self.start_listening
        )

        self.sleep_button.clicked.connect(
            self.stop_listening
        )

        layout = QVBoxLayout()
        layout.addWidget(self.status)
        layout.addWidget(self.reactor, 1)
        layout.addWidget(self.message)
        layout.addWidget(self.start_button)
        layout.addWidget(self.sleep_button)

        root = QWidget()
        root.setLayout(layout)
        self.setCentralWidget(root)

    # --------------------------------
    # START VOICE ENGINE
    # --------------------------------

    def start_listening(self):

        if self.voice_thread is not None:
            return

        self.start_button.setEnabled(False)
        self.status.setText("STARTING")
        self.message.setText(
            "Loading JARVIS voice engine..."
        )

        self.voice_thread = QThread(self)

        self.voice_worker = VoiceWorker(
            device_index=1,
            model_size="base",
            idle_sleep_seconds=300,
            wake_word="hey jarvis",
        )

        self.voice_worker.moveToThread(
            self.voice_thread
        )

        self.voice_thread.started.connect(
            self.voice_worker.run
        )

        # Voice signals
        self.voice_worker.status_changed.connect(
            self.status.setText
        )

        self.voice_worker.transcript_ready.connect(
            self.show_transcript
        )

        # Send recognized speech to Gemini
        self.voice_worker.transcript_ready.connect(
            self.ai_worker.submit
        )

        self.voice_worker.woke_up.connect(
            self.on_wake
        )

        self.voice_worker.went_to_sleep.connect(
            self.on_sleep
        )

        self.voice_worker.error.connect(
            self.show_error
        )

        self.voice_worker.finished.connect(
            self.voice_thread.quit
        )

        self.voice_worker.finished.connect(
            self.voice_worker.deleteLater
        )

        self.voice_thread.finished.connect(
            self.on_listener_stopped
        )

        self.voice_thread.start()

    # --------------------------------
    # DISPLAY RECOGNIZED TEXT
    # --------------------------------

    def show_transcript(self, text):

        self.status.setText("THINKING")
        self.message.setText(
            f'Boss said: "{text}"'
        )

    # --------------------------------
    # GEMINI RESPONSE
    # --------------------------------

    def on_ai_response(self, answer):

        self.status.setText("JARVIS RESPONDING")
        self.message.setText(
            f"JARVIS: {answer}"
        )

        if self.voice_worker is not None:
            self.voice_worker.queue_speech(answer)

    def on_ai_error(self, error):

        self.status.setText("AI ERROR")
        self.message.setText(
            f"Gemini error: {error}"
        )

        if self.voice_worker is not None:
            self.voice_worker.cancel_ai_request(error)

    def on_ai_status(self, status):

        if self.voice_worker is None:
            self.status.setText(status.upper())

    # --------------------------------
    # WAKE WORD
    # --------------------------------

    def on_wake(self):

        self.status.setText("ONLINE")
        self.message.setText(
            "Yes, Boss! I'm listening."
        )

    def on_sleep(self):

        self.status.setText("SLEEP MODE")
        self.message.setText(
            'JARVIS is resting. Say "Jarvis" to wake me.'
        )

    # --------------------------------
    # ERRORS
    # --------------------------------

    def show_error(self, message):

        self.status.setText("VOICE ERROR")
        self.message.setText(message)

    # --------------------------------
    # STOP LISTENING
    # --------------------------------

    def stop_listening(self):

        if self.voice_worker is not None:

            self.status.setText("STOPPING")
            self.voice_worker.stop()

            self.message.setText(
                "Stopping microphone listener..."
            )

        else:

            self.status.setText("SLEEP MODE")
            self.message.setText(
                'Voice listener stopped. Press "START LISTENING" to restart.'
            )

    def on_listener_stopped(self):

        self.voice_thread = None
        self.voice_worker = None

        self.start_button.setEnabled(True)

        if self.status.text() == "STOPPING":
            self.status.setText("SLEEP MODE")
            self.message.setText(
                "Voice listener stopped."
            )

    # --------------------------------
    # CLOSE APPLICATION
    # --------------------------------

    def closeEvent(self, event):

        if self.voice_worker is not None:
            self.voice_worker.stop()

        self.ai_worker.stop()

        if self.voice_thread is not None:
            self.voice_thread.quit()
            self.voice_thread.wait(5000)

        self.ai_thread.quit()
        self.ai_thread.wait(35000)

        event.accept()


if __name__ == "__main__":

    app = QApplication(sys.argv)

    window = JarvisWindow()
    window.show()

    sys.exit(app.exec())
