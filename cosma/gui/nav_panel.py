import math

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPainter, QPen, QColor, QBrush, QFont, QPolygonF
from PySide6.QtWidgets import QWidget

from cosma.gui.geo import format_coordinate, mps_to_knots

_BG = QColor(0x1A, 0x1A, 0x2E)
_FG = QColor(0xDD, 0xDD, 0xDD)
_STALE = QColor(0xFF, 0x44, 0x44)
_GREEN = QColor(0x00, 0xCC, 0x66)
_YELLOW = QColor(0xFF, 0xCC, 0x00)
_RED = QColor(0xFF, 0x33, 0x33)
_COMPASS_RING = QColor(0x66, 0x66, 0x88)
_COMPASS_CARD = QColor(0x33, 0x33, 0x55)

_STALE_THRESHOLD = 2.0


class NavPanelWidget(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._heading = 0.0
        self._pitch = 0.0
        self._roll = 0.0
        self._lat = 0.0
        self._lon = 0.0
        self._speed_kn = 0.0
        self._gps_age = float('inf')
        self._attitude_age = float('inf')
        self.setMinimumSize(220, 500)
        self.setMaximumWidth(300)

    def update_nav(self, heading, pitch, roll, lat, lon, speed_mps,
                   gps_age, attitude_age):
        self._heading = heading
        self._pitch = pitch
        self._roll = roll
        self._lat = lat
        self._lon = lon
        self._speed_kn = mps_to_knots(speed_mps)
        self._gps_age = gps_age
        self._attitude_age = attitude_age
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), _BG)

        w = self.width()
        compass_size = min(w - 20, 180)
        y_cursor = 10

        self._draw_compass(painter, w, y_cursor, compass_size)
        y_cursor += compass_size + 10

        self._draw_pitch_roll(painter, 10, y_cursor, w - 20)
        y_cursor += 60

        self._draw_position(painter, 10, y_cursor, w - 20)
        y_cursor += 70

        self._draw_speed(painter, 10, y_cursor, w - 20)

        painter.end()

    def _gps_color(self):
        if self._gps_age > _STALE_THRESHOLD or self._lat == 0.0 and self._lon == 0.0:
            return _STALE
        return _FG

    def _attitude_color(self):
        if self._attitude_age > _STALE_THRESHOLD:
            return _STALE
        return _FG

    def _draw_compass(self, painter, panel_w, y_top, size):
        cx = panel_w / 2
        cy = y_top + size / 2
        r = size / 2 - 4

        painter.setPen(QPen(_COMPASS_RING, 2))
        painter.setBrush(QBrush(_COMPASS_CARD))
        painter.drawEllipse(QPointF(cx, cy), r, r)

        painter.save()
        painter.translate(cx, cy)
        painter.rotate(-self._heading)

        font_sm = QFont("Monospace", 8)
        font_lg = QFont("Monospace", 10, QFont.Bold)
        painter.setFont(font_sm)

        cardinals = {0: "N", 90: "E", 180: "S", 270: "W"}
        for deg in range(0, 360, 10):
            painter.save()
            painter.rotate(deg)
            inner = r - 12 if deg % 30 == 0 else r - 6
            painter.setPen(QPen(_COMPASS_RING, 1))
            painter.drawLine(QPointF(0, -inner), QPointF(0, -r + 2))

            if deg in cardinals:
                painter.setFont(font_lg)
                painter.setPen(self._gps_color())
                painter.drawText(QPointF(-5, -r + 24), cardinals[deg])
                painter.setFont(font_sm)
            painter.restore()

        # vessel triangle (fixed, points up = north)
        tri_size = 8
        tri = QPolygonF([
            QPointF(0, -tri_size),
            QPointF(-tri_size * 0.6, tri_size * 0.4),
            QPointF(tri_size * 0.6, tri_size * 0.4),
        ])
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0xFF, 0xFF, 0xFF)))
        painter.drawPolygon(tri)

        painter.restore()

        # heading text below compass
        color = self._gps_color()
        painter.setPen(color)
        font_hdg = QFont("Monospace", 14, QFont.Bold)
        painter.setFont(font_hdg)
        if self._gps_age > _STALE_THRESHOLD and self._lat == 0.0:
            hdg_text = "No Fix"
        else:
            hdg_text = f"{self._heading:.1f}\u00b0"
        rect = QRectF(0, cy + r + 2, panel_w, 22)
        painter.drawText(rect, Qt.AlignHCenter, hdg_text)

    def _draw_pitch_roll(self, painter, x, y, w):
        color = self._attitude_color()
        painter.setPen(color)
        font = QFont("Monospace", 11, QFont.Bold)
        painter.setFont(font)

        if self._attitude_age > _STALE_THRESHOLD:
            painter.drawText(QPointF(x, y + 16), "P: No IMU")
            painter.drawText(QPointF(x, y + 36), "R: No IMU")
            return

        bar_w = w - 80
        bar_h = 14
        center_x = x + 40 + bar_w / 2

        # Pitch bar
        painter.drawText(QPointF(x, y + 13), f"P:{self._pitch:+6.1f}\u00b0")
        self._draw_bar(painter, center_x, y + 2, bar_w, bar_h, self._pitch)

        # Roll bar
        painter.drawText(QPointF(x, y + 38), f"R:{self._roll:+6.1f}\u00b0")
        self._draw_bar(painter, center_x, y + 27, bar_w, bar_h, self._roll)

    def _draw_bar(self, painter, cx, y, w, h, value):
        painter.setPen(QPen(_COMPASS_RING, 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(cx - w / 2, y, w, h))

        # center mark
        painter.drawLine(QPointF(cx, y), QPointF(cx, y + h))

        abs_val = abs(value)
        if abs_val < 5:
            bar_color = _GREEN
        elif abs_val < 10:
            bar_color = _YELLOW
        else:
            bar_color = _RED

        norm = max(-1.0, min(1.0, value / 30.0))
        bar_len = norm * (w / 2)

        painter.setBrush(QBrush(bar_color))
        painter.setPen(Qt.NoPen)
        if bar_len >= 0:
            painter.drawRect(QRectF(cx, y + 1, bar_len, h - 2))
        else:
            painter.drawRect(QRectF(cx + bar_len, y + 1, -bar_len, h - 2))

    def _draw_position(self, painter, x, y, w):
        color = self._gps_color()
        painter.setPen(color)
        font = QFont("Monospace", 12, QFont.Bold)
        painter.setFont(font)

        if self._gps_age > _STALE_THRESHOLD and self._lat == 0.0 and self._lon == 0.0:
            painter.drawText(QPointF(x, y + 18), "LAT: No Fix")
            painter.drawText(QPointF(x, y + 40), "LON: No Fix")
        else:
            lat_str = format_coordinate(self._lat, is_lat=True)
            lon_str = format_coordinate(self._lon, is_lat=False)
            painter.drawText(QPointF(x, y + 18), f"LAT: {lat_str}")
            painter.drawText(QPointF(x, y + 40), f"LON: {lon_str}")

        font_sm = QFont("Monospace", 8)
        painter.setFont(font_sm)
        if self._gps_age < float('inf'):
            age_str = f"GPS age: {self._gps_age:.1f}s"
        else:
            age_str = "GPS age: --"
        painter.setPen(_COMPASS_RING)
        painter.drawText(QPointF(x, y + 58), age_str)

    def _draw_speed(self, painter, x, y, w):
        color = self._gps_color()
        painter.setPen(color)
        font = QFont("Monospace", 16, QFont.Bold)
        painter.setFont(font)

        if self._gps_age > _STALE_THRESHOLD and self._lat == 0.0:
            painter.drawText(QPointF(x, y + 22), "-- kn")
        else:
            painter.drawText(QPointF(x, y + 22), f"{self._speed_kn:.1f} kn")
