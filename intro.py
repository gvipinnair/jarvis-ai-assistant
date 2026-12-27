"""Start-up animation: lasers from the screen edges draw the Arc Reactor into being."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

DRAW_SECONDS = 2.4    # lasers trace the rings
IGNITE_SECONDS = 0.8  # the real reactor grows out of the core
SHOCK_SECONDS = 0.7
TOTAL_SECONDS = DRAW_SECONDS + IGNITE_SECONDS + SHOCK_SECONDS
# (radius as a fraction of half the reactor width, start angle, turning direction, start delay)
RINGS = ((0.72, -90, 1, 0.0), (0.60, 90, -1, 0.15), (0.47, 0, 1, 0.3), (0.34, 180, -1, 0.45), (0.17, 45, 1, 0.6))


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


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
        self.target = target.translated(-screen_geometry.x(), -screen_geometry.y())
        w, h = screen_geometry.width(), screen_geometry.height()
        # One emitter per ring, spread around the screen edges.
        self.emitters = [QPointF(0, 0), QPointF(w, h), QPointF(0, h), QPointF(w, 0), QPointF(0, h / 2)]
        self.elapsed = 0.0
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def start(self):
        self.show()
        self.clock.start()
        self.timer.start(16)

    def _tick(self):
        self.elapsed = self.clock.elapsed() / 1000.0
        self.update()
        if self.elapsed >= TOTAL_SECONDS:
            self.timer.stop()
            self.finished.emit()
            self.close()

    @staticmethod
    def _laser(painter, path, strength):
        """A hot white line inside two layers of red glow."""
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for width, color in ((13, QColor(255, 30, 10, 45)), (6, QColor(255, 70, 25, 120)), (1.8, QColor(255, 225, 200, 255))):
            color.setAlpha(int(color.alpha() * _clamp(strength)))
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)

    def _flare(self, painter, point, radius, strength):
        glow = QRadialGradient(point, radius)
        glow.setColorAt(0.0, QColor(255, 240, 220, int(255 * _clamp(strength))))
        glow.setColorAt(0.35, QColor(255, 80, 30, int(170 * _clamp(strength))))
        glow.setColorAt(1.0, QColor(255, 30, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(point, radius, radius)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        t = self.elapsed
        home = self.target.center()
        half = self.target.width() / 2
        ignite = _clamp((t - DRAW_SECONDS) / IGNITE_SECONDS)
        fade = 1.0 - ignite

        if ignite > 0:  # the finished reactor, revealed from the core outwards
            reveal = QPainterPath()
            reveal.addEllipse(home, half * 1.45 * ignite, half * 1.45 * ignite)
            painter.save()
            painter.setClipPath(reveal)
            painter.drawImage(self.target, self.snapshot)
            painter.restore()

        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        rng = random.Random(int(t * 40))  # sparks flicker every frame
        for emitter, (fraction, start, direction, delay) in zip(self.emitters, RINGS):
            progress = _clamp((t - delay) / (DRAW_SECONDS - delay - 0.15))
            if progress <= 0 or fade <= 0:
                continue
            radius = fraction * half
            sweep = 360 * progress * progress * (3 - 2 * progress)
            box = QRectF(home.x() - radius, home.y() - radius, radius * 2, radius * 2)
            ring = QPainterPath()
            ring.arcMoveTo(box, start)
            ring.arcTo(box, start, direction * sweep)
            self._laser(painter, ring, fade)
            tip = ring.currentPosition()
            if progress < 1.0:
                # The beam reaches out from the edge, then writes the ring.
                reach = _clamp((t - delay) / 0.3)
                beam = QPainterPath(emitter)
                beam.lineTo(emitter + (tip - emitter) * reach)
                self._laser(painter, beam, fade)
                self._flare(painter, emitter, 26, fade)
                if reach >= 1.0:
                    self._flare(painter, tip, 22, fade)
                    for _ in range(9):
                        angle, length = rng.uniform(0, math.tau), rng.uniform(8, 34)
                        spark = QPainterPath(tip)
                        spark.lineTo(tip + QPointF(math.cos(angle) * length, math.sin(angle) * length))
                        painter.setPen(QPen(QColor(255, rng.randint(120, 220), 90, int(220 * fade)), 1.4))
                        painter.drawPath(spark)

        # Coil spokes snap into place once the rings are mostly drawn.
        for i in range(10):
            shown = _clamp((t - 1.3 - i * 0.07) / 0.2)
            if shown > 0 and fade > 0:
                angle = math.radians(i * 36 - 90)
                unit = QPointF(math.cos(angle), math.sin(angle)) * half
                spoke = QPainterPath(home + unit * 0.36)
                spoke.lineTo(home + unit * (0.36 + 0.22 * shown))
                self._laser(painter, spoke, fade)

        charge = _clamp((t - 0.6) / (DRAW_SECONDS - 0.6))
        if charge > 0:
            self._flare(painter, home, half * (0.15 + 0.3 * charge + 0.6 * ignite), charge * (1 - ignite * 0.9))

        shock = (t - DRAW_SECONDS - IGNITE_SECONDS * 0.4) / SHOCK_SECONDS
        if 0.0 <= shock <= 1.0:
            for scale, strength in ((1.0, 1.0), (0.65, 0.55)):
                radius = half * (0.4 + 2.2 * shock) * scale
                wave = QPainterPath()
                wave.addEllipse(home, radius, radius)
                self._laser(painter, wave, (1 - shock) * strength)
