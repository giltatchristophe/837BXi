import re
import threading
from PySide6.QtCore import QObject, Signal, QTimer


_PING_RE = re.compile(r"Ping #(\d+)")


class GUIAdapter(QObject):
    """Bridges DeltaTXiStoreData.run_with_gui() callbacks to Qt signals.

    log_signal/ping_signal are emitted from the acquisition thread
    (threading.Thread). raw ping data uses a lock-free handoff:
    the acq thread writes to _pending_ping, the main thread polls it
    via a QTimer — zero risk of blocking acquisition.
    """

    log_signal = Signal(str)
    ping_signal = Signal(int)
    fan_update = Signal(bytes, float, int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._is_running = True
        self.fan_enabled = False
        self._pending_ping = None
        self._ping_lock = threading.Lock()

        self._fan_timer = QTimer(self)
        self._fan_timer.setInterval(100)  # poll at 10 Hz max — plenty for display
        self._fan_timer.timeout.connect(self._flush_pending_ping)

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
        """Called from acquisition thread. Stores latest ping for main-thread poll."""
        with self._ping_lock:
            self._pending_ping = (ping_data, range_m, data_points, ping_num)

    def start_fan_poll(self):
        self._fan_timer.start()

    def stop_fan_poll(self):
        self._fan_timer.stop()

    def _flush_pending_ping(self):
        """Main-thread timer callback — emits fan_update if a new ping arrived."""
        with self._ping_lock:
            data = self._pending_ping
            self._pending_ping = None
        if data is not None:
            self.fan_update.emit(*data)
