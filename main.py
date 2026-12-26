"""Floating JARVIS desktop companion with a real-time 3D Arc Reactor."""

from __future__ import annotations

import json
import math
import os
import random
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QPoint, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QRegion
from PySide6.QtWidgets import QApplication, QMenu
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtGui import QSurfaceFormat
from dotenv import load_dotenv

load_dotenv()

from OpenGL.GL import *
from intro import AssemblyIntro
from realtime_voice_engine import RealtimeVoiceWorker


class ArcReactor(QOpenGLWidget):
    """Transparent, draggable OpenGL reactor with state-driven 3D animation."""

    SIZE = 240

    def __init__(self):
        super().__init__()
        self.setWindowTitle("JARVIS")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            # Clicking or closing other apps must never leave JARVIS holding the keyboard.
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAutoFillBackground(False)
        self.setFixedSize(self.SIZE, self.SIZE)
        # Clicks on the square's corners go to the window underneath.
        self.setMask(QRegion(self.rect(), QRegion.RegionType.Ellipse))

        self.state = "standby"
        self.user_sleep_hidden = False
        self.phase = 0.0
        self.clock = 0.0
        self.color = [1.0, 0.16, 0.05]
        self.energy = 0.3
        self.assembly = 1.0
        self.assembling = False
        self.drag_offset = None
        self.listener = None
        self.listener_thread = None
        self.closing = False
        self.failed, self.restarts = False, 0
        self.gl_ready = False
        self._torus_lists = {}
        self._box_lists = {}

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

    PALETTE = {
        "standby": ((0.95, 0.10, 0.05), 0.25),
        "listening": ((1.0, 0.30, 0.06), 0.60),
        "thinking": ((1.0, 0.08, 0.22), 0.85),
        "speaking": ((1.0, 0.52, 0.12), 1.00),
        "error": ((0.65, 0.0, 0.03), 0.15),
    }

    def play_intro(self, then):
        """Assemble from shards on screen, then show the live reactor."""
        if os.getenv("JARVIS_INTRO", "1") == "0":
            self.setWindowOpacity(1.0)
            then()
            return
        self.timer.stop()  # keep the live reactor identical to the snapshot
        target = QRectF(self.x(), self.y(), self.width(), self.height())
        self.intro = AssemblyIntro(self.grabFramebuffer(), target, self.screen().geometry())

        def reveal():
            self.timer.start(30)
            self.setWindowOpacity(1.0)
            then()

        self.intro.finished.connect(reveal)
        self.intro.start()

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
        glEnable(GL_NORMALIZE)  # scaled boxes would otherwise light up white
        glEnable(GL_COLOR_MATERIAL)
        glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE)
        glLightfv(GL_LIGHT0, GL_POSITION, (3.0, 4.0, 6.0, 1.0))
        glLightfv(GL_LIGHT0, GL_DIFFUSE, (1.0, 0.42, 0.30, 1.0))
        glLightfv(GL_LIGHT0, GL_SPECULAR, (1.0, 0.62, 0.46, 1.0))
        glMaterialfv(GL_FRONT_AND_BACK, GL_SPECULAR, (1.0, 0.48, 0.34, 1.0))
        glMaterialf(GL_FRONT_AND_BACK, GL_SHININESS, 88.0)
        # A second, cooler light from below gives the metal its edges and depth.
        glEnable(GL_LIGHT1)
        glLightfv(GL_LIGHT1, GL_POSITION, (-4.0, -3.0, 2.0, 1.0))
        glLightfv(GL_LIGHT1, GL_DIFFUSE, (0.30, 0.36, 0.48, 1.0))
        glLightfv(GL_LIGHT1, GL_SPECULAR, (0.55, 0.65, 0.85, 1.0))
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
        self.clock += 0.03
        # Ease colour and energy so state changes flow instead of jumping.
        target_color, target_energy = self.PALETTE.get(self.state, self.PALETTE["standby"])
        self.color = [c + (t - c) * 0.08 for c, t in zip(self.color, target_color)]
        self.energy += (target_energy - self.energy) * 0.06
        if self.assembling:
            self.assembly = min(1.0, self.assembly + 0.012)
            if self.assembly >= 1.0:
                self.assembling = False
        self.update()

    def set_state(self, value):
        value = str(value or "").lower()
        if "user_sleep" in value:
            self.user_sleep_hidden = True
            self.state = "standby"
            self.hide()
            return
        if "wake_word_detected" in value:
            self.user_sleep_hidden = False
            self.state = "listening"
            if not self.isVisible():
                self.show()
                self.setWindowOpacity(1.0)
        elif not self.user_sleep_hidden and any(word in value for word in ("listening", "wake word detected", "online")) and not self.isVisible():
            self.show()
            self.setWindowOpacity(1.0)
        if "think" in value or "process" in value:
            self.state = "thinking"
        elif "speak" in value:
            self.state = "speaking"
        elif "listen" in value or "online" in value or "ready" in value:
            self.state = "listening"
        elif "error" in value or "fail" in value:
            self.state = "error"
        elif "approval" in value or "connect" in value:
            self.state = "thinking"
        elif "sleep" in value or "standby" in value or "stopp" in value:
            self.state = "standby"
        self.update()

    def paintGL(self):
        glClearColor(0.0, 0.0, 0.0, 0.0)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if not self.gl_ready:
            return
        glEnable(GL_BLEND)
        self._normal_blend()

        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()
        t = self.clock
        glTranslatef(0.0, math.sin(t * 1.3) * 0.035, -4.3)

        pulse = 0.5 + 0.5 * math.sin(t * (2.0 + 5.0 * self.energy))
        self._glow(0.6, 2.35, 0.10 + 0.16 * self.energy + 0.05 * pulse)

        # The whole assembly sways slightly, which makes the depth visible.
        glRotatef(-16.0 + math.sin(t * 0.7) * 5.0, 1.0, 0.0, 0.0)
        glRotatef(math.sin(t * 0.45) * 9.0, 0.0, 1.0, 0.0)

        if self.assembling:
            self._draw_assembly()
            return

        self._draw_hud(t)
        self._draw_housing()
        self._draw_coils(t, pulse)
        self._draw_core(t, pulse)
        self._draw_gyros(t)
        self._draw_sparks(t)
        if self.state in ("listening", "speaking"):
            self._draw_waveform(t)
        if self.state == "thinking":
            self._draw_scanner()

    def _normal_blend(self):
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA)

    def _light_on(self):
        glDisable(GL_LIGHTING)
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ONE, GL_ONE_MINUS_SRC_ALPHA)
        glDepthMask(GL_FALSE)

    def _light_off(self):
        glDepthMask(GL_TRUE)
        self._normal_blend()
        glEnable(GL_LIGHTING)

    def _tint(self, alpha, white=0.0):
        r, g, b = self.color
        glColor4f(r + (1 - r) * white, g + (1 - g) * white, b + (1 - b) * white, max(0.0, min(1.0, alpha)))

    def _arc(self, inner, outer, start, sweep, alpha, z=0.0, white=0.0):
        steps = max(2, int(sweep / 4))
        self._tint(alpha, white)
        glBegin(GL_QUAD_STRIP)
        for i in range(steps + 1):
            a = math.radians(start + sweep * i / steps)
            glVertex3f(math.cos(a) * inner, math.sin(a) * inner, z)
            glVertex3f(math.cos(a) * outer, math.sin(a) * outer, z)
        glEnd()

    def _glow(self, inner, outer, strength):
        """Soft radial halo that fades to nothing at the edge."""
        self._light_on()
        glDisable(GL_DEPTH_TEST)
        for near_radius, far_radius, near_alpha, far_alpha in (
            (0.0, inner, strength * 1.6, strength), (inner, outer, strength, 0.0),
        ):
            glBegin(GL_QUAD_STRIP)
            for i in range(73):
                a = math.tau * i / 72
                self._tint(near_alpha)
                glVertex3f(math.cos(a) * near_radius, math.sin(a) * near_radius, 0.0)
                self._tint(far_alpha)
                glVertex3f(math.cos(a) * far_radius, math.sin(a) * far_radius, 0.0)
            glEnd()
        glEnable(GL_DEPTH_TEST)
        self._light_off()

    def _draw_hud(self, t):
        """Holographic tick ring and counter-rotating segmented arcs."""
        self._light_on()
        turn = self.phase
        for i in range(72):
            major = i % 6 == 0
            self._arc(1.86 if major else 1.91, 1.97, i * 5 + turn, 1.4, 0.75 if major else 0.32, -0.25)
        for start, sweep in ((0, 70), (110, 35), (175, 95), (300, 30)):
            self._arc(2.08, 2.14, start - turn * 2, sweep, 0.55 + 0.3 * self.energy, -0.3)
        for i in range(3):
            self._arc(1.72, 1.745, i * 120 + turn * 3, 55, 0.8, -0.15, 0.25)
        self._light_off()

    def _draw_housing(self):
        """Machined metal: stepped bezel, bolts, braces and copper trim."""
        self._torus(1.55, 0.13, (0.34, 0.35, 0.39, 1.0), 96, 18)
        self._torus(1.67, 0.045, (0.62, 0.63, 0.68, 1.0), 96, 10)
        self._torus(1.41, 0.045, (0.16, 0.16, 0.19, 1.0), 96, 10)
        self._torus(1.34, 0.022, (0.86, 0.52, 0.26, 1.0), 96, 8)
        self._torus(0.79, 0.075, (0.40, 0.41, 0.45, 1.0), 80, 14)
        self._torus(0.70, 0.028, (0.80, 0.48, 0.24, 1.0), 80, 8)
        for i in range(12):
            glPushMatrix()
            glRotatef(i * 30.0 + 15.0, 0.0, 0.0, 1.0)
            glTranslatef(1.55, 0.0, 0.135)
            glColor4f(0.74, 0.75, 0.80, 1.0)
            glNormal3f(0.0, 0.0, 1.0)
            self._disc(0.052, 6)
            glColor4f(0.10, 0.10, 0.12, 1.0)
            self._disc(0.022, 6, z=0.004)
            glPopMatrix()
        for i in range(5):
            glPushMatrix()
            glRotatef(i * 72.0 + 36.0, 0.0, 0.0, 1.0)
            self._box(1.06, 0.0, 0.02, 0.27, 0.05, 0.07, (0.46, 0.47, 0.52, 1.0))
            glPopMatrix()

    def _draw_coils(self, t, pulse):
        """Ten copper-wound coils with energy running around them."""
        for i in range(10):
            angle = i * 36.0
            glPushMatrix()
            glRotatef(angle, 0.0, 0.0, 1.0)
            self._box(1.07, 0.0, 0.0, 0.235, 0.175, 0.09, (0.14, 0.12, 0.13, 1.0))
            for j in range(11):
                shade = 1.0 if j % 2 == 0 else 0.78
                self._box(0.87 + j * 0.04, 0.0, 0.095, 0.014, 0.19, 0.04,
                          (0.90 * shade, 0.50 * shade, 0.22 * shade, 1.0))
            for end in (0.83, 1.31):
                self._box(end, 0.0, 0.06, 0.022, 0.215, 0.075, (0.55, 0.56, 0.61, 1.0))
            glPopMatrix()
        self._light_on()
        for i in range(10):
            wave = 0.5 + 0.5 * math.sin(t * (2.0 + 4.0 * self.energy) - i * math.tau / 10)
            self._arc(0.86, 1.28, i * 36 + 13, 10, 0.20 + 0.70 * wave, 0.06, 0.2 * wave)
        self._arc(1.29, 1.32, 0, 360, 0.55 + 0.35 * pulse, 0.10, 0.2)
        self._light_off()

    def _draw_core(self, t, pulse):
        glDisable(GL_LIGHTING)
        glColor4f(0.10, 0.01, 0.02, 0.96)
        self._disc(0.68, 64, z=0.02)
        self._light_on()
        for i in range(24):
            self._arc(0.54, 0.66, i * 15 - self.phase * 2.5, 8, 0.45 + 0.3 * self.energy, 0.12)
        # Two counter-rotating triangles form the emitter.
        for direction, radius, z in ((1.0, 0.50, 0.18), (-1.6, 0.34, 0.24)):
            glLineWidth(3.0)
            self._tint(0.95, 0.35)
            glBegin(GL_LINE_LOOP)
            for i in range(3):
                a = math.radians(-90 + i * 120 + self.phase * direction)
                glVertex3f(math.cos(a) * radius, math.sin(a) * radius, z)
            glEnd()
        for radius, alpha, white in ((0.40, 0.16, 0.0), (0.27, 0.30, 0.15), (0.17, 0.55, 0.45), (0.09, 0.95, 0.85)):
            self._tint(alpha, white)
            self._disc(radius * (0.92 + 0.14 * pulse * self.energy), 48, z=0.28)
        # A curved highlight makes the centre read as glass.
        glColor4f(1.0, 1.0, 1.0, 0.22)
        glBegin(GL_QUAD_STRIP)
        for i in range(21):
            a = math.radians(105 + i * 3.5)
            glVertex3f(math.cos(a) * 0.53, math.sin(a) * 0.53, 0.30)
            glVertex3f(math.cos(a) * 0.60, math.sin(a) * 0.60, 0.30)
        glEnd()
        self._light_off()

    def _draw_gyros(self, t):
        """Thin rings tumbling on separate axes, each carrying a bright node."""
        speed = 14.0 + 80.0 * self.energy
        rings = ((1.66, (1.0, 0.25, 0.0), 68.0), (1.60, (0.2, 1.0, 0.0), -54.0), (1.73, (1.0, -0.7, 0.3), 40.0))
        for index, (radius, axis, tilt) in enumerate(rings):
            glPushMatrix()
            glRotatef(self.phase * (0.35 + 0.2 * index), 0.0, 0.0, 1.0)
            glRotatef(tilt + math.sin(t * 0.5 + index) * 18.0, *axis)
            self._light_on()
            self._arc(radius - 0.012, radius + 0.012, 0, 360, 0.40)
            node = t * speed * (1 if index % 2 == 0 else -1) + index * 120
            direction = 1 if index % 2 == 0 else -1
            for tail in range(8):
                self._arc(radius - 0.03, radius + 0.03, node - direction * tail * 6, 6, 0.9 - tail * 0.11, 0.0, 0.5 if tail == 0 else 0.0)
            self._light_off()
            glPopMatrix()

    def _draw_sparks(self, t):
        self._light_on()
        glPointSize(2.5)
        glBegin(GL_POINTS)
        for angle, start_radius, z, speed in self.particles[::2]:
            a = angle + t * 0.18 * speed * (0.5 + self.energy)
            radius = 1.55 + (start_radius - 2.0) * 0.42
            self._tint((0.25 + 0.5 * self.energy) * (0.5 + 0.5 * math.sin(t * speed * 2 + angle * 7)), 0.3)
            glVertex3f(math.cos(a) * radius, math.sin(a) * radius, z * 0.6)
        glEnd()
        self._light_off()

    def _draw_waveform(self, t):
        """Animated voice bars around the reactor while listening or speaking."""
        self._light_on()
        height = 0.30 if self.state == "speaking" else 0.14
        for i in range(60):
            level = abs(math.sin(t * 7.0 + i * 0.63) * math.sin(t * 3.1 - i * 0.29))
            self._arc(1.99, 2.01 + height * level, i * 6, 2.6, 0.35 + 0.55 * level, -0.1, 0.15)
        self._light_off()

    def _draw_scanner(self):
        self._light_on()
        head = self.phase * 2.0
        for i in range(24):
            self._arc(0.76, 1.46, head - i * 4, 4, 0.34 * (1 - i / 24), 0.16, 0.2)
        self._light_off()

    def _draw_assembly(self):
        ease = self.assembly * self.assembly * (3.0 - 2.0 * self.assembly)
        self._light_on()
        glPointSize(3.0)
        glBegin(GL_POINTS)
        for angle, start_radius, z, speed in self.particles:
            a = angle + self.clock * 1.4 * speed * (1.0 - ease)
            radius = start_radius * (1.0 - ease) + (0.72 + 0.55 * (start_radius / 3.7)) * ease
            self._tint(0.35 + 0.65 * self.assembly, 0.25)
            glVertex3f(math.cos(a) * radius, math.sin(a) * radius, z * (1.0 - ease))
        glEnd()
        for index, radius in enumerate((0.74, 1.04, 1.50, 1.97)):
            self._arc(radius - 0.015, radius + 0.015, index * 90 + self.phase * 4, 360 * ease, 0.8 * ease)
        self._light_off()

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
            idle_sleep_seconds=int(os.getenv("JARVIS_IDLE_SLEEP_SECONDS", "0")),
            wake_word=os.getenv("JARVIS_WAKE_WORD", "jarvis"),
            model=os.getenv("GEMINI_LIVE_MODEL", "gemini-3.8-live"),
            voice=os.getenv("JARVIS_GEMINI_VOICE", os.getenv("JARVIS_LIVE_VOICE", "Aoede")),
        )
        self.listener.moveToThread(self.listener_thread)
        self.listener_thread.started.connect(self.listener.run)
        self.listener.status_changed.connect(self.set_state)
        self.listener.error.connect(self.on_error)
        self.listener.finished.connect(self.listener_thread.quit)
        self.listener.finished.connect(self.listener.deleteLater)
        self.listener_thread.finished.connect(self.listener_stopped)
        self.listener_thread.start()
        print("[JARVIS] Starting voice engine...")
        self.set_state("standby")

    def on_error(self, message):
        print(f"[JARVIS] {message}")
        self.failed = True
        self.set_state("error")

    def listener_stopped(self):
        self.listener_thread = None
        self.listener = None
        self.set_state("standby")
        # At sign-in the network or microphone may not be ready yet, so try again.
        if self.failed and not self.closing and self.restarts < 5:
            self.failed = False
            self.restarts += 1
            QTimer.singleShot(60000, self.start_listener)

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


