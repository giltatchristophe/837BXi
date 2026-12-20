"""CSV Export tab — georeferenced CSV from paired IGX + 83P files."""
import pathlib

import numpy as np
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QProgressBar, QFileDialog, QMessageBox, QCheckBox,
)

from cosma.postproc.workers import ExportWorker
from cosma.postproc.despike_mask import DespikeMask


class ExportTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._igx_path = None
        self._p83_path = None
        self._out_path = None
        self._mask_path = None
        self._worker = None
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

        self._p83_btn = QPushButton("Select 83P file")
        self._p83_label = QLabel("No file selected")
        row = QHBoxLayout()
        row.addWidget(self._p83_btn)
        row.addWidget(self._p83_label, 1)
        layout.addLayout(row)
        self._p83_btn.clicked.connect(self._select_p83)

        self._out_btn = QPushButton("Output CSV path")
        self._out_label = QLabel("No output selected")
        row = QHBoxLayout()
        row.addWidget(self._out_btn)
        row.addWidget(self._out_label, 1)
        layout.addLayout(row)
        self._out_btn.clicked.connect(self._select_output)

        self._mask_btn = QPushButton("Despike mask (optional)")
        self._mask_label = QLabel("No mask")
        row = QHBoxLayout()
        row.addWidget(self._mask_btn)
        row.addWidget(self._mask_label, 1)
        layout.addLayout(row)
        self._mask_btn.clicked.connect(self._select_mask)

        opts = QHBoxLayout()
        self._skip_att_cb = QCheckBox("Skip pings without attitude")
        opts.addWidget(self._skip_att_cb)
        self._verbose_cb = QCheckBox("Verbose logging")
        opts.addWidget(self._verbose_cb)
        opts.addStretch()
        layout.addLayout(opts)

        self._export_btn = QPushButton("Export")
        self._export_btn.setEnabled(False)
        self._export_btn.clicked.connect(self._start_export)
        layout.addWidget(self._export_btn)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.hide()
        layout.addWidget(self._progress)

        self._result_label = QLabel("")
        layout.addWidget(self._result_label)

        layout.addStretch()

    def _select_igx(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select IGX file", "", "IGX Files (*.IGX *.igx);;All Files (*)")
        if path:
            self._igx_path = pathlib.Path(path)
            self._igx_label.setText(self._igx_path.name)
            self._check_ready()

    def _select_p83(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select 83P file", "", "83P Files (*.83P *.83p);;All Files (*)")
        if path:
            self._p83_path = pathlib.Path(path)
            self._p83_label.setText(self._p83_path.name)
            self._check_ready()

    def _select_output(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Output CSV path", "", "CSV Files (*.csv);;All Files (*)")
        if path:
            self._out_path = pathlib.Path(path)
            self._out_label.setText(self._out_path.name)
            self._check_ready()

    def _select_mask(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select despike mask", "", "NPZ Files (*.npz);;All Files (*)")
        if path:
            self._mask_path = pathlib.Path(path)
            self._mask_label.setText(self._mask_path.name)

    def _check_ready(self):
        self._export_btn.setEnabled(
            self._igx_path is not None
            and self._p83_path is not None
            and self._out_path is not None
        )

    def _start_export(self):
        self._export_btn.setEnabled(False)
        self._progress.setValue(0)
        self._progress.show()
        self._result_label.setText("Exporting...")

        self._worker = ExportWorker(
            self._igx_path, self._p83_path, self._out_path,
            skip_no_attitude=self._skip_att_cb.isChecked(),
            verbose=self._verbose_cb.isChecked(),
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_progress(self, current, total):
        if total > 0:
            self._progress.setValue(int(100 * current / total))

    def _on_finished(self, stats):
        self._progress.hide()
        self._export_btn.setEnabled(True)
        self._result_label.setText(
            f"Done — {stats.processed_pings}/{stats.total_pings} pings, "
            f"{stats.total_beams} beams, "
            f"{stats.skipped_no_gps} no GPS, "
            f"{stats.skipped_no_heading} no heading"
        )

    def _on_error(self, msg):
        self._progress.hide()
        self._export_btn.setEnabled(True)
        self._result_label.setText(f"Error: {msg}")
        QMessageBox.critical(self, "Export Error", msg)
