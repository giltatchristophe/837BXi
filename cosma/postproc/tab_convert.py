"""IGX → 83P conversion tab — replay IGX through native beamformer."""
import pathlib
import time

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QProgressBar, QFileDialog, QMessageBox,
)

from cosma.postproc.workers import ConvertWorker


class ConvertTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._igx_path = None
        self._out_path = None
        self._worker = None
        self._start_time = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        self._igx_btn = QPushButton("Select IGX file")
        self._igx_label = QLabel("No file selected")
        row = QHBoxLayout()
        row.addWidget(self._igx_btn)
        row.addWidget(self._igx_label, 1)
        layout.addLayout(row)
        self._igx_btn.clicked.connect(self._select_igx)

        self._out_btn = QPushButton("Output 83P path")
        self._out_label = QLabel("Auto: same name, .83P extension")
        row = QHBoxLayout()
        row.addWidget(self._out_btn)
        row.addWidget(self._out_label, 1)
        layout.addLayout(row)
        self._out_btn.clicked.connect(self._select_output)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        layout.addWidget(self._progress)

        self._status = QLabel("Ready")
        layout.addWidget(self._status)

        self._convert_btn = QPushButton("Convert IGX → 83P")
        self._convert_btn.setEnabled(False)
        layout.addWidget(self._convert_btn)
        self._convert_btn.clicked.connect(self._start_convert)

        layout.addStretch()

    def _select_igx(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select IGX file", "", "IGX Files (*.IGX *.igx)"
        )
        if path:
            self._igx_path = pathlib.Path(path)
            self._igx_label.setText(self._igx_path.name)
            self._out_path = self._igx_path.with_suffix('.83P')
            self._out_label.setText(self._out_path.name)
            self._convert_btn.setEnabled(True)

    def _select_output(self):
        default = str(self._out_path) if self._out_path else ""
        path, _ = QFileDialog.getSaveFileName(
            self, "Save 83P file", default, "83P Files (*.83P)"
        )
        if path:
            self._out_path = pathlib.Path(path)
            self._out_label.setText(self._out_path.name)

    def _start_convert(self):
        if not self._igx_path or not self._igx_path.exists():
            QMessageBox.warning(self, "Error", "Select a valid IGX file first.")
            return

        self._convert_btn.setEnabled(False)
        self._start_time = time.monotonic()
        self._status.setText("Converting...")
        self._progress.setValue(0)

        self._worker = ConvertWorker(self._igx_path, self._out_path)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_progress(self, current, total):
        if total > 0:
            pct = int(100 * current / total)
            self._progress.setValue(pct)
            elapsed = time.monotonic() - self._start_time
            if current > 0:
                rate = current / elapsed
                remaining = (total - current) / rate
                self._status.setText(
                    f"Ping {current}/{total} — {rate:.0f} pings/s — ~{remaining:.0f}s remaining"
                )

    def _on_finished(self, result_path):
        elapsed = time.monotonic() - self._start_time
        self._progress.setValue(100)
        self._status.setText(f"Done in {elapsed:.1f}s — {result_path}")
        self._convert_btn.setEnabled(True)
        QMessageBox.information(
            self, "Conversion Complete",
            f"83P file created:\n{result_path}"
        )

    def _on_error(self, msg):
        self._progress.setValue(0)
        self._status.setText(f"Error: {msg}")
        self._convert_btn.setEnabled(True)
        QMessageBox.critical(self, "Conversion Error", msg)