class _Tee:
    """Copy terminal output to a log file that can be shared when something fails."""

    def __init__(self, stream, log):
        self.stream, self.log = stream, log

    def write(self, text):
        self.log.write(text)
        self.log.flush()
        return self.stream.write(text) if self.stream else len(text)

    def flush(self):
        if self.stream:
            self.stream.flush()


def ensure_windows_startup():
    """Create a per-user Startup command so JARVIS launches at Windows sign-in."""
    if os.name != "nt" or os.getenv("JARVIS_AUTO_START", "1").strip() == "0":
        return
    try:
        startup = Path(os.getenv("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"
        startup.mkdir(parents=True, exist_ok=True)
        project = Path(__file__).resolve().parent
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        executable = pythonw if pythonw.is_file() else Path(sys.executable)
        command = startup / "JARVIS.cmd"
        command.write_text(
            "@echo off\n"
            f'cd /d "{project}"\n'
            f'start "" "{executable}" "{Path(__file__).resolve()}"\n',
            encoding="utf-8",
        )
    except Exception as exc:
        print(f"[JARVIS] Windows startup registration skipped: {type(exc).__name__}: {exc}")


def start_log():
    folder = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "JARVIS"
    folder.mkdir(parents=True, exist_ok=True)
    log = open(folder / "jarvis.log", "w", encoding="utf-8", errors="replace")  # this run only
    sys.stdout, sys.stderr = _Tee(sys.stdout, log), _Tee(sys.stderr, log)


if __name__ == "__main__":
    # Started by Windows, the working folder is not the project folder.
    os.chdir(Path(__file__).resolve().parent)
    lock = QLockFile(str(Path(os.getenv("LOCALAPPDATA") or Path.home()) / "jarvis.lock"))
    if not lock.tryLock(100):
        sys.exit("JARVIS is already running.")
    start_log()
    ensure_windows_startup()
    fmt = QSurfaceFormat()
    fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    fmt.setVersion(2, 1)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
    fmt.setAlphaBufferSize(8)
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    reactor = ArcReactor()
    screen = app.primaryScreen().availableGeometry()
    # Middle of the right edge: clear of send buttons, message boxes and title bars.
    reactor.move(screen.right() - reactor.width() - 8, screen.center().y() - reactor.height() // 2)
    reactor.setWindowOpacity(0.0)
    reactor.show()
    # Ctrl+C closes JARVIS cleanly instead of breaking a frame halfway through drawing.
    signal.signal(signal.SIGINT, lambda *_: QTimer.singleShot(0, reactor.close))
    # Give OpenGL a moment to draw the first frame before breaking it into pieces.
    def boot():
        # Connect while the lasers are still drawing, so JARVIS is ready sooner.
        reactor.play_intro(lambda: None)
        reactor.start_listener()

    QTimer.singleShot(400, boot)
    sys.exit(app.exec())
