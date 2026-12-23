"""Start-up animation: shards fly in from across the screen and lock into the reactor."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

FLIGHT_SECONDS = 2.2
STAGGER_SECONDS = 0.9
FLASH_SECONDS = 0.5
# (inner radius, outer radius, pieces), as fractions of half the reactor width.
# The reactor and its glow end at about 0.8, so nothing is cut beyond that.
RINGS = ((0.0, 0.18, 4), (0.18, 0.36, 8), (0.36, 0.52, 13), (0.52, 0.66, 17), (0.66, 0.82, 21))


def shard_path(inner: float, outer: float, start: float, sweep: float) -> QPainterPath:
    """A jagged ring segment centred on (0, 0); neighbours share the same edges."""
    def point(radius, degrees):
        angle = math.radians(degrees)
        return QPointF(math.cos(angle) * radius, math.sin(angle) * radius)

    path = QPainterPath(point(outer, start))
    for step in range(1, 7):
        path.lineTo(point(outer, start + sweep * step / 6))
    for step in range(6, -1, -1):
        path.lineTo(point(inner, start + sweep * step / 6))
    path.closeSubpath()
    return path


class AssemblyIntro(QWidget):
    """Click-through, transparent full-screen overlay."""

    finished = Signal()

    def __init__(self, snapshot: QImage, target: QRectF, screen_geometry):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setGeometry(screen_geometry)
        self.snapshot = snapshot
        # The reactor's place, relative to this overlay.
        self.target = target.translated(-screen_geometry.x(), -screen_geometry.y())
        self.elapsed = 0.0
        self.shards = self._make_shards(random.Random(), screen_geometry.width(), screen_geometry.height())
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def _make_shards(self, rng, width, height):
        half = self.target.width() / 2
        shards = []
        for inner, outer, count in RINGS:
            offset = rng.uniform(0, 360)
            for index in range(count):
                sweep = 360 / count
                path = shard_path(inner * half, outer * half, offset + index * sweep, sweep)
                start = QPointF(rng.uniform(0, width), rng.uniform(0, height))
                shards.append((path, start, rng.uniform(-540, 540), rng.uniform(0, STAGGER_SECONDS)))
        return shards

    def start(self):
        self.show()
        self.clock.start()
        self.timer.start(16)

    def _tick(self):
        self.elapsed = self.clock.elapsed() / 1000.0
        self.update()
        if self.elapsed >= FLIGHT_SECONDS + STAGGER_SECONDS + FLASH_SECONDS:
            self.timer.stop()
            self.finished.emit()
            self.close()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        home = self.target.center()
        local = QRectF(-self.target.width() / 2, -self.target.height() / 2,
                       self.target.width(), self.target.height())
        for path, start, spin, delay in self.shards:
            progress = max(0.0, min(1.0, (self.elapsed - delay) / FLIGHT_SECONDS))
            ease = 1 - (1 - progress) ** 3
            middle = path.boundingRect().center()
            position = start * (1 - ease) + (home + middle) * ease
            painter.save()
            painter.translate(position)
            painter.rotate(spin * (1 - ease))
            scale = 1 + 0.8 * (1 - ease)
            painter.scale(scale, scale)
            painter.translate(-middle)
            painter.save()
            painter.setClipPath(path)
            painter.drawImage(local, self.snapshot)
            painter.restore()
            if progress < 1.0:  # hot broken edges until the piece locks in
                painter.setPen(QPen(QColor(255, 90, 40, int(230 * (1 - ease * 0.6))), 1.6))
                painter.setBrush(QColor(120, 20, 15, int(150 * (1 - ease))))
                painter.drawPath(path)
            painter.restore()
        flash = (self.elapsed - FLIGHT_SECONDS - STAGGER_SECONDS) / FLASH_SECONDS
        if 0.0 <= flash <= 1.0:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 150, 80, int(255 * (1 - flash))), 5 * (1 - flash) + 1))
            radius = self.target.width() * (0.3 + flash)
            painter.drawEllipse(home, radius, radius)
