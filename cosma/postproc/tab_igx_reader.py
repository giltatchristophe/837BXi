"""IGX Reader tab — replay IGX file with sonar fan display, nav data, and position tracker."""
import pathlib
import struct
import time

import numpy as np
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QFileDialog, QSlider, QGroupBox, QGridLayout,
    QFrame, QSplitter,
)
from PySide6.QtCore import Qt, QTimer, Signal, QThread

from cosma.postproc.fan_widget import FanWidget
from cosma.postproc.track_widget import TrackWidget
from cosma.igx_reader import read_ping_nav, read_ping_timestamp, IGXNavData
from cosma.beamformer import Beamformer, BeamformerConfig


class IGXLoaderWorker(QThread):
    """Loads and beamforms one ping in background."""
    result = Signal(object, object, object, float, int)  # ranges, intensities, nav, range_m, ping_num

    def __init__(self, data: bytes, ping_offset: int, ping_index: int,
                 beamformer: Beamformer, range_m: float, data_points: int,
                 parent=None):
        super().__init__(parent)
        self._data = data
        self._offset = ping_offset
        self._ping_index = ping_index
        self._beamformer = beamformer
        self._range_m = range_m
        self._data_points = data_points

    def run(self):
        nav = read_ping_nav(self._data, self._offset)
        ping_size = struct.unpack_from('<I', self._data, self._offset + 4)[0]
        ping_data = self._data[self._offset:self._offset + ping_size]

        result = self._beamformer.beamform_ping(
            ping_data, range_m=self._range_m, data_points=self._data_points
        )
        self.result.emit(
            result.beam_ranges, result.beam_intensities,
            nav, self._range_m, self._ping_index + 1
        )


class IGXReaderTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._igx_path = None
        self._data = None
        self._ping_size = 0
        self._n_pings = 0
        self._current_ping = 0
        self._range_m = 10.0
        self._data_points = 500
        self._beamformer = None
        self._playing = False
        self._play_timer = QTimer()
        self._play_timer.timeout.connect(self._next_ping)
        self._worker = None
        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)

        # Top: file select
        file_row = QHBoxLayout()
        self._igx_btn = QPushButton("Open IGX")
        self._igx_label = QLabel("No file loaded")
        file_row.addWidget(self._igx_btn)
        file_row.addWidget(self._igx_label, 1)
        self._igx_btn.clicked.connect(self._open_igx)
        main_layout.addLayout(file_row)

        # Splitter: left = fan + controls, right = track + nav
        splitter = QSplitter(Qt.Horizontal)

        # Left panel: fan display
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self._fan = FanWidget()
        self._fan.setMinimumHeight(300)
        left_layout.addWidget(self._fan, 1)
        splitter.addWidget(left)

        # Right panel: track + nav data
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)

        self._track = TrackWidget()
        self._track.setMinimumSize(250, 250)
        right_layout.addWidget(self._track, 1)

        # Nav data group
        nav_group = QGroupBox("Navigation")
        nav_grid = QGridLayout(nav_group)
        nav_grid.setSpacing(4)

        self._lbl_lat = self._nav_label(nav_grid, "Lat:", 0)
        self._lbl_lon = self._nav_label(nav_grid, "Lon:", 1)
        self._lbl_heading = self._nav_label(nav_grid, "Heading:", 2)
        self._lbl_pitch = self._nav_label(nav_grid, "Pitch:", 0, col=2)
        self._lbl_roll = self._nav_label(nav_grid, "Roll:", 1, col=2)
        self._lbl_speed = self._nav_label(nav_grid, "Speed:", 2, col=2)
        self._lbl_depth = self._nav_label(nav_grid, "Depth:", 3, col=0)
        self._lbl_time = self._nav_label(nav_grid, "Time:", 3, col=2)

        right_layout.addWidget(nav_group)
        splitter.addWidget(right)
        splitter.setSizes([500, 350])

        main_layout.addWidget(splitter, 1)

        # Playback controls
        ctrl_row = QHBoxLayout()
        self._btn_start = QPushButton("|<")
        self._btn_prev = QPushButton("<")
        self._btn_play = QPushButton("Play")
        self._btn_next = QPushButton(">")
        self._btn_end = QPushButton(">|")
        for btn in [self._btn_start, self._btn_prev, self._btn_play, self._btn_next, self._btn_end]:
            btn.setFixedWidth(60)
            btn.setEnabled(False)
            ctrl_row.addWidget(btn)

        self._slider = QSlider(Qt.Horizontal)
        self._slider.setEnabled(False)
        ctrl_row.addWidget(self._slider, 1)

        self._ping_label = QLabel("0 / 0")
        ctrl_row.addWidget(self._ping_label)

        main_layout.addLayout(ctrl_row)

        # Speed control
        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel("Speed:"))
        self._speed_slider = QSlider(Qt.Horizontal)
        self._speed_slider.setRange(1, 100)
        self._speed_slider.setValue(20)
        self._speed_slider.setFixedWidth(150)
        speed_row.addWidget(self._speed_slider)
        self._speed_label = QLabel("20 pings/s")
        speed_row.addWidget(self._speed_label)
        speed_row.addStretch()
        self._speed_slider.valueChanged.connect(self._on_speed_changed)
        main_layout.addLayout(speed_row)

        # Connect controls
        self._btn_start.clicked.connect(self._go_start)
        self._btn_prev.clicked.connect(self._go_prev)
        self._btn_play.clicked.connect(self._toggle_play)
        self._btn_next.clicked.connect(self._go_next)
        self._btn_end.clicked.connect(self._go_end)
        self._slider.valueChanged.connect(self._on_slider)

    def _nav_label(self, grid, name, row, col=0):
        lbl_name = QLabel(name)
        lbl_name.setStyleSheet("color: #80B880; font: 9pt Consolas;")
        lbl_val = QLabel("---")
        lbl_val.setStyleSheet("color: #00FF00; font: 10pt Consolas; font-weight: bold;")
        grid.addWidget(lbl_name, row, col)
        grid.addWidget(lbl_val, row, col + 1)
        return lbl_val

    def _open_igx(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open IGX file", "", "IGX Files (*.IGX *.igx)"
        )
        if not path:
            return

        self._igx_path = pathlib.Path(path)
        self._data = self._igx_path.read_bytes()
        if len(self._data) < 8 or self._data[:3] != b'IGX':
            self._igx_label.setText("Invalid IGX file")
            return

        self._ping_size = struct.unpack_from('<I', self._data, 4)[0]
        self._n_pings = len(self._data) // self._ping_size
        self._igx_label.setText(f"{self._igx_path.name} — {self._n_pings} pings")

        # Read sonar params from first ping
        from cosma.igx_to_p83 import _read_sonar_params
        self._range_m, self._data_points, _ = _read_sonar_params(self._data, 0)

        self._beamformer = Beamformer(BeamformerConfig())

        # Enable controls
        self._slider.setRange(0, self._n_pings - 1)
        self._slider.setValue(0)
        self._slider.setEnabled(True)
        for btn in [self._btn_start, self._btn_prev, self._btn_play, self._btn_next, self._btn_end]:
            btn.setEnabled(True)

        self._track.clear()
        self._current_ping = 0
        self._load_ping(0)

    def _load_ping(self, index):
        if self._data is None or index < 0 or index >= self._n_pings:
            return
        self._current_ping = index
        self._ping_label.setText(f"{index + 1} / {self._n_pings}")

        offset = index * self._ping_size
        nav = read_ping_nav(self._data, offset)
        ts = read_ping_timestamp(self._data, offset)

        # Update nav display
        self._update_nav_display(nav, ts)

        # Add to track
        self._track.add_position(nav.lat, nav.lon, nav.heading_deg)

        # Beamform in background
        if self._worker is not None and self._worker.isRunning():
            return

        self._worker = IGXLoaderWorker(
            self._data, offset, index,
            self._beamformer, self._range_m, self._data_points
        )
        self._worker.result.connect(self._on_beam_result)
        self._worker.start()

    def _on_beam_result(self, ranges, intensities, nav, range_m, ping_num):
        self._fan.update_ping(ranges, intensities, range_m=range_m, ping_number=ping_num)

    def _update_nav_display(self, nav: IGXNavData, ts):
        self._lbl_lat.setText(f"{nav.lat:.7f}" if nav.lat != 0 else "---")
        self._lbl_lon.setText(f"{nav.lon:.7f}" if nav.lon != 0 else "---")
        self._lbl_heading.setText(f"{nav.heading_deg:.1f}°" if nav.hdt_valid else "---")
        self._lbl_pitch.setText(f"{nav.pitch_deg:.2f}°" if nav.prh_valid else "---")
        self._lbl_roll.setText(f"{nav.roll_deg:.2f}°" if nav.prh_valid else "---")
        self._lbl_speed.setText(f"{nav.speed_kn:.1f} kn")
        self._lbl_depth.setText(f"R: {self._range_m:.0f}m")
        self._lbl_time.setText(ts.strftime("%H:%M:%S.%f")[:12] if ts.year > 1970 else "---")

    def _toggle_play(self):
        if self._playing:
            self._playing = False
            self._play_timer.stop()
            self._btn_play.setText("Play")
        else:
            self._playing = True
            self._btn_play.setText("Stop")
            interval = max(10, int(1000 / self._speed_slider.value()))
            self._play_timer.start(interval)

    def _next_ping(self):
        if self._current_ping < self._n_pings - 1:
            idx = self._current_ping + 1
            self._slider.blockSignals(True)
            self._slider.setValue(idx)
            self._slider.blockSignals(False)
            self._load_ping(idx)
        else:
            self._toggle_play()

    def _go_start(self):
        self._track.clear()
        self._slider.setValue(0)
        self._load_ping(0)

    def _go_prev(self):
        if self._current_ping > 0:
            idx = self._current_ping - 1
            self._slider.setValue(idx)
            self._load_ping(idx)

    def _go_next(self):
        if self._current_ping < self._n_pings - 1:
            idx = self._current_ping + 1
            self._slider.setValue(idx)
            self._load_ping(idx)

    def _go_end(self):
        idx = self._n_pings - 1
        self._slider.setValue(idx)
        self._load_ping(idx)

    def _on_slider(self, value):
        self._load_ping(value)

    def _on_speed_changed(self, value):
        self._speed_label.setText(f"{value} pings/s")
        if self._playing:
            interval = max(10, int(1000 / value))
            self._play_timer.setInterval(interval)
