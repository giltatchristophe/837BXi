from datetime import datetime

from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtGui import QFont, QColor, QPalette

_MAX_LINES = 5000


class LogPanel(QPlainTextEdit):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(_MAX_LINES)

        font = QFont("Monospace", 9)
        font.setStyleHint(QFont.Monospace)
        self.setFont(font)

        pal = self.palette()
        pal.setColor(QPalette.Base, QColor(0x12, 0x12, 0x20))
        pal.setColor(QPalette.Text, QColor(0xCC, 0xCC, 0xCC))
        self.setPalette(pal)

    def append_log(self, message: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.appendPlainText(f"[{ts}] {message}")
