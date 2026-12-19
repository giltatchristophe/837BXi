import math
import time
from collections import deque

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QPainter, QPen, QColor, QBrush, QPolygonF, QFont
from PySide6.QtWidgets import QWidget

from cosma.gui.geo import (
    TrackPoint,
    equirect_project,
    compute_view_transform,
    swath_half_width,
    format_dms,
)

_BG_COLOR = QColor(0x1A, 0x1A, 0x2E)
_GRID_COLOR = QColor(0x44, 0x44, 0x66)
_TRACK_COLOR = QColor(0xFF, 0xFF, 0x00)
_COVERAGE_COLOR = QColor(0x00, 0xFF, 0xFF, 0x40)
_VESSEL_COLOR = QColor(0xFF, 0xFF, 0xFF)
_LABEL_COLOR = QColor(0x88, 0x88, 0xAA)
_SCALE_COLOR = QColor(0xCC, 0xCC, 0xCC)


class TrackPlotterWidget(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._points: deque[TrackPoint] = deque(maxlen=50000)
        self._depth_estimate: float = 50.0
        self._pan_offset = QPointF(0, 0)
        self._zoom: float = 1.0
        self._last_mouse_pos = QPointF()
        self.setMinimumSize(400, 300)

    def add_point(self, lat, lon, heading, depth_estimate=None):
        ts = time.monotonic()
        self._points.append(TrackPoint(lat, lon, heading, ts))
        if depth_estimate is not None:
            self._depth_estimate = depth_estimate
        self.update()

    def set_depth_estimate(self, depth_m: float):
        self._depth_estimate = depth_m
        self.update()

    def clear(self):
        self._points.clear()
        self._pan_offset = QPointF(0, 0)
        self._zoom = 1.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()

        painter.fillRect(self.rect(), _BG_COLOR)

        if not self._points:
            painter.setPen(_LABEL_COLOR)
            painter.drawText(self.rect(), Qt.AlignCenter, "No track data")
            painter.end()
            return

        vt = compute_view_transform(self._points, w, h, margin=60)
        scale = vt.scale * self._zoom
        ox = vt.offset_x + self._pan_offset.x()
        oy = vt.offset_y + self._pan_offset.y()

        self._draw_grid(painter, vt, scale, ox, oy, w, h)
        self._draw_coverage(painter, vt, scale, ox, oy)
        self._draw_track(painter, vt, scale, ox, oy)
        self._draw_vessel(painter, vt, scale, ox, oy)
        self._draw_scale_bar(painter, scale, w, h)

        painter.end()

    def _to_screen(self, lat, lon, vt, scale, ox, oy):
        mx, my = equirect_project(lat, lon, vt.center_lat, vt.center_lon)
        sx = mx * scale + ox
        sy = -my * scale + oy
        return sx, sy

    def _draw_grid(self, painter, vt, scale, ox, oy, w, h):
        painter.setPen(QPen(_GRID_COLOR, 1, Qt.DotLine))
        font = QFont("Monospace", 8)
        painter.setFont(font)

        if len(self._points) < 2:
            return

        lats = [p.lat for p in self._points]
        lons = [p.lon for p in self._points]
        lat_min, lat_max = min(lats), max(lats)
        lon_min, lon_max = min(lons), max(lons)

        lat_range = lat_max - lat_min
        lon_range = lon_max - lon_min
        if lat_range < 1e-6:
            lat_range = 0.002
        if lon_range < 1e-6:
            lon_range = 0.002

        lat_step = self._nice_step(lat_range / 4)
        lon_step = self._nice_step(lon_range / 4)

        lat_start = math.floor(lat_min / lat_step) * lat_step
        lon_start = math.floor(lon_min / lon_step) * lon_step

        lat = lat_start
        while lat <= lat_max + lat_step:
            _, sy = self._to_screen(lat, lon_min, vt, scale, ox, oy)
            if 0 <= sy <= h:
                painter.drawLine(QPointF(0, sy), QPointF(w, sy))
                painter.setPen(_LABEL_COLOR)
                painter.drawText(QPointF(4, sy - 2), format_dms(lat))
                painter.setPen(QPen(_GRID_COLOR, 1, Qt.DotLine))
            lat += lat_step

        lon = lon_start
        while lon <= lon_max + lon_step:
            sx, _ = self._to_screen(lat_min, lon, vt, scale, ox, oy)
            if 0 <= sx <= w:
                painter.drawLine(QPointF(sx, 0), QPointF(sx, h))
                painter.setPen(_LABEL_COLOR)
                painter.drawText(QPointF(sx + 2, h - 4), format_dms(lon))
                painter.setPen(QPen(_GRID_COLOR, 1, Qt.DotLine))
            lon += lon_step

    @staticmethod
    def _nice_step(rough):
        exp = math.floor(math.log10(max(rough, 1e-12)))
        frac = rough / (10 ** exp)
        if frac <= 1.5:
            nice = 1
        elif frac <= 3.5:
            nice = 2
        elif frac <= 7.5:
            nice = 5
        else:
            nice = 10
        return nice * (10 ** exp)

    def _draw_coverage(self, painter, vt, scale, ox, oy):
        painter.setPen(QPen(_COVERAGE_COLOR, 1))
        painter.setBrush(QBrush(_COVERAGE_COLOR))
        hw = swath_half_width(self._depth_estimate)

        pts = self._points
        for i in range(len(pts)):
            pt = pts[i]
            heading_rad = math.radians(pt.heading)
            perp = heading_rad + math.pi / 2

            dx = hw * math.sin(perp)
            dy = hw * math.cos(perp)

            lat_per_m = 1.0 / 111320.0
            lon_per_m = 1.0 / (111320.0 * math.cos(math.radians(pt.lat)))

            lat1 = pt.lat + dy * lat_per_m
            lon1 = pt.lon + dx * lon_per_m
            lat2 = pt.lat - dy * lat_per_m
            lon2 = pt.lon - dx * lon_per_m

            sx1, sy1 = self._to_screen(lat1, lon1, vt, scale, ox, oy)
            sx2, sy2 = self._to_screen(lat2, lon2, vt, scale, ox, oy)

            if i + 1 < len(pts):
                npt = pts[i + 1]
                n_heading_rad = math.radians(npt.heading)
                n_perp = n_heading_rad + math.pi / 2
                n_dx = hw * math.sin(n_perp)
                n_dy = hw * math.cos(n_perp)
                n_lat_per_m = 1.0 / 111320.0
                n_lon_per_m = 1.0 / (111320.0 * math.cos(math.radians(npt.lat)))
                nlat1 = npt.lat + n_dy * n_lat_per_m
                nlon1 = npt.lon + n_dx * n_lon_per_m
                nlat2 = npt.lat - n_dy * n_lat_per_m
                nlon2 = npt.lon - n_dx * n_lon_per_m
                nsx1, nsy1 = self._to_screen(nlat1, nlon1, vt, scale, ox, oy)
                nsx2, nsy2 = self._to_screen(nlat2, nlon2, vt, scale, ox, oy)
                quad = QPolygonF([
                    QPointF(sx1, sy1), QPointF(nsx1, nsy1),
                    QPointF(nsx2, nsy2), QPointF(sx2, sy2),
                ])
                painter.drawPolygon(quad)
            else:
                painter.drawLine(QPointF(sx1, sy1), QPointF(sx2, sy2))

    def _draw_track(self, painter, vt, scale, ox, oy):
        if len(self._points) < 2:
            return
        painter.setPen(QPen(_TRACK_COLOR, 2))
        for i in range(len(self._points) - 1):
            p1 = self._points[i]
            p2 = self._points[i + 1]
            sx1, sy1 = self._to_screen(p1.lat, p1.lon, vt, scale, ox, oy)
            sx2, sy2 = self._to_screen(p2.lat, p2.lon, vt, scale, ox, oy)
            painter.drawLine(QPointF(sx1, sy1), QPointF(sx2, sy2))

    def _draw_vessel(self, painter, vt, scale, ox, oy):
        last = self._points[-1]
        sx, sy = self._to_screen(last.lat, last.lon, vt, scale, ox, oy)
        heading_rad = math.radians(last.heading)

        size = 12.0
        tip = QPointF(sx + size * math.sin(heading_rad),
                       sy - size * math.cos(heading_rad))
        left = QPointF(sx + size * 0.5 * math.sin(heading_rad - 2.4),
                        sy - size * 0.5 * math.cos(heading_rad - 2.4))
        right = QPointF(sx + size * 0.5 * math.sin(heading_rad + 2.4),
                         sy - size * 0.5 * math.cos(heading_rad + 2.4))

        triangle = QPolygonF([tip, left, right])
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(_VESSEL_COLOR))
        painter.drawPolygon(triangle)

    def _draw_scale_bar(self, painter, scale, w, h):
        if scale <= 0:
            return
        target_px = 100
        meters = target_px / scale
        nice_m = self._nice_scale(meters)
        bar_px = nice_m * scale

        x0 = w - bar_px - 20
        y0 = h - 30

        painter.setPen(QPen(_SCALE_COLOR, 2))
        painter.drawLine(QPointF(x0, y0), QPointF(x0 + bar_px, y0))
        painter.drawLine(QPointF(x0, y0 - 4), QPointF(x0, y0 + 4))
        painter.drawLine(QPointF(x0 + bar_px, y0 - 4), QPointF(x0 + bar_px, y0 + 4))

        font = QFont("Monospace", 8)
        painter.setFont(font)
        if nice_m >= 1000:
            label = f"{nice_m / 1000:.0f} km"
        else:
            label = f"{nice_m:.0f} m"
        painter.drawText(QPointF(x0 + bar_px / 2 - 15, y0 - 6), label)

    @staticmethod
    def _nice_scale(meters):
        candidates = [1, 2, 5, 10, 20, 50, 100, 200, 500,
                      1000, 2000, 5000, 10000, 20000, 50000]
        for c in candidates:
            if c >= meters * 0.5:
                return c
        return candidates[-1]

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        factor = 1.15 if delta > 0 else 1.0 / 1.15
        self._zoom *= factor
        self._zoom = max(0.01, min(self._zoom, 1000.0))
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MiddleButton:
            self._last_mouse_pos = event.position()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MiddleButton:
            delta = event.position() - self._last_mouse_pos
            self._pan_offset += delta
            self._last_mouse_pos = event.position()
            self.update()
