"""3D Point Cloud Viewer tab — displays georeferenced beams from paired IGX + 83P."""
import pathlib

import numpy as np
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QProgressBar, QFileDialog, QComboBox, QMessageBox,
)
from PySide6.QtCore import Qt

try:
    import pyqtgraph.opengl as gl
    import pyqtgraph as pg
    _HAS_GL = True
except ImportError:
    _HAS_GL = False

from cosma.postproc.workers import CloudWorker
from cosma.postproc.despike_mask import DespikeMask


class ViewerTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._igx_path = None
        self._p83_path = None
        self._mask_path = None
        self._mask = None
        self._worker = None
        self._cloud = None
        self._scatter = None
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

        self._mask_btn = QPushButton("Despike mask (optional)")
        self._mask_label = QLabel("No mask")
        row = QHBoxLayout()
        row.addWidget(self._mask_btn)
        row.addWidget(self._mask_label, 1)
        layout.addLayout(row)
        self._mask_btn.clicked.connect(self._select_mask)

        ctrl = QHBoxLayout()
        self._load_btn = QPushButton("Load")
        self._load_btn.setEnabled(False)
        self._load_btn.clicked.connect(self._start_load)
        ctrl.addWidget(self._load_btn)

        ctrl.addWidget(QLabel("Color:"))
        self._color_combo = QComboBox()
        self._color_combo.addItems(["Depth", "Intensity"])
        self._color_combo.currentIndexChanged.connect(self._recolor)
        ctrl.addWidget(self._color_combo)
        ctrl.addStretch()
        layout.addLayout(ctrl)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.hide()
        layout.addWidget(self._progress)

        self._status = QLabel("")
        layout.addWidget(self._status)

        if _HAS_GL:
            self._view = gl.GLViewWidget()
            self._view.setMinimumHeight(400)
            self._view.setCameraPosition(distance=50)
            grid = gl.GLGridItem()
            grid.setSize(100, 100)
            grid.setSpacing(10, 10)
            self._view.addItem(grid)
            layout.addWidget(self._view, 1)
        else:
            self._view = QLabel("PyOpenGL / pyqtgraph.opengl not available")
            self._view.setAlignment(Qt.AlignCenter)
            layout.addWidget(self._view, 1)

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

    def _select_mask(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select despike mask", "", "NPZ Files (*.npz);;All Files (*)")
        if path:
            self._mask_path = pathlib.Path(path)
            self._mask_label.setText(self._mask_path.name)

    def _check_ready(self):
        self._load_btn.setEnabled(
            self._igx_path is not None and self._p83_path is not None)

    def _start_load(self):
        if not _HAS_GL:
            QMessageBox.warning(self, "Missing dependency",
                                "pyqtgraph OpenGL support is not available.")
            return
        self._load_btn.setEnabled(False)
        self._progress.setValue(0)
        self._progress.show()
        self._status.setText("Loading point cloud...")

        self._worker = CloudWorker(self._igx_path, self._p83_path)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_progress(self, current, total):
        if total > 0:
            self._progress.setValue(int(100 * current / total))

    def _on_finished(self, cloud):
        self._progress.hide()
        self._load_btn.setEnabled(True)
        self._cloud = cloud
        self._mask = None
        mask_note = ""
        if self._mask_path is not None and cloud.num_pings > 0:
            try:
                self._mask = DespikeMask.load(
                    self._mask_path,
                    expected_pings=cloud.num_pings,
                    expected_beams=cloud.num_beams)
                mask_note = " (mask applied)"
            except Exception as e:
                mask_note = f" — mask failed: {e}"
                QMessageBox.warning(self, "Mask Warning", str(e))
        n = len(cloud.east)
        self._status.setText(
            f"Loaded {n:,} points from {cloud.num_pings} pings{mask_note}")
        self._display_cloud()

    def _on_error(self, msg):
        self._progress.hide()
        self._load_btn.setEnabled(True)
        self._status.setText(f"Error: {msg}")
        QMessageBox.critical(self, "Load Error", msg)

    def _display_cloud(self):
        if self._cloud is None or not _HAS_GL:
            return
        if self._scatter is not None:
            self._view.removeItem(self._scatter)
            self._scatter = None

        c = self._cloud
        if len(c.east) == 0:
            return

        pos = np.column_stack([c.east, c.north, -c.depth])
        colors = self._compute_colors()
        self._scatter = gl.GLScatterPlotItem(
            pos=pos, color=colors, size=2, pxMode=True)
        self._view.addItem(self._scatter)

        center = pos.mean(axis=0)
        span = max(pos.max(axis=0) - pos.min(axis=0))
        self._view.setCameraPosition(
            distance=span * 1.5,
            pos=pg.Vector(center[0], center[1], center[2]))

    def _compute_colors(self):
        c = self._cloud
        mode = self._color_combo.currentText()
        if mode == "Intensity" and len(c.intensity) > 0:
            vals = c.intensity
        else:
            vals = c.depth

        if len(vals) == 0:
            return np.zeros((0, 4), dtype=np.float32)

        vmin, vmax = np.nanmin(vals), np.nanmax(vals)
        if vmax == vmin:
            norm = np.zeros_like(vals)
        else:
            norm = (vals - vmin) / (vmax - vmin)

        colors = np.zeros((len(vals), 4), dtype=np.float32)
        colors[:, 0] = norm
        colors[:, 2] = 1.0 - norm
        colors[:, 3] = 1.0

        if self._mask is not None:
            rejected = self._mask.mask[c.ping_indices, c.beam_indices]
            colors[rejected] = [1.0, 0.2, 0.2, 0.3]

        return colors

    def _recolor(self):
        if self._scatter is not None and self._cloud is not None:
            colors = self._compute_colors()
            self._scatter.setData(color=colors)
