import re
from PySide6.QtCore import QObject, Signal


_PING_RE = re.compile(r"Ping #(\d+)")


class GUIAdapter(QObject):
    """Bridges DeltaTXiStoreData.run_with_gui() callbacks to Qt signals."""

    log_signal = Signal(str)
    ping_signal = Signal(int)
    raw_ping_signal = Signal(bytes, float, int, int)  # ping_data, range_m, data_points, ping_num

    def __init__(self, parent=None):
        super().__init__(parent)
        self._is_running = True
        self.fan_enabled = False

    @property
    def is_running(self):
        return self._is_running

    @is_running.setter
    def is_running(self, value: bool):
        self._is_running = value

    def log_message(self, message: str):
        self.log_signal.emit(message)
        m = _PING_RE.search(message)
        if m:
            self.ping_signal.emit(int(m.group(1)))

    def send_raw_ping(self, ping_data: bytes, range_m: float,
                      data_points: int, ping_num: int):
        self.raw_ping_signal.emit(ping_data, range_m, data_points, ping_num)
