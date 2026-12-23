"""Floating JARVIS desktop companion with an animated arc reactor."""

from __future__ import annotations

import math
import os
import random
import sys
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt, QThread, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from ai_engine import OpenAIWorker
from voice_engine import VoiceWorker

ROOT = Path(__file__).resolve().parent
REACTOR_IMAGE = ROOT / "assets" / "arc_reactor.png"


class ArcReactor(QWidget):
    """Small transparent, draggable reactor. The approved artwork is never redrawn."""

    SIZE = 220

    def __init__(self):
        super().__init__()
        self.setWindowTitle("JARVIS")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.SIZE, self.SIZE)

        self.pixmap = QPixmap(str(REACTOR_IMAGE)) if REACTOR_IMAGE.exists() else QPixmap()
        self.state = "standby"
        self.phase = 0.0
        self.assembly = 0.0
        self.assembling = True
        self.drag_offset = None
        self.listener = None
        self.listener_thread = None
        self.brain = None
        self.brain_thread = None
        self.closing = False

        settings = QSettings("Vipin", "JARVIS")
        self.first_launch = not settings.value("reactor_assembled", False, type=bool)
        settings.setValue("reactor_assembled", True)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        self.assembly_timer = QTimer(self)
        self.assembly_timer.timeout.connect(self.advance_assembly)
        if self.first_launch:
            self.assembly_timer.start(16)
        else:
            self.assembling = False
            self.assembly = 1.0

        self.setToolTip("JARVIS · Double-click to start/stop listening · Right-click for options")

    def tick(self):
        self.phase = (self.phase + (4.0 if self.state == "thinking" else 0.7)) % 360.0
        self.update()

    def advance_assembly(self):
        self.assembly = min(1.0, self.assembly + 0.018)
        if self.assembly >= 1.0:
            self.assembly_timer.stop()
            self.assembling = False
        self.update()

    def set_state(self, value):
        value = str(value or "").lower()
        if "think" in value or "process" in value:
            self.state = "thinking"
        elif "speak" in value:
            self.state = "speaking"
        elif "listen" in value or "online" in value or "ready" in value:
            self.state = "listening"
        elif "error" in value or "fail" in value:
            self.state = "error"
        elif "sleep" in value or "standby" in value or "stopp" in value:
            self.state = "standby"
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = 88.0
        glow = {
            "standby": QColor(35, 150, 255, 65),
            "listening": QColor(30, 205, 255, 105),
            "thinking": QColor(55, 150, 255, 125),
            "speaking": QColor(120, 225, 255, 155),
            "error": QColor(255, 65, 75, 125),
        }.get(self.state, QColor(40, 160, 255, 70))

        pulse = 0.82 + 0.18 * math.sin(math.radians(self.phase * 2.0))
        glow.setAlpha(int(glow.alpha() * pulse))
        grad = QRadialGradient(center, 108)
        grad.setColorAt(0.0, glow)
        grad.setColorAt(0.55, QColor(glow.red(), glow.green(), glow.blue(), 25))
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawEllipse(QPointF(center), 108, 108)

        if self.assembling:
            self.draw_assembly(p, center)
            return

        if self.pixmap.isNull():
            self.draw_missing_asset(p, center)
            return

        # Keep the original approved image intact; rotate it only during thinking.
        p.save()
        p.translate(center)
        if self.state == "thinking":
            p.rotate(self.phase * 0.8)
        side = 184
        p.setOpacity(0.96)
        p.drawPixmap(-side // 2, -side // 2, side, side, self.pixmap)
        p.restore()

        if self.state == "speaking":
            # Voice-output glow: animated concentric light pulses around the unchanged image.
            for i in range(3):
                alpha = int(105 * (0.45 + 0.55 * math.sin(math.radians(self.phase * 2 + i * 120)) ** 2))
                c = QColor(65, 210, 255, alpha)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(c, 2.0))
                r = 94 + i * 5
                p.drawEllipse(QPointF(center), r, r)
        elif self.state == "listening":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(70, 215, 255, int(100 + 70 * pulse)), 2))
            p.drawEllipse(QPointF(center), 96, 96)

    def draw_assembly(self, p, center):
        # Fragments travel from screen-edge directions into the reactor's silhouette.
        progress = self.assembly
        ease = progress * progress * (3.0 - 2.0 * progress)
        p.save()
        for i in range(92):
            angle = i * 2.399963229728653
            target_r = 24 + (i % 8) * 8
            start_r = 150 + (i % 5) * 25
            r = start_r * (1.0 - ease) + target_r * ease
            x = center.x() + math.cos(angle) * r
            y = center.y() + math.sin(angle) * r
            size = 1.2 + (i % 4) * 0.65
            alpha = int(255 * (0.35 + 0.65 * math.sin(i * 1.7 + progress * 8) ** 2))
            color = QColor(65, 195 + (i % 3) * 20, 255, alpha)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(x, y), size, size)
            if i % 3 == 0:
                p.setPen(QPen(QColor(75, 190, 255, int(alpha * 0.45)), 1))
                p.drawLine(QPointF(x, y), QPointF(center.x() + math.cos(angle) * (r + 9), center.y() + math.sin(angle) * (r + 9)))
        p.restore()
        if progress > 0.78 and not self.pixmap.isNull():
            p.setOpacity((progress - 0.78) / 0.22)
            side = 184
            p.drawPixmap(int(center.x() - side / 2), int(center.y() - side / 2), side, side, self.pixmap)

    def draw_missing_asset(self, p, center):
        p.setPen(QPen(QColor(65, 190, 255, 220), 3))
        p.setBrush(QColor(5, 20, 35, 180))
        p.drawEllipse(center, 72, 72)
        p.setPen(QColor(220, 245, 255))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "ADD\nassets/arc_reactor.png")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            menu = QMenu(self)
            toggle = menu.addAction("Stop listening" if self.listener_thread else "Start listening")
            exit_action = menu.addAction("Exit JARVIS")
            chosen = menu.exec(event.globalPosition().toPoint())
            if chosen == toggle:
                self.toggle_listener()
            elif chosen == exit_action:
                self.close()

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        self.drag_offset = None

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_listener()

    def toggle_listener(self):
        if self.listener_thread is None:
            self.start_listener()
        elif self.listener is not None:
            self.listener.stop()

    def start_listener(self):
        if self.listener_thread is not None or self.closing:
            return
        self.brain_thread = QThread(self)
        self.brain = OpenAIWorker()
        self.brain.moveToThread(self.brain_thread)
        self.brain_thread.started.connect(self.brain.initialize)
        self.brain.status_changed.connect(self.set_state)
        self.brain.response_ready.connect(self.on_answer)
        self.brain.error.connect(self.on_error)
        self.brain_thread.finished.connect(self.brain.deleteLater)
        self.brain_thread.start()

        self.listener_thread = QThread(self)
        self.listener = VoiceWorker(
            device_index=int(os.getenv("JARVIS_MIC_DEVICE", "1")),
            model_size=os.getenv("WHISPER_MODEL", "base"),
            idle_sleep_seconds=int(os.getenv("JARVIS_IDLE_SLEEP_SECONDS", "300")),
            wake_word=os.getenv("JARVIS_WAKE_WORD", "jarvis"),
        )
        self.listener.moveToThread(self.listener_thread)
        self.listener_thread.started.connect(self.listener.run)
        self.listener.status_changed.connect(self.set_state)
        self.listener.transcript_ready.connect(self.brain.submit)
        self.listener.woke_up.connect(lambda: self.set_state("listening"))
        self.listener.went_to_sleep.connect(lambda: self.set_state("standby"))
        self.listener.error.connect(self.on_error)
        self.listener.finished.connect(self.listener_thread.quit)
        self.listener.finished.connect(self.listener.deleteLater)
        self.listener_thread.finished.connect(self.listener_stopped)
        self.listener_thread.start()
        self.set_state("listening")

    def on_answer(self, answer):
        self.set_state("speaking")
        if self.listener is not None:
            self.listener.queue_speech(answer)

    def on_error(self, message):
        print(f"[JARVIS] {message}")
        self.set_state("error")
        if self.listener is not None:
            self.listener.cancel_ai_request(message)

    def listener_stopped(self):
        self.listener_thread = None
        self.listener = None
        self.set_state("standby")

    def closeEvent(self, event):
        self.closing = True
        if self.listener is not None:
            self.listener.stop()
        if self.listener_thread is not None:
            self.listener_thread.quit()
            if not self.listener_thread.wait(12000):
                event.ignore()
                return
        if self.brain is not None:
            self.brain.stop()
        if self.brain_thread is not None:
            self.brain_thread.quit()
            if not self.brain_thread.wait(35000):
                event.ignore()
                return
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    reactor = ArcReactor()
    screen = app.primaryScreen().availableGeometry()
    reactor.move(screen.right() - reactor.width() - 36, screen.bottom() - reactor.height() - 48)
    reactor.show()
    QTimer.singleShot(700, reactor.start_listener)
    sys.exit(app.exec())
