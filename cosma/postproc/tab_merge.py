"""Nav Merge tab — injects IGX navigation into 83P ping headers."""
import pathlib

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QProgressBar, QFileDialog, QMessageBox,
)

from cosma.postproc.workers import MergeWorker


class MergeTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._igx_path = None
        self._p83_path = None
        self._out_path = None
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

        self._out_btn = QPushButton("Output 83P path")
        self._out_label = QLabel("No output selected")
        row = QHBoxLayout()
        row.addWidget(self._out_btn)
        row.addWidget(self._out_label, 1)
        layout.addLayout(row)
        self._out_btn.clicked.connect(self._select_output)

        self._merge_btn = QPushButton("Merge")
        self._merge_btn.setEnabled(False)
        self._merge_btn.clicked.connect(self._start_merge)
        layout.addWidget(self._merge_btn)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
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
            self, "Output 83P path", "", "83P Files (*.83P);;All Files (*)")
        if path:
            self._out_path = pathlib.Path(path)
            self._out_label.setText(self._out_path.name)
            self._check_ready()

    def _check_ready(self):
        self._merge_btn.setEnabled(
            self._igx_path is not None
            and self._p83_path is not None
            and self._out_path is not None
        )

    def _start_merge(self):
        self._merge_btn.setEnabled(False)
        self._progress.show()
        self._result_label.setText("Merging...")

        self._worker = MergeWorker(self._igx_path, self._p83_path, self._out_path)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_finished(self, result):
        self._progress.hide()
        self._merge_btn.setEnabled(True)
        self._result_label.setText(
            f"Done — {result.total_pings} pings, "
            f"{result.nav_injected_count} nav injected, "
            f"{result.no_nav_count} without nav"
        )

    def _on_error(self, msg):
        self._progress.hide()
        self._merge_btn.setEnabled(True)
        self._result_label.setText(f"Error: {msg}")
        QMessageBox.critical(self, "Merge Error", msg)
