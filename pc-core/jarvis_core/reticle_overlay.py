"""Click-through desktop target reticle showing where JARVIS points on screen."""

from __future__ import annotations

import math
from PyQt6.QtCore import QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget


class ReticleOverlay(QWidget):
    """Translucent click-through target ring displayed briefly at screen coordinates."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(280, 120)
        self._phase = 0.0
        self._label = ""

        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._tick)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide_reticle)

    def show_at(self, screen_x: int, screen_y: int, caption: str = "") -> None:
        self._label = caption[:60]
        self._phase = 0.0
        self.move(screen_x - 60, screen_y - 60)
        self.show()
        self.raise_()
        if not self._anim_timer.isActive():
            self._anim_timer.start(30)
        self._hide_timer.start(6000)

    def hide_reticle(self) -> None:
        self._anim_timer.stop()
        self.hide()

    def _tick(self) -> None:
        self._phase += 0.14
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = 60.0, 60.0
        pulse = 22.0 + 6.0 * math.sin(self._phase)

        painter.setPen(QPen(QColor(34, 211, 238, 230), 3.0))
        painter.drawEllipse(QPointF(cx, cy), pulse, pulse)
        painter.setPen(QPen(QColor(56, 189, 248, 140), 1.6))
        painter.drawEllipse(QPointF(cx, cy), pulse + 10.0, pulse + 10.0)
        painter.setBrush(QColor(34, 211, 238))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), 4.5, 4.5)

        if self._label:
            painter.setBrush(QColor(10, 14, 20, 220))
            painter.setPen(QPen(QColor(56, 189, 248, 170), 1.0))
            painter.drawRoundedRect(102, 34, 172, 48, 10, 10)
            painter.setPen(QColor(241, 245, 249))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            painter.drawText(110, 40, 156, 36, Qt.TextFlag.TextWordWrap, self._label)
