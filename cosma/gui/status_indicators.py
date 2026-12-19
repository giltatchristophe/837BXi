from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPainter, QColor, QBrush, QFont
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel

_GREEN = QColor(0x00, 0xCC, 0x66)
_RED = QColor(0xFF, 0x33, 0x33)
_GRAY = QColor(0x66, 0x66, 0x66)


class StatusIndicator(QWidget):

    def __init__(self, label="", parent=None):
        super().__init__(parent)
        self._color = _GRAY
        self._label = label
        self.setFixedHeight(22)
        self.setMinimumWidth(80)

    def set_status(self, connected: bool, label: str = None):
        self._color = _GREEN if connected else _RED
        if label is not None:
            self._label = label
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        dot_r = 6
        painter.setBrush(QBrush(self._color))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(4, (self.height() - dot_r * 2) // 2, dot_r * 2, dot_r * 2)

        font = QFont("Monospace", 8)
        painter.setFont(font)
        painter.setPen(QColor(0xCC, 0xCC, 0xCC))
        painter.drawText(dot_r * 2 + 10, self.height() // 2 + 4, self._label)

        painter.end()


class StatusBar(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)

        self._sonar = StatusIndicator("Sonar: --")
        self._mavlink = StatusIndicator("MAVLink: --")
        self._ping_rate = StatusIndicator("Ping: --")
        self._file = StatusIndicator("File: --")

        layout.addWidget(self._sonar)
        layout.addWidget(self._mavlink)
        layout.addWidget(self._ping_rate)
        layout.addWidget(self._file)
        layout.addStretch()

    def update_sonar(self, connected: bool):
        label = "Sonar: OK" if connected else "Sonar: --"
        self._sonar.set_status(connected, label)

    def update_mavlink(self, connected: bool, age: float = 0.0):
        if connected:
            label = f"MAVLink: {age:.1f}s"
        else:
            label = "MAVLink: --"
        self._mavlink.set_status(connected, label)

    def update_ping_rate(self, rate: float):
        connected = rate > 0
        self._ping_rate.set_status(connected, f"Ping: {rate:.1f}/s")

    def update_file(self, filename: str, size_bytes: int):
        if filename:
            size_kb = size_bytes / 1024
            label = f"File: {size_kb:.0f}KB"
        else:
            label = "File: --"
        self._file.set_status(bool(filename), label)
