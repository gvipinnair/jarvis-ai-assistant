import sys

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget

from voice_engine import VoiceWorker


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
            p.drawEllipse(int(x + inset), int(y + inset), int(side - 2 * inset), int(side - 2 * inset))
        p.setPen(QPen(Qt.GlobalColor.cyan, 2))
        p.drawArc(int(x + 8), int(y + 8), int(side - 16), int(side - 16), self.phase * 16, 105 * 16)
        p.setPen(Qt.GlobalColor.white)
        p.setFont(QFont("Segoe UI", 23, QFont.Weight.DemiBold))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "J.A.R.V.I.S.")


class JarvisWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("JARVIS")
        self.resize(620, 700)
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #050d18; color: #bcefff; }
            QLabel { color: #bcefff; }
            QPushButton { background: #0b2638; color: #8feaff; border: 1px solid #16bfe5;
                          border-radius: 8px; padding: 12px 22px; font-size: 14px; }
            QPushButton:hover { background: #12405a; }
            QPushButton:disabled { color: #527080; border-color: #294653; }
        """)
        self.voice_thread = None
        self.voice_worker = None

        self.status = QLabel("STANDBY")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        self.reactor = Reactor()
        self.message = QLabel('Press "START LISTENING", then say "Jarvis".')
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.start_button = QPushButton("START LISTENING")
        self.sleep_button = QPushButton("STOP / SLEEP")
        self.start_button.clicked.connect(self.start_listening)
        self.sleep_button.clicked.connect(self.stop_listening)

        layout = QVBoxLayout()
        layout.addWidget(self.status)
        layout.addWidget(self.reactor, 1)
        layout.addWidget(self.message)
        layout.addWidget(self.start_button)
        layout.addWidget(self.sleep_button)
        root = QWidget()
        root.setLayout(layout)
        self.setCentralWidget(root)

    def start_listening(self):
        if self.voice_thread is not None:
            return
        self.start_button.setEnabled(False)
        self.status.setText("STARTING")
        self.message.setText("Loading Faster-Whisper base model. Please wait...")
        self.voice_thread = QThread(self)
        self.voice_worker = VoiceWorker(
            device_index=1,
            model_size="base",
            idle_sleep_seconds=300,
            wake_word="jarvis",
        )
        self.voice_worker.moveToThread(self.voice_thread)
        self.voice_thread.started.connect(self.voice_worker.run)
        self.voice_worker.status_changed.connect(self.status.setText)
        self.voice_worker.transcript_ready.connect(self.show_transcript)
        self.voice_worker.woke_up.connect(self.on_wake)
        self.voice_worker.went_to_sleep.connect(self.on_sleep)
        self.voice_worker.error.connect(self.show_error)
        self.voice_worker.finished.connect(self.voice_thread.quit)
        self.voice_worker.finished.connect(self.voice_worker.deleteLater)
        self.voice_thread.finished.connect(self.on_listener_stopped)
        self.voice_thread.start()

    def show_transcript(self, text):
        self.message.setText(f'Boss said: "{text}"')

    def on_wake(self):
        self.status.setText("ONLINE")
        self.message.setText("Yes, Boss! I'm listening.")

    def on_sleep(self):
        self.status.setText("SLEEP MODE")
        self.message.setText('JARVIS is resting. Say "Jarvis" to wake me.')

    def show_error(self, message):
        self.status.setText("VOICE ERROR")
        self.message.setText(message)

    def stop_listening(self):
        if self.voice_worker is not None:
            self.status.setText("STOPPING")
            self.voice_worker.stop()
            self.message.setText("Stopping microphone listener...")
        else:
            self.status.setText("SLEEP MODE")
            self.message.setText('Voice listener stopped. Press "START LISTENING" to restart.')

    def on_listener_stopped(self):
        self.voice_thread = None
        self.voice_worker = None
        self.start_button.setEnabled(True)
        if self.status.text() == "STOPPING":
            self.status.setText("SLEEP MODE")
            self.message.setText('Voice listener stopped. Press "START LISTENING" to restart.')

    def closeEvent(self, event):
        if self.voice_worker is not None:
            self.voice_worker.stop()
        if self.voice_thread is not None:
            self.voice_thread.quit()
            self.voice_thread.wait(3000)
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = JarvisWindow()
    window.show()
    sys.exit(app.exec())
