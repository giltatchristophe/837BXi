"""Entry point for the post-processing GUI."""
import sys

from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel, QPushButton, QHBoxLayout

from cosma.postproc.main_window import MainWindow


class SkinChooserDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Choose Interface Style")
        self.setFixedSize(400, 180)
        self.chosen_skin = None

        layout = QVBoxLayout(self)
        label = QLabel("Select your interface style:")
        label.setStyleSheet("font-size: 14px; margin-bottom: 10px;")
        layout.addWidget(label)

        btn_layout = QHBoxLayout()

        btn_pro = QPushButton("Professional")
        btn_pro.setMinimumHeight(60)
        btn_pro.setStyleSheet("font-size: 13px;")
        btn_pro.clicked.connect(lambda: self._choose("professional"))
        btn_layout.addWidget(btn_pro)

        btn_wc3 = QPushButton("Wing Commander 3")
        btn_wc3.setMinimumHeight(60)
        btn_wc3.setStyleSheet("font-size: 13px; color: #00ff41; background-color: #0a0a0a;")
        btn_wc3.clicked.connect(lambda: self._choose("wc3"))
        btn_layout.addWidget(btn_wc3)

        layout.addLayout(btn_layout)

    def _choose(self, skin: str):
        self.chosen_skin = skin
        self.accept()


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")

    chooser = SkinChooserDialog()
    if chooser.exec() != QDialog.DialogCode.Accepted or chooser.chosen_skin is None:
        sys.exit(0)

    win = MainWindow(skin_name=chooser.chosen_skin)
    win.show()
    sys.exit(app.exec())
