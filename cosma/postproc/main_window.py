"""Main window for the post-processing GUI."""
from PySide6.QtWidgets import QMainWindow, QTabWidget, QWidget, QVBoxLayout

from cosma.postproc.skin import get_skin
from cosma.postproc.tab_igx_reader import IGXReaderTab
from cosma.postproc.tab_convert import ConvertTab
from cosma.postproc.tab_merge import MergeTab
from cosma.postproc.tab_export import ExportTab
from cosma.postproc.tab_viewer import ViewerTab
from cosma.postproc.tab_despike import DespikeTab


class MainWindow(QMainWindow):
    def __init__(self, skin_name: str = "professional"):
        super().__init__()
        self.setWindowTitle("COSMA DeltaT-Xi Post-Processing")
        self.setMinimumSize(1024, 700)
        self.setStyleSheet(get_skin(skin_name))

        self.tab_widget = QTabWidget()
        self.setCentralWidget(self.tab_widget)

        self.tab_widget.addTab(IGXReaderTab(), "Lecture IGX")
        self.tab_widget.addTab(ConvertTab(), "IGX → 83P")
        self.tab_widget.addTab(MergeTab(), "Nav Merge")
        self.tab_widget.addTab(ExportTab(), "CSV Export")
        self.tab_widget.addTab(ViewerTab(), "3D Viewer")
        self.tab_widget.addTab(DespikeTab(skin_name=skin_name), "Despiking")
