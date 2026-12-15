import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget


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
        """)
        self.status = QLabel("STANDBY")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        self.reactor = Reactor()
        self.message = QLabel('Say "Jarvis" to wake your assistant.\nVoice features are coming next.')
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.start_button = QPushButton("START SESSION")
        self.sleep_button = QPushButton("SLEEP")
        self.start_button.clicked.connect(self.wake)
        self.sleep_button.clicked.connect(self.sleep)
        layout = QVBoxLayout()
        layout.addWidget(self.status)
        layout.addWidget(self.reactor, 1)
        layout.addWidget(self.message)
        layout.addWidget(self.start_button)
        layout.addWidget(self.sleep_button)
        root = QWidget()
        root.setLayout(layout)
        self.setCentralWidget(root)
        self.idle_timer = QTimer(self)
        self.idle_timer.setSingleShot(True)
        self.idle_timer.timeout.connect(self.sleep)
        self.sleep()

    def wake(self):
        self.status.setText("ONLINE")
        self.message.setText("Yes, Boss?\nJARVIS visual demo is active.")
        self.idle_timer.start(300_000)

    def sleep(self):
        self.status.setText("SLEEP MODE")
        self.message.setText('JARVIS is resting. Wake-word listening is not implemented yet.')
        self.idle_timer.stop()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = JarvisWindow()
    window.show()
    sys.exit(app.exec())
