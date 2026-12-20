"""Worker threads for long-running post-processing operations."""
import pathlib

from PySide6.QtCore import QThread, Signal


class MergeWorker(QThread):
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, igx_path: pathlib.Path, p83_path: pathlib.Path,
                 output_path: pathlib.Path, parent=None):
        super().__init__(parent)
        self._igx_path = pathlib.Path(igx_path)
        self._p83_path = pathlib.Path(p83_path)
        self._output_path = pathlib.Path(output_path)

    def run(self):
        try:
            from cosma.nav_merge import merge_nav
            result = merge_nav(self._igx_path, self._p83_path, self._output_path)
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class ExportWorker(QThread):
    progress = Signal(int, int)
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, p83_path: pathlib.Path,
                 output_path: pathlib.Path, skip_no_attitude: bool = False,
                 verbose: bool = False, parent=None):
        super().__init__(parent)
        self._p83_path = pathlib.Path(p83_path)
        self._output_path = pathlib.Path(output_path)
        self._skip_no_attitude = skip_no_attitude
        self._verbose = verbose

    def run(self):
        try:
            from cosma.csv_export import export_georeferenced_csv
            stats = export_georeferenced_csv(
                self._p83_path, self._output_path,
                skip_no_attitude=self._skip_no_attitude,
                verbose=self._verbose,
                progress_callback=lambda cur, tot: self.progress.emit(cur, tot),
            )
            self.finished.emit(stats)
        except Exception as e:
            self.error.emit(str(e))


class ConvertWorker(QThread):
    progress = Signal(int, int)
    ping_result = Signal(object, object, float, int)  # ranges, intensities, range_m, ping_num
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, igx_path: pathlib.Path,
                 output_path: pathlib.Path, parent=None):
        super().__init__(parent)
        self._igx_path = pathlib.Path(igx_path)
        self._output_path = pathlib.Path(output_path)

    def run(self):
        try:
            from cosma.igx_to_p83 import convert_igx_to_p83_with_display
            result = convert_igx_to_p83_with_display(
                self._igx_path, self._output_path,
                progress_callback=lambda cur, tot: self.progress.emit(cur, tot),
                ping_callback=self._on_ping,
            )
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))

    def _on_ping(self, ranges, intensities, range_m, ping_num):
        self.ping_result.emit(ranges, intensities, range_m, ping_num)


class CloudWorker(QThread):
    progress = Signal(int, int)
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, p83_path: pathlib.Path,
                 max_points: int = 500_000, parent=None):
        super().__init__(parent)
        self._p83_path = pathlib.Path(p83_path)
        self._max_points = max_points

    def run(self):
        try:
            from cosma.postproc.cloud_builder import build_cloud
            cloud = build_cloud(
                self._p83_path,
                max_points=self._max_points,
                progress_callback=lambda cur, tot: self.progress.emit(cur, tot),
            )
            self.finished.emit(cloud)
        except Exception as e:
            self.error.emit(str(e))
