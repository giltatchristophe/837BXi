import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QSplitter, QCheckBox
from PySide6.QtCore import Qt

from cosma.gui.track_plotter import TrackPlotterWidget
from cosma.gui.nav_panel import NavPanelWidget
from cosma.gui.log_panel import LogPanel
from cosma.gui.light_fan_widget import LightFanWidget
from cosma.gui.adapter import GUIAdapter

_POLL_INTERVAL_MS = 200


class SurveyDashboard(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._collector = None
        self._adapter = None
        self._ping_times = []

        self.track_plotter = TrackPlotterWidget()
        self.nav_panel = NavPanelWidget()
        self.log_panel = LogPanel()
        self.fan_widget = LightFanWidget()
        self.fan_widget.setVisible(False)

        self._fan_toggle = QCheckBox(" Sonar Fan Display")
        self._fan_toggle.setStyleSheet(
            "QCheckBox { color: #00cc66; font: bold 10pt Consolas; padding: 4px; }"
            "QCheckBox::indicator { width: 16px; height: 16px; }"
            "QCheckBox::indicator:unchecked { border: 2px solid #00cc66; background: #1a1a2e; }"
            "QCheckBox::indicator:checked { border: 2px solid #00cc66; background: #00cc66; }"
        )
        self._fan_toggle.toggled.connect(self._on_fan_toggled)

        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self._fan_toggle)
        right_layout.addWidget(self.fan_widget, stretch=5)
        right_layout.addWidget(self.nav_panel, stretch=3)
        right_layout.addWidget(self.log_panel, stretch=2)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.track_plotter)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 7)
        splitter.setStretchFactor(1, 3)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(_POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_nav)

    def _on_fan_toggled(self, checked):
        self.fan_widget.setVisible(checked)
        if self._adapter is not None:
            self._adapter.fan_enabled = checked
            if checked:
                self._adapter.start_fan_poll()
            else:
                self._adapter.stop_fan_poll()

    def set_collector(self, collector):
        self._collector = collector
        if collector is not None:
            self._poll_timer.start()
        else:
            self._poll_timer.stop()

    def set_adapter(self, adapter: GUIAdapter):
        if self._adapter is not None:
            try:
                self._adapter.log_signal.disconnect(self.log_panel.append_log)
                self._adapter.ping_signal.disconnect(self._on_ping)
                self._adapter.fan_update.disconnect(self._on_raw_ping)
                self._adapter.stop_fan_poll()
            except RuntimeError:
                pass
        self._adapter = adapter
        if adapter is not None:
            adapter.log_signal.connect(self.log_panel.append_log)
            adapter.ping_signal.connect(self._on_ping)
            adapter.fan_update.connect(self._on_raw_ping)
            adapter.fan_enabled = self._fan_toggle.isChecked()
            if self._fan_toggle.isChecked():
                adapter.start_fan_poll()

    def _poll_nav(self):
        if self._collector is None:
            return
        try:
            gps = self._collector.get_gps_data()
            att = self._collector.get_attitude_data()
        except Exception:
            return

        now = time.time()
        gps_ts = gps.get('timestamp', 0.0)
        att_ts = att.get('timestamp', 0.0)
        gps_age = now - gps_ts if gps_ts > 0 else float('inf')
        att_age = now - att_ts if att_ts > 0 else float('inf')

        lat = gps.get('lat', 0.0)
        lon = gps.get('lon', 0.0)
        heading = gps.get('heading', 0.0) if gps.get('heading_valid', False) else att.get('yaw', 0.0)
        pitch = att.get('pitch', 0.0)
        roll = att.get('roll', 0.0)
        speed = gps.get('speed', 0.0)

        self.nav_panel.update_nav(heading, pitch, roll, lat, lon, speed, gps_age, att_age)

        if lat != 0.0 or lon != 0.0:
            self.track_plotter.add_point(lat, lon, heading)

    def _on_ping(self, ping_num):
        now = time.monotonic()
        self._ping_times.append(now)
        cutoff = now - 5.0
        self._ping_times = [t for t in self._ping_times if t > cutoff]

    def _on_raw_ping(self, ping_data, range_m, data_points, ping_num):
        self.fan_widget.update_from_raw(ping_data, range_m, data_points, ping_num)

    def get_ping_rate(self):
        cutoff = time.monotonic() - 5.0
        self._ping_times = [t for t in self._ping_times if t > cutoff]
        if len(self._ping_times) < 2:
            return 0.0
        span = self._ping_times[-1] - self._ping_times[0]
        if span <= 0:
            return 0.0
        return (len(self._ping_times) - 1) / span
