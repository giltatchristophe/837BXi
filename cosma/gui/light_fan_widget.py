"""Lightweight fan display for Raspberry Pi — no DFT beamforming.

Uses raw I/Q channel amplitudes (16 channels) with interpolation
to draw an approximate sonar profile. Very low CPU cost.
"""
import math
import numpy as np

from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPainter, QPen, QColor, QBrush, QPainterPath, QFont

from cosma.beamformer import _RAW_SECTION_OFFSET

_NUM_CHANNELS = 16
_SECTOR_DEG = 120.0


def _extract_channel_envelopes(ping_data: bytes, data_points: int = 500):
    """Extract amplitude envelopes from 16 I/Q channels. O(n) — no matrix ops."""
    raw_offset = _RAW_SECTION_OFFSET + 272
    n_values = data_points * _NUM_CHANNELS * 2
    raw = np.frombuffer(ping_data, dtype=np.int16,
                        offset=raw_offset, count=n_values)
    # QI interleaving: even=Q, odd=I, sample-major layout
    iq = raw.reshape(data_points, _NUM_CHANNELS * 2)
    q_all = iq[:, 0::2].astype(np.float32)
    i_all = iq[:, 1::2].astype(np.float32)
    amplitude = np.sqrt(i_all ** 2 + q_all ** 2)
    return amplitude  # shape: (data_points, 16)


def _find_peaks(amplitude: np.ndarray, skip: int = 20):
    """Find peak sample per channel, skipping near-field."""
    peaks = np.argmax(amplitude[skip:], axis=0) + skip
    peak_vals = np.array([amplitude[peaks[c], c] for c in range(_NUM_CHANNELS)])
    return peaks, peak_vals


class LightFanWidget(QWidget):
    """Lightweight sonar fan — 16-channel amplitude, no beamforming."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._channel_ranges = None
        self._channel_amplitudes = None
        self._range_m = 10.0
        self._data_points = 500
        self._ping_number = 0
        self.setMinimumSize(200, 200)

    def update_from_raw(self, ping_data: bytes, range_m: float = 10.0,
                        data_points: int = 500, ping_number: int = 0):
        """Process raw ping data and update display. Very fast."""
        try:
            amp = _extract_channel_envelopes(ping_data, data_points)
            peaks, peak_vals = _find_peaks(amp)

            range_per_sample = range_m / data_points
            self._channel_ranges = peaks * range_per_sample
            max_amp = peak_vals.max()
            self._channel_amplitudes = (peak_vals / max_amp * 255).astype(int) if max_amp > 0 else np.zeros(_NUM_CHANNELS, dtype=int)
            self._range_m = range_m
            self._data_points = data_points
            self._ping_number = ping_number
            self.update()
        except Exception:
            pass

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()
        painter.fillRect(0, 0, w, h, QColor(0, 0, 0))

        margin = 30
        half_sector = _SECTOR_DEG / 2.0
        half_rad = math.radians(half_sector)
        fan_span = 2 * math.sin(half_rad)

        fan_w = w - 2 * margin
        fan_h = h - margin - 20
        scale_x = fan_w / fan_span
        scale_y = fan_h / 1.05
        scale = min(scale_x, scale_y)

        cx = w / 2
        cy = margin

        self._draw_range_arcs(painter, cx, cy, scale, half_sector)

        if self._channel_ranges is not None:
            self._draw_profile(painter, cx, cy, scale)

        # Info
        painter.setPen(QColor(0, 200, 0))
        painter.setFont(QFont("Consolas", 9))
        painter.drawText(5, h - 5, f"Ping {self._ping_number}  R:{self._range_m:.0f}m")
        painter.end()

    def _draw_range_arcs(self, painter, cx, cy, scale, half_sector):
        pen = QPen(QColor(30, 50, 30), 1, Qt.DashLine)
        painter.setPen(pen)
        start_qt = int((90 - half_sector) * 16)
        span_qt = int(_SECTOR_DEG * 16)

        for frac in [0.25, 0.5, 0.75, 1.0]:
            r = frac * scale
            painter.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), start_qt, span_qt)

        painter.setPen(QPen(QColor(30, 50, 30), 1))
        for a in [-half_sector, 0, half_sector]:
            rad = math.radians(a)
            painter.drawLine(QPointF(cx, cy),
                             QPointF(cx + scale * math.sin(rad),
                                     cy + scale * math.cos(rad)))

    def _draw_profile(self, painter, cx, cy, scale):
        ranges = self._channel_ranges
        amps = self._channel_amplitudes
        angle_step = _SECTOR_DEG / (_NUM_CHANNELS - 1)
        start_angle = -_SECTOR_DEG / 2

        # Colored dots at channel positions
        for c in range(_NUM_CHANNELS):
            frac = min(ranges[c] / self._range_m, 1.0)
            if frac <= 0:
                continue
            r = frac * scale
            angle = start_angle + c * angle_step
            rad = math.radians(angle)
            x = cx + r * math.sin(rad)
            y = cy + r * math.cos(rad)

            color = self._amp_color(amps[c])
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(color))
            painter.drawEllipse(QPointF(x, y), 4, 4)

        # Interpolated profile line (smooth through 16 points)
        path = QPainterPath()
        n_interp = 64
        angles_ch = np.array([start_angle + c * angle_step for c in range(_NUM_CHANNELS)])
        ranges_ch = ranges.copy()

        angles_fine = np.linspace(-_SECTOR_DEG / 2, _SECTOR_DEG / 2, n_interp)
        ranges_fine = np.interp(angles_fine, angles_ch, ranges_ch)

        started = False
        for i in range(n_interp):
            frac = min(ranges_fine[i] / self._range_m, 1.0)
            if frac <= 0:
                started = False
                continue
            r = frac * scale
            rad = math.radians(angles_fine[i])
            x = cx + r * math.sin(rad)
            y = cy + r * math.cos(rad)
            if not started:
                path.moveTo(x, y)
                started = True
            else:
                path.lineTo(x, y)

        painter.setPen(QPen(QColor(255, 255, 255), 1.5))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

    @staticmethod
    def _amp_color(amp: int) -> QColor:
        t = amp / 255.0
        if t < 0.33:
            return QColor(0, int(t * 3 * 200), int(t * 3 * 255))
        elif t < 0.66:
            f = (t - 0.33) * 3
            return QColor(int(f * 255), 200, int(255 - f * 255))
        else:
            f = (t - 0.66) * 3
            return QColor(255, int(200 - f * 100), 0)
