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
