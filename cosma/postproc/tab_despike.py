"""Despiking tab — 2D cross-section view with filter controls and manual ROI."""
import pathlib

import numpy as np
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QProgressBar, QFileDialog, QDoubleSpinBox,
    QGroupBox, QFormLayout, QMessageBox, QSlider,
)
from PySide6.QtCore import Qt

import pyqtgraph as pg

from cosma.postproc.workers import CloudWorker
from cosma.postproc.despike_mask import DespikeMask
from cosma.postproc.despike_filters import range_gate, angle_gate, median_filter


class DespikeTab(QWidget):
    def __init__(self, skin_name: str = "professional", parent=None):
        super().__init__(parent)
        self._igx_path = None
        self._p83_path = None
        self._worker = None
        self._cloud = None
        self._mask = None
        self._depth_array = None
        self._skin_name = skin_name
        self._setup_ui()

    def _setup_ui(self):
        outer = QHBoxLayout(self)

        left = QVBoxLayout()

        # File selectors
        file_grp = QGroupBox("Files")
        file_lay = QVBoxLayout(file_grp)
        self._igx_btn = QPushButton("Select IGX")
        self._igx_label = QLabel("—")
        file_lay.addWidget(self._igx_btn)
        file_lay.addWidget(self._igx_label)
        self._igx_btn.clicked.connect(self._select_igx)

        self._p83_btn = QPushButton("Select 83P")
        self._p83_label = QLabel("—")
        file_lay.addWidget(self._p83_btn)
        file_lay.addWidget(self._p83_label)
        self._p83_btn.clicked.connect(self._select_p83)

        self._load_btn = QPushButton("Load")
        self._load_btn.setEnabled(False)
        self._load_btn.clicked.connect(self._start_load)
        file_lay.addWidget(self._load_btn)

        mask_row = QHBoxLayout()
        self._load_mask_btn = QPushButton("Load Mask")
        self._save_mask_btn = QPushButton("Save Mask")
        self._load_mask_btn.clicked.connect(self._load_mask)
        self._save_mask_btn.clicked.connect(self._save_mask)
        mask_row.addWidget(self._load_mask_btn)
        mask_row.addWidget(self._save_mask_btn)
        file_lay.addLayout(mask_row)

        left.addWidget(file_grp)

        # Filter controls
        filt_grp = QGroupBox("Filters")
        filt_lay = QFormLayout(filt_grp)

        self._range_min = QDoubleSpinBox()
        self._range_min.setRange(0, 10000)
        self._range_min.setValue(0.5)
        self._range_min.setSuffix(" m")
        filt_lay.addRow("Depth min:", self._range_min)

        self._range_max = QDoubleSpinBox()
        self._range_max.setRange(0, 10000)
        self._range_max.setValue(200.0)
        self._range_max.setSuffix(" m")
        filt_lay.addRow("Depth max:", self._range_max)

        self._angle_min = QDoubleSpinBox()
        self._angle_min.setRange(-90, 90)
        self._angle_min.setValue(-60.0)
        self._angle_min.setSuffix("°")
        filt_lay.addRow("Angle min:", self._angle_min)

        self._angle_max = QDoubleSpinBox()
        self._angle_max.setRange(-90, 90)
        self._angle_max.setValue(60.0)
        self._angle_max.setSuffix("°")
        filt_lay.addRow("Angle max:", self._angle_max)

        self._median_thresh = QDoubleSpinBox()
        self._median_thresh.setRange(0.1, 50.0)
        self._median_thresh.setValue(3.0)
        self._median_thresh.setDecimals(1)
        filt_lay.addRow("Median threshold:", self._median_thresh)

        left.addWidget(filt_grp)

        btn_row = QHBoxLayout()
        self._apply_range_btn = QPushButton("Range Gate")
        self._apply_range_btn.clicked.connect(self._apply_range_gate)
        btn_row.addWidget(self._apply_range_btn)
        self._apply_angle_btn = QPushButton("Angle Gate")
        self._apply_angle_btn.clicked.connect(self._apply_angle_gate)
        btn_row.addWidget(self._apply_angle_btn)
        self._apply_median_btn = QPushButton("Median Filter")
        self._apply_median_btn.clicked.connect(self._apply_median)
        btn_row.addWidget(self._apply_median_btn)
        left.addLayout(btn_row)

        undo_row = QHBoxLayout()
        self._undo_btn = QPushButton("Undo")
        self._undo_btn.clicked.connect(self._undo)
        undo_row.addWidget(self._undo_btn)
        self._redo_btn = QPushButton("Redo")
        self._redo_btn.clicked.connect(self._redo)
        undo_row.addWidget(self._redo_btn)
        left.addLayout(undo_row)

        self._reject_sel_btn = QPushButton("Reject Selection")
        self._reject_sel_btn.clicked.connect(self._reject_selection)
        left.addWidget(self._reject_sel_btn)

        left.addStretch()
        outer.addLayout(left)

        # Center: 2D plot
        right = QVBoxLayout()

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.hide()
        right.addWidget(self._progress)

        self._status = QLabel("")
        right.addWidget(self._status)

        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setLabel("bottom", "Across-track", units="m")
        self.plot_widget.setLabel("left", "Depth", units="m")
        self.plot_widget.invertY(True)
        right.addWidget(self.plot_widget, 1)

        self._ping_slider = QSlider(Qt.Horizontal)
        self._ping_slider.setRange(0, 0)
        self._ping_slider.valueChanged.connect(self._update_plot)
        right.addWidget(self._ping_slider)
        self._ping_label = QLabel("Ping: 0")
        right.addWidget(self._ping_label)

        self._roi = pg.RectROI([0, 0], [10, 10], pen="y")
        self._roi.hide()
        self.plot_widget.addItem(self._roi)

        outer.addLayout(right, 1)

    def _select_igx(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select IGX", "", "IGX Files (*.IGX *.igx);;All (*)")
        if path:
            self._igx_path = pathlib.Path(path)
            self._igx_label.setText(self._igx_path.name)
            self._check_ready()

    def _select_p83(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select 83P", "", "83P Files (*.83P *.83p);;All (*)")
        if path:
            self._p83_path = pathlib.Path(path)
            self._p83_label.setText(self._p83_path.name)
            self._check_ready()

    def _check_ready(self):
        self._load_btn.setEnabled(
            self._igx_path is not None and self._p83_path is not None)

    def _start_load(self):
        self._load_btn.setEnabled(False)
        self._progress.setValue(0)
        self._progress.show()
        self._status.setText("Loading...")
        self._worker = CloudWorker(self._igx_path, self._p83_path, max_points=None)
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
        if cloud.num_pings > 0 and cloud.num_beams > 0:
            self._depth_array = np.full(
                (cloud.num_pings, cloud.num_beams), np.nan, dtype=np.float32)
            self._depth_array[cloud.ping_indices, cloud.beam_indices] = cloud.depth
            self._mask = DespikeMask(cloud.num_pings, cloud.num_beams)
        else:
            self._depth_array = np.empty((0, 0), dtype=np.float32)
            self._mask = DespikeMask(0, 0)

        self._ping_slider.setRange(0, max(0, cloud.num_pings - 1))
        self._status.setText(
            f"Loaded {cloud.num_pings} pings, {cloud.num_beams} beams")
        self._roi.show()
        self._update_plot()

    def _on_error(self, msg):
        self._progress.hide()
        self._load_btn.setEnabled(True)
        self._status.setText(f"Error: {msg}")
        QMessageBox.critical(self, "Load Error", msg)

    def _update_plot(self):
        if self._cloud is None or self._cloud.num_pings == 0:
            return
        ping = self._ping_slider.value()
        self._ping_label.setText(f"Ping: {ping}")
        self.plot_widget.clear()
        self.plot_widget.addItem(self._roi)

        c = self._cloud
        idx = c.ping_indices == ping
        if not np.any(idx):
            return

        east = c.east[idx]
        depth = c.depth[idx]
        beams = c.beam_indices[idx]

        accepted = ~self._mask.mask[ping, beams] if self._mask is not None else np.ones(len(east), dtype=bool)
        rejected = ~accepted

        if np.any(accepted):
            self.plot_widget.plot(
                east[accepted], depth[accepted],
                pen=None, symbol="o", symbolSize=4,
                symbolBrush=(80, 150, 255))
        if np.any(rejected):
            self.plot_widget.plot(
                east[rejected], depth[rejected],
                pen=None, symbol="o", symbolSize=4,
                symbolBrush=(255, 80, 80))

    def _apply_range_gate(self):
        if self._depth_array is None or self._mask is None:
            return
        reject = range_gate(
            self._depth_array,
            self._range_min.value(), self._range_max.value())
        pings, beams = np.where(reject)
        if len(pings) > 0:
            self._mask.reject(pings, beams)
        self._status.setText(f"Range gate: {len(pings)} beams rejected")
        self._update_plot()

    def _apply_angle_gate(self):
        if self._cloud is None or self._mask is None:
            return
        angles = np.full(
            (self._cloud.num_pings, self._cloud.num_beams), np.nan, dtype=np.float32)
        for i in range(len(self._cloud.east)):
            pi = self._cloud.ping_indices[i]
            bi = self._cloud.beam_indices[i]
            if self._cloud.depth[i] != 0:
                angles[pi, bi] = np.degrees(
                    np.arctan2(self._cloud.east[i], self._cloud.depth[i]))
        reject = angle_gate(angles, self._angle_min.value(), self._angle_max.value())
        reject[np.isnan(angles)] = False
        pings, beams = np.where(reject)
        if len(pings) > 0:
            self._mask.reject(pings, beams)
        self._status.setText(f"Angle gate: {len(pings)} beams rejected")
        self._update_plot()

    def _apply_median(self):
        if self._depth_array is None or self._mask is None:
            return
        reject = median_filter(
            self._depth_array, threshold=self._median_thresh.value())
        pings, beams = np.where(reject)
        if len(pings) > 0:
            self._mask.reject(pings, beams)
        self._status.setText(f"Median filter: {len(pings)} beams rejected")
        self._update_plot()

    def _undo(self):
        if self._mask is not None:
            self._mask.undo()
            self._update_plot()

    def _redo(self):
        if self._mask is not None:
            self._mask.redo()
            self._update_plot()

    def _reject_selection(self):
        if self._cloud is None or self._mask is None:
            return
        ping = self._ping_slider.value()
        roi_bounds = self._roi.parentBounds()
        x0 = roi_bounds.left()
        x1 = roi_bounds.right()
        y0 = roi_bounds.top()
        y1 = roi_bounds.bottom()

        c = self._cloud
        idx = c.ping_indices == ping
        if not np.any(idx):
            return
        east = c.east[idx]
        depth = c.depth[idx]
        beams = c.beam_indices[idx]

        in_roi = (east >= x0) & (east <= x1) & (depth >= y0) & (depth <= y1)
        if np.any(in_roi):
            p_arr = np.full(int(in_roi.sum()), ping, dtype=np.int32)
            b_arr = beams[in_roi]
            self._mask.reject(p_arr, b_arr)
            self._status.setText(f"Rejected {in_roi.sum()} beams in ROI")
            self._update_plot()

    def _load_mask(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Mask", "", "NPZ Files (*.npz);;All (*)")
        if path and self._cloud is not None:
            try:
                self._mask = DespikeMask.load(
                    pathlib.Path(path),
                    expected_pings=self._cloud.num_pings,
                    expected_beams=self._cloud.num_beams)
                self._status.setText(f"Mask loaded from {pathlib.Path(path).name}")
                self._update_plot()
            except Exception as e:
                QMessageBox.critical(self, "Mask Load Error", str(e))

    def _save_mask(self):
        if self._mask is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Mask", "", "NPZ Files (*.npz);;All (*)")
        if path:
            self._mask.save(pathlib.Path(path))
            self._status.setText(f"Mask saved to {pathlib.Path(path).name}")
