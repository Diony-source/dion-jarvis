"""60 FPS 3D Fibonacci-lattice LED dot sphere reactive to mic & speech RMS."""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QWidget


class OrbCanvas(QWidget):
    """Paints a glowing particle sphere that ripples with microphone & TTS levels."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.orb_px = 112
        self.setFixedSize(self.orb_px, self.orb_px)
        self.phase = "idle"
        self.mic_level = 0.0
        self.speak_level = 0.0
        self._angle = 0.0
        self._points = self._build_sphere_points(150)

    @staticmethod
    def _build_sphere_points(n: int) -> list[tuple[float, float, float]]:
        pts: list[tuple[float, float, float]] = []
        phi = math.pi * (3.0 - math.sqrt(5.0))
        for i in range(n):
            y = 1.0 - (i / float(n - 1)) * 2.0
            r = math.sqrt(max(0.0, 1.0 - y * y))
            theta = phi * i
            pts.append((math.cos(theta) * r, y, math.sin(theta) * r))
        return pts

    def set_diameter(self, px: int) -> None:
        self.orb_px = px
        self.setFixedSize(px, px)
        self.update()

    def step_animation(self) -> None:
        speed = {"idle": 0.025, "listening": 0.055, "thinking": 0.11, "speaking": 0.07}.get(self.phase, 0.03)
        self._angle += speed
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        energy = max(
            self.mic_level if self.phase == "listening" else 0.0,
            self.speak_level if self.phase == "speaking" else 0.0,
        )
        base_r = (self.orb_px * 0.34) * (1.0 + 0.18 * energy)

        core_color = {
            "idle": QColor(56, 189, 248),
            "listening": QColor(34, 211, 238),
            "thinking": QColor(245, 158, 11),
            "speaking": QColor(56, 224, 255),
        }.get(self.phase, QColor(56, 189, 248))

        grad = QRadialGradient(cx, cy, base_r * 1.45)
        grad.setColorAt(0.0, QColor(core_color.red(), core_color.green(), core_color.blue(), 80))
        grad.setColorAt(1.0, QColor(10, 14, 20, 0))
        painter.setBrush(grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), base_r * 1.45, base_r * 1.45)

        painter.setPen(QPen(QColor(core_color.red(), core_color.green(), core_color.blue(), 120), 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(
            int(cx - base_r * 1.18),
            int(cy - base_r * 1.18),
            int(base_r * 2.36),
            int(base_r * 2.36),
            int(self._angle * 180),
            210 * 16,
        )

        ca, sa = math.cos(self._angle), math.sin(self._angle)
        cb, sb = math.cos(self._angle * 0.45), math.sin(self._angle * 0.45)
        painter.setPen(Qt.PenStyle.NoPen)

        for idx, (px, py, pz) in enumerate(self._points):
            x1 = px * ca - pz * sa
            z1 = px * sa + pz * ca
            y2 = py * cb - z1 * sb
            z2 = py * sb + z1 * cb
            ripple = 1.0 + energy * 0.28 * math.sin(self._angle * 4.0 + idx * 0.4)
            depth = (z2 + 1.3) / 2.3
            alpha = int(max(45, min(255, 70 + 185 * depth)))
            dot_r = (1.1 + 1.5 * depth) * (self.orb_px / 112.0)
            painter.setBrush(QColor(core_color.red(), core_color.green(), core_color.blue(), alpha))
            painter.drawEllipse(QPointF(cx + x1 * base_r * ripple, cy + y2 * base_r * ripple), dot_r, dot_r)
