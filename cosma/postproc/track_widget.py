"""Position tracker widget — mini-map showing vessel track."""
import math
from collections import deque

from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPainter, QPen, QColor, QBrush, QPainterPath, QFont


class TrackWidget(QWidget):
    """Mini-map showing vessel track from lat/lon positions."""

    def __init__(self, parent=None, max_points=5000):
        super().__init__(parent)
        self._positions = deque(maxlen=max_points)
        self._heading = 0.0
        self.setMinimumSize(200, 200)

    def add_position(self, lat: float, lon: float, heading: float = 0.0):
        if lat == 0.0 and lon == 0.0:
            return
        self._positions.append((lat, lon))
        self._heading = heading
        self.update()

    def clear(self):
        self._positions.clear()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()
        painter.fillRect(0, 0, w, h, QColor(10, 15, 10))

        if len(self._positions) < 2:
            painter.setPen(QColor(60, 80, 60))
            painter.setFont(QFont("Consolas", 9))
            painter.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, "Waiting for GPS...")
            painter.end()
            return

        margin = 15
        lats = [p[0] for p in self._positions]
        lons = [p[1] for p in self._positions]

        lat_min, lat_max = min(lats), max(lats)
        lon_min, lon_max = min(lons), max(lons)

        lat_range = lat_max - lat_min
        lon_range = lon_max - lon_min

        if lat_range < 1e-6:
            lat_range = 1e-5
        if lon_range < 1e-6:
            lon_range = 1e-5

        lat_mid = (lat_min + lat_max) / 2
        cos_lat = math.cos(math.radians(lat_mid))
        lon_range_scaled = lon_range * cos_lat

        plot_w = w - 2 * margin
        plot_h = h - 2 * margin

        scale_x = plot_w / lon_range_scaled if lon_range_scaled > 0 else 1
        scale_y = plot_h / lat_range if lat_range > 0 else 1
        scale = min(scale_x, scale_y) * 0.9

        cx = w / 2
        cy = h / 2
        lat_mid = (lat_min + lat_max) / 2
        lon_mid = (lon_min + lon_max) / 2

        def to_screen(lat, lon):
            x = cx + (lon - lon_mid) * cos_lat * scale
            y = cy - (lat - lat_mid) * scale
            return QPointF(x, y)

        # Grid
        painter.setPen(QPen(QColor(30, 45, 30), 1, Qt.DotLine))
        for gy in range(5):
            yy = margin + gy * plot_h / 4
            painter.drawLine(QPointF(margin, yy), QPointF(w - margin, yy))
        for gx in range(5):
            xx = margin + gx * plot_w / 4
            painter.drawLine(QPointF(xx, margin), QPointF(xx, h - margin))

        # Track line
        path = QPainterPath()
        pts = list(self._positions)
        p0 = to_screen(pts[0][0], pts[0][1])
        path.moveTo(p0)
        for lat, lon in pts[1:]:
            path.lineTo(to_screen(lat, lon))

        painter.setPen(QPen(QColor(0, 180, 255), 1.5))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

        # Current position marker
        last = pts[-1]
        pos = to_screen(last[0], last[1])
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(255, 80, 80)))
        painter.drawEllipse(pos, 4, 4)

        # Heading arrow
        if self._heading != 0.0:
            h_rad = math.radians(self._heading)
            arrow_len = 15
            ax = pos.x() + arrow_len * math.sin(h_rad)
            ay = pos.y() - arrow_len * math.cos(h_rad)
            painter.setPen(QPen(QColor(255, 80, 80), 2))
            painter.drawLine(pos, QPointF(ax, ay))

        # Corner labels
        painter.setPen(QColor(80, 120, 80))
        painter.setFont(QFont("Consolas", 7))
        painter.drawText(5, h - 4, f"{lat_min:.6f}, {lon_min:.6f}")
        painter.drawText(5, 12, f"{lat_max:.6f}, {lon_max:.6f}")

        # Scale bar
        self._draw_scale_bar(painter, w, h, lat_mid, scale, cos_lat)

        painter.end()

    def _draw_scale_bar(self, painter, w, h, lat_mid, scale, cos_lat):
        for dist_m in [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000]:
            deg = dist_m / (111_320 * cos_lat)
            px = deg * cos_lat * scale
            if 30 < px < 100:
                break
        else:
            return

        bar_x = w - 15 - px
        bar_y = h - 10
        painter.setPen(QPen(QColor(150, 180, 150), 2))
        painter.drawLine(QPointF(bar_x, bar_y), QPointF(bar_x + px, bar_y))
        painter.drawLine(QPointF(bar_x, bar_y - 3), QPointF(bar_x, bar_y + 3))
        painter.drawLine(QPointF(bar_x + px, bar_y - 3), QPointF(bar_x + px, bar_y + 3))

        painter.setPen(QColor(150, 180, 150))
        painter.setFont(QFont("Consolas", 7))
        label = f"{dist_m}m" if dist_m < 1000 else f"{dist_m/1000:.0f}km"
        painter.drawText(QPointF(bar_x + px / 2 - 10, bar_y - 5), label)
