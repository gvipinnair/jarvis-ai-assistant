"""On-screen Yes/No for consequential actions; never takes focus from the target app."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class ConfirmPanel(QWidget):
    answered = Signal(bool)

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet(
            "QWidget{background:#1a0d0f;color:#ffd9cc;font-size:13px}"
            "QPushButton{border:1px solid #ff5a28;border-radius:6px;padding:8px 26px}"
            "QPushButton:hover{background:#5a1a10}"
        )
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setFixedWidth(360)
        yes, no = QPushButton("Yes"), QPushButton("No")
        yes.clicked.connect(lambda: self._answer(True))
        no.clicked.connect(lambda: self._answer(False))
        buttons = QHBoxLayout()
        buttons.addWidget(yes)
        buttons.addWidget(no)
        layout = QVBoxLayout(self)
        layout.addWidget(self.label)
        layout.addLayout(buttons)

    def show_request(self, text: str, anchor):
        """Show above the reactor; an empty text hides the panel."""
        if not text:
            self.hide()
            return
        self.label.setText(text)
        self.adjustSize()
        self.move(anchor.right() - self.width(), max(0, anchor.top() - self.height() - 8))
        self.show()

    def _answer(self, approved: bool):
        self.hide()
        self.answered.emit(approved)
