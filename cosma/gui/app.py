import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from cosma.gui.config_dialog import load_config
from cosma.gui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    config = load_config(Path("DeltaT_Xi_GUI.ini"))
    window = MainWindow(config)
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
