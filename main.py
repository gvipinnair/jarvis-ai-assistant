"""Floating JARVIS desktop companion with a real-time 3D Arc Reactor."""

from __future__ import annotations

import json
import math
import os
import random
import sys
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QSettings, QThread, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QMenu, QDialog, QLabel, QPlainTextEdit,
    QVBoxLayout, QDialogButtonBox,
)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtGui import QSurfaceFormat
from dotenv import load_dotenv

load_dotenv()

from OpenGL.GL import *
from realtime_voice_engine import RealtimeVoiceWorker


class ArcReactor(QOpenGLWidget):
    """Transparent, draggable OpenGL reactor with state-driven 3D animation."""

    voice_approval_received = Signal(str, bool)
    SIZE = 260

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
        self.setAutoFillBackground(False)
        self.setFixedSize(self.SIZE, self.SIZE)

        self.state = "standby"
        self.phase = 0.0
        self.assembly = 0.0
        self.assembling = True
        self.drag_offset = None
        self.listener = None
        self.listener_thread = None
        self._approval_dialogs = {}
        self.closing = False
        self.gl_ready = False
        self._torus_lists = {}
        self._box_lists = {}

        settings = QSettings("Vipin", "JARVIS")
        self.first_launch = not settings.value("reactor_assembled", False, type=bool)
        settings.setValue("reactor_assembled", True)
        if not self.first_launch:
            self.assembly = 1.0
            self.assembling = False

        self.particles = []
        rng = random.Random(731)
        for i in range(180):
            angle = rng.random() * math.tau
            radius = rng.uniform(2.0, 3.7)
            self.particles.append((angle, radius, rng.uniform(-0.65, 0.65), rng.uniform(1.0, 3.0)))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(30)  # ~33 FPS: smoother desktop load on integrated graphics
        self.setToolTip("JARVIS · Double-click to start/stop listening · Right-click for options")

    def initializeGL(self):
        glClearColor(0.0, 0.0, 0.0, 0.0)
        glEnable(GL_DEPTH_TEST)
        glDepthFunc(GL_LEQUAL)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_LINE_SMOOTH)
        glEnable(GL_POINT_SMOOTH)
        glEnable(GL_LIGHTING)
        glEnable(GL_LIGHT0)
        glEnable(GL_COLOR_MATERIAL)
        glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE)
        glLightfv(GL_LIGHT0, GL_POSITION, (3.0, 4.0, 6.0, 1.0))
        glLightfv(GL_LIGHT0, GL_DIFFUSE, (1.0, 0.42, 0.30, 1.0))
        glLightfv(GL_LIGHT0, GL_SPECULAR, (1.0, 0.62, 0.46, 1.0))
        glMaterialfv(GL_FRONT_AND_BACK, GL_SPECULAR, (1.0, 0.48, 0.34, 1.0))
        glMaterialf(GL_FRONT_AND_BACK, GL_SHININESS, 88.0)
        self.gl_ready = True

    def resizeGL(self, width, height):
        glViewport(0, 0, max(1, width), max(1, height))
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        aspect = max(1.0, width / max(1.0, float(height)))
        near = 0.1
        top = near * math.tan(math.radians(38.0))
        right = top * aspect
        glFrustum(-right, right, -top, top, near, 40.0)
        glMatrixMode(GL_MODELVIEW)

    def tick(self):
        speed = {"standby": 0.42, "listening": 0.8, "thinking": 2.7, "speaking": 1.25}.get(self.state, 0.25)
        self.phase = (self.phase + speed) % 360.0
        if self.assembling:
            self.assembly = min(1.0, self.assembly + 0.012)
            if self.assembly >= 1.0:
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
        elif "approval" in value:
            self.state = "thinking"
        elif "sleep" in value or "standby" in value or "stopp" in value:
            self.state = "standby"
        self.update()

    def paintGL(self):
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if not self.gl_ready:
            return

        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()
        glTranslatef(0.0, 0.0, -6.1)
        glRotatef(-18.0, 1.0, 0.0, 0.0)
        glRotatef(self.phase * (1.0 if self.state == "thinking" else 0.34), 0.0, 0.0, 1.0)

        pulse = 0.78 + 0.22 * math.sin(math.radians(self.phase * 3.0))
        if self.state == "speaking":
            pulse = 0.68 + 0.32 * abs(math.sin(math.radians(self.phase * 5.0)))
        elif self.state == "listening":
            pulse = 0.72 + 0.28 * abs(math.sin(math.radians(self.phase * 2.4)))

        self._draw_energy_halo(pulse)
        if self.assembling:
            self._draw_assembly()
            return

        # Outer armored housing and concentric machined rings.
        self._torus(1.38, 0.105, (0.34, 0.12, 0.12, 1.0), 96, 14)
        self._torus(1.23, 0.045, (0.72, 0.20, 0.16, 1.0), 96, 10)
        self._torus(1.04, 0.085, (0.20, 0.075, 0.075, 1.0), 88, 12)

        # Segmented outer armor, rivets and radial supports.
        glPushMatrix()
        glRotatef(-self.phase * 0.55, 0.0, 0.0, 1.0)
        for i in range(16):
            glPushMatrix()
            glRotatef(i * 22.5, 0.0, 0.0, 1.0)
            self._box(1.39, 0.0, 0.0, 0.19, 0.13, 0.13, (0.38, 0.12, 0.11, 1.0))
            self._box(1.16, 0.0, 0.0, 0.28, 0.045, 0.07, (0.78, 0.28, 0.20, 1.0))
            glPopMatrix()
        glPopMatrix()

        # Inner turbine rings rotate independently for a layered mechanical effect.
        glPushMatrix()
        glRotatef(self.phase * (1.8 if self.state == "thinking" else 0.65), 0.0, 0.0, 1.0)
        self._torus(0.83, 0.075, (0.58, 0.16, 0.12, 1.0), 80, 12)
        for i in range(12):
            glPushMatrix()
            glRotatef(i * 30.0, 0.0, 0.0, 1.0)
            self._box(0.72, 0.0, 0.0, 0.23, 0.055, 0.10, (0.30, 0.085, 0.075, 1.0))
            glPopMatrix()
        glPopMatrix()

        glPushMatrix()
        glRotatef(-self.phase * 1.25, 0.0, 0.0, 1.0)
        self._torus(0.57, 0.045, (0.82, 0.30, 0.20, 1.0), 72, 10)
        self._draw_core(pulse)
        glPopMatrix()

        # Small fasteners around the faceplate.
        self._draw_bolts()
        self._draw_state_ripples(pulse)

    def _draw_energy_halo(self, pulse):
        glDisable(GL_LIGHTING)
        color = {
            "standby": (0.85, 0.035, 0.025),
            "listening": (1.0, 0.12, 0.035),
            "thinking": (0.72, 0.015, 0.025),
            "speaking": (1.0, 0.28, 0.08),
            "error": (0.55, 0.0, 0.015),
        }.get(self.state, (0.85, 0.035, 0.025))
        glLineWidth(3.0)
        glColor4f(*color, 0.12 + 0.13 * pulse)
        glBegin(GL_LINE_LOOP)
        for i in range(100):
            a = math.tau * i / 100
            glVertex3f(math.cos(a) * (1.72 + pulse * 0.05), math.sin(a) * (1.72 + pulse * 0.05), -0.18)
        glEnd()
        glEnable(GL_LIGHTING)

    def _draw_core(self, pulse):
        glDisable(GL_LIGHTING)
        # Recessed energy chamber.
        glColor4f(0.18, 0.012, 0.018, 0.98)
        self._disc(0.50, 48)
        # Layered triangular emitter with a luminous hot-red edge.
        for scale, alpha in ((0.47, 0.22), (0.39, 0.42), (0.30, 0.85)):
            glColor4f(0.72 + 0.28 * pulse, 0.025, 0.015, alpha)
            glBegin(GL_TRIANGLES)
            for i in range(3):
                a = math.radians(-90 + i * 120)
                glVertex3f(math.cos(a) * scale, math.sin(a) * scale, 0.09 + (0.47 - scale) * 0.35)
            glEnd()
        glLineWidth(3.0)
        glColor4f(1.0, 0.30, 0.16, 0.95)
        glBegin(GL_LINE_LOOP)
        for i in range(3):
            a = math.radians(-90 + i * 120)
            glVertex3f(math.cos(a) * 0.47, math.sin(a) * 0.47, 0.27)
        glEnd()
        # Central plasma lens.
        glColor4f(1.0, 0.16 + 0.18 * pulse, 0.055, 0.82 + 0.15 * pulse)
        self._disc(0.19 + 0.025 * pulse, 40, z=0.30)
        glColor4f(1.0, 0.48, 0.30, 0.98)
        self._disc(0.075, 32, z=0.32)
        glEnable(GL_LIGHTING)

    def _draw_bolts(self):
        glDisable(GL_LIGHTING)
        for i in range(12):
            a = math.tau * i / 12
            x, y = math.cos(a) * 1.22, math.sin(a) * 1.22
            glColor4f(0.92, 0.34, 0.22, 0.98)
            self._disc(0.035, 10, x=x, y=y, z=0.10)
            glColor4f(0.16, 0.025, 0.025, 1.0)
            self._disc(0.012, 8, x=x, y=y, z=0.115)
        glEnable(GL_LIGHTING)

    def _draw_state_ripples(self, pulse):
        if self.state not in ("listening", "speaking"):
            return
        glDisable(GL_LIGHTING)
        count = 3 if self.state == "speaking" else 1
        for i in range(count):
            radius = 1.55 + i * 0.12 + (1.0 - pulse) * 0.12
            alpha = 0.20 + 0.30 * pulse
            glColor4f(1.0, 0.12, 0.035, alpha)
            glBegin(GL_LINE_LOOP)
            for j in range(72):
                a = math.tau * j / 72
                glVertex3f(math.cos(a) * radius, math.sin(a) * radius, 0.05)
            glEnd()
        glEnable(GL_LIGHTING)

    def _draw_assembly(self):
        progress = self.assembly
        ease = progress * progress * (3.0 - 2.0 * progress)
        glDisable(GL_LIGHTING)
        glPointSize(3.0)
        glBegin(GL_POINTS)
        for angle, start_radius, z, speed in self.particles:
            a = angle + self.phase * 0.012 * speed
            radius = start_radius * (1.0 - ease) + (0.72 + 0.55 * (start_radius / 3.7)) * ease
            glColor4f(0.82 + 0.18 * progress, 0.045, 0.025, 0.35 + 0.65 * progress)
            glVertex3f(math.cos(a) * radius, math.sin(a) * radius, z * (1.0 - ease))
        glEnd()
        glEnable(GL_LIGHTING)

    def _torus(self, radius, tube, color, sides=72, rings=12):
        # Compile fixed mesh geometry once; each frame only submits a display-list call.
        key = (radius, tube, color, sides, rings)
        display_list = self._torus_lists.get(key)
        if display_list is None:
            display_list = glGenLists(1)
            glNewList(display_list, GL_COMPILE)
            glColor4f(*color)
            glBegin(GL_QUADS)
            for i in range(rings):
                u0, u1 = math.tau * i / rings, math.tau * (i + 1) / rings
                for j in range(sides):
                    v0, v1 = math.tau * j / sides, math.tau * (j + 1) / sides
                    for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)):
                        nx, ny, nz = math.cos(u) * math.cos(v), math.sin(u) * math.cos(v), math.sin(v)
                        glNormal3f(nx, ny, nz)
                        r = radius + tube * math.cos(v)
                        glVertex3f(r * math.cos(u), r * math.sin(u), tube * math.sin(v))
            glEnd()
            glEndList()
            self._torus_lists[key] = display_list
        glCallList(display_list)

    def _box(self, x, y, z, sx, sy, sz, color):
        key = (x, y, z, sx, sy, sz, color)
        display_list = self._box_lists.get(key)
        if display_list is None:
            display_list = glGenLists(1)
            glNewList(display_list, GL_COMPILE)
            glPushMatrix()
            glTranslatef(x, y, z)
            glScalef(sx, sy, sz)
            glColor4f(*color)
            glBegin(GL_QUADS)
            faces = [
                ((0,0,1),((-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1))),
                ((0,0,-1),((-1,1,-1),(1,1,-1),(1,-1,-1),(-1,-1,-1))),
                ((1,0,0),((1,-1,-1),(1,1,-1),(1,1,1),(1,-1,1))),
                ((-1,0,0),((-1,1,-1),(-1,-1,-1),(-1,-1,1),(-1,1,1))),
                ((0,1,0),((-1,1,-1),(-1,1,1),(1,1,1),(1,1,-1))),
                ((0,-1,0),((-1,-1,1),(-1,-1,-1),(1,-1,-1),(1,-1,1))),
            ]
            for normal, vertices in faces:
                glNormal3f(*normal)
                for vertex in vertices:
                    glVertex3f(*vertex)
            glEnd()
            glPopMatrix()
            glEndList()
            self._box_lists[key] = display_list
        glCallList(display_list)

    def _disc(self, radius, segments, x=0.0, y=0.0, z=0.0):
        glBegin(GL_TRIANGLE_FAN)
        glVertex3f(x, y, z)
        for i in range(segments + 1):
            a = math.tau * i / segments
            glVertex3f(x + math.cos(a) * radius, y + math.sin(a) * radius, z)
        glEnd()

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
        self.listener_thread = QThread(self)
        self.listener = RealtimeVoiceWorker(
            device_index=int(os.getenv("JARVIS_MIC_DEVICE", "1")),
            idle_sleep_seconds=int(os.getenv("JARVIS_IDLE_SLEEP_SECONDS", "300")),
            wake_word=os.getenv("JARVIS_WAKE_WORD", "jarvis"),
            model=os.getenv("GEMINI_LIVE_MODEL", "gemini-3.8-live"),
            voice=os.getenv("JARVIS_LIVE_VOICE", "Aoede"),
        )
        self.listener.moveToThread(self.listener_thread)
        self.listener_thread.started.connect(self.listener.run)
        self.listener.status_changed.connect(self.set_state)
        # Desktop permissions are confirmed by spoken Yes/No; no modal popup.
        self.listener.voice_approval_resolved.connect(self.on_voice_approval)
        self.listener.error.connect(self.on_error)
        self.listener.finished.connect(self.listener_thread.quit)
        self.listener.finished.connect(self.listener.deleteLater)
        self.listener_thread.finished.connect(self.listener_stopped)
        self.listener_thread.start()
        print("[JARVIS] Starting voice engine...")
        self.set_state("standby")

    def show_action_approval(self, request_id, request):
        """Display the exact proposed desktop/Git/code action before it can run."""
        action = str(request.get("action", "unknown action"))
        details = request.get("details", {})
        dialog = QDialog(self)
        dialog.setWindowTitle("JARVIS · Permission Required")
        dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialog.setMinimumSize(620, 420)

        layout = QVBoxLayout(dialog)
        heading = QLabel(
            f"<b>JARVIS is requesting permission:</b><br>{action.replace('_', ' ').title()}"
        )
        heading.setWordWrap(True)
        layout.addWidget(heading)

        warning = QLabel(
            "Review the exact details below. Denying or closing this window cancels the action."
        )
        warning.setWordWrap(True)
        layout.addWidget(warning)

        details_view = QPlainTextEdit(dialog)
        details_view.setReadOnly(True)
        details_view.setPlainText(json.dumps(details, indent=2, ensure_ascii=False, default=str))
        details_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(details_view)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.No,
            parent=dialog,
        )
        buttons.button(QDialogButtonBox.StandardButton.Yes).setText("Approve this action")
        buttons.button(QDialogButtonBox.StandardButton.No).setText("Deny")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        self._approval_dialogs[request_id] = dialog
        try:
            approved = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            self._approval_dialogs.pop(request_id, None)
        if self.listener is not None:
            self.listener.resolve_action(request_id, approved)
        print(f"[JARVIS] Permission {'approved' if approved else 'denied'}: {action}")

    def on_voice_approval(self, request_id, approved):
        """Close the approval dialog after a clear spoken yes/no."""
        dialog = self._approval_dialogs.get(str(request_id))
        if dialog is not None:
            dialog.accept() if approved else dialog.reject()

    def on_error(self, message):
        print(f"[JARVIS] {message}")
        self.set_state("error")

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
        event.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()


if __name__ == "__main__":
    fmt = QSurfaceFormat()
    fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    fmt.setVersion(2, 1)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
    fmt.setAlphaBufferSize(8)
    QSurfaceFormat.setDefaultFormat(fmt)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    reactor = ArcReactor()
    screen = app.primaryScreen().availableGeometry()
    reactor.move(screen.right() - reactor.width() - 36, screen.bottom() - reactor.height() - 48)
    reactor.show()
    QTimer.singleShot(700, reactor.start_listener)
    sys.exit(app.exec())
