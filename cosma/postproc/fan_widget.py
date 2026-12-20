"""Fan-shaped sonar display widget — real-time beam profile viewer."""
import math
import numpy as np

from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (
    QPainter, QPen, QColor, QBrush, QRadialGradient,
    QPainterPath, QImage, QFont,
)


class FanWidget(QWidget):
    """Renders a fan-shaped sonar swath display.

    Shows beamformed profile as a colored arc, with range rings
    and a white profile line like the DeltaT_Xi interface.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._beam_ranges = None
        self._beam_intensities = None
        self._num_beams = 480
        self._sector_deg = 120.0
        self._range_m = 10.0
        self._ping_number = 0
        self.setMinimumSize(300, 300)

    def update_ping(self, beam_ranges: np.ndarray,
                    beam_intensities: np.ndarray = None,
                    range_m: float = 10.0,
                    ping_number: int = 0):
        self._beam_ranges = beam_ranges
        self._beam_intensities = beam_intensities
        self._range_m = range_m
        self._num_beams = len(beam_ranges)
        self._ping_number = ping_number
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()

        painter.fillRect(0, 0, w, h, QColor(0, 0, 0))

        margin = 40
        fan_w = w - 2 * margin
        fan_h = h - margin - 20

        half_sector = self._sector_deg / 2.0
        half_rad = math.radians(half_sector)
        fan_span = 2 * math.sin(half_rad)
        fan_depth = math.cos(half_rad)

        scale_x = fan_w / fan_span
        scale_y = fan_h / (1.0 + 0.05)
        scale = min(scale_x, scale_y)

        cx = w / 2
        cy = margin

        self._draw_range_rings(painter, cx, cy, scale, half_sector)

        if self._beam_ranges is not None and len(self._beam_ranges) > 0:
            self._draw_fan_fill(painter, cx, cy, scale)
            self._draw_profile_line(painter, cx, cy, scale)

        self._draw_info(painter, w, h)
        painter.end()

    def _draw_range_rings(self, painter, cx, cy, scale, half_sector):
        pen = QPen(QColor(40, 60, 40), 1, Qt.DashLine)
        painter.setPen(pen)

        font = QFont("Consolas", 8)
        painter.setFont(font)

        half_rad = math.radians(half_sector)
        start_angle_qt = int((90 - half_sector) * 16)
        span_angle_qt = int(self._sector_deg * 16)

        for frac in [0.2, 0.4, 0.6, 0.8, 1.0]:
            r = frac * scale
            rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)
            painter.drawArc(rect, start_angle_qt, span_angle_qt)

            range_val = frac * self._range_m
            x = cx + r * math.sin(half_rad) + 4
            y = cy + r * math.cos(half_rad) - 2
            painter.setPen(QColor(80, 120, 80))
            painter.drawText(QPointF(x, y), f"{range_val:.0f}m")
            painter.setPen(pen)

        painter.setPen(QPen(QColor(40, 60, 40), 1))
        for a_deg in [-half_sector, 0, half_sector]:
            a_rad = math.radians(a_deg)
            x1 = cx + 0 * math.sin(a_rad)
            y1 = cy + 0 * math.cos(a_rad)
            x2 = cx + scale * math.sin(a_rad)
            y2 = cy + scale * math.cos(a_rad)
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def _draw_fan_fill(self, painter, cx, cy, scale):
        ranges = self._beam_ranges.astype(float)
        intensities = self._beam_intensities
        angle_step = self._sector_deg / self._num_beams
        start_angle = -self._sector_deg / 2 + angle_step / 2

        for b in range(self._num_beams):
            range_val = ranges[b] * 0.002
            if range_val <= 0:
                continue

            frac = range_val / self._range_m
            if frac > 1.0:
                frac = 1.0
            r = frac * scale

            angle_deg = start_angle + b * angle_step
            a_rad = math.radians(angle_deg)

            x = cx + r * math.sin(a_rad)
            y = cy + r * math.cos(a_rad)

            if intensities is not None:
                intensity = int(min(255, intensities[b]))
            else:
                intensity = 180

            color = self._intensity_to_color(intensity)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(color))
            painter.drawEllipse(QPointF(x, y), 2, 2)

    def _draw_profile_line(self, painter, cx, cy, scale):
        ranges = self._beam_ranges.astype(float)
        angle_step = self._sector_deg / self._num_beams
        start_angle = -self._sector_deg / 2 + angle_step / 2

        pen = QPen(QColor(255, 255, 255), 1.5)
        painter.setPen(pen)

        path = QPainterPath()
        started = False

        for b in range(self._num_beams):
            range_val = ranges[b] * 0.002
            if range_val <= 0:
                started = False
                continue

            frac = min(range_val / self._range_m, 1.0)
            r = frac * scale

            angle_deg = start_angle + b * angle_step
            a_rad = math.radians(angle_deg)

            x = cx + r * math.sin(a_rad)
            y = cy + r * math.cos(a_rad)

            if not started:
                path.moveTo(x, y)
                started = True
            else:
                path.lineTo(x, y)

        painter.drawPath(path)

    def _draw_info(self, painter, w, h):
        painter.setPen(QColor(0, 200, 0))
        font = QFont("Consolas", 10)
        painter.setFont(font)

        texts = [
            f"Ping: {self._ping_number}",
            f"Range: {self._range_m:.0f}m",
        ]
        y = h - 15
        for t in texts:
            painter.drawText(10, y, t)
            y -= 15

    @staticmethod
    def _intensity_to_color(intensity: int) -> QColor:
        t = intensity / 255.0
        if t < 0.25:
            r, g, b = 0, int(t * 4 * 128), int(t * 4 * 255)
        elif t < 0.5:
            f = (t - 0.25) * 4
            r, g, b = 0, int(128 + f * 127), int(255 - f * 128)
        elif t < 0.75:
            f = (t - 0.5) * 4
            r, g, b = int(f * 255), 255, 0
        else:
            f = (t - 0.75) * 4
            r, g, b = 255, int(255 - f * 128), 0
        return QColor(min(255, r), min(255, g), min(255, b))
