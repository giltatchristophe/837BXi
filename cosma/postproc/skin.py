"""Stylesheet skins for the post-processing GUI."""

_PROFESSIONAL = """
QMainWindow, QDialog {
    background-color: #1a1a2e;
    color: #e0e0e0;
    font-family: "Segoe UI", Arial, sans-serif;
}
QTabWidget::pane {
    background-color: #22223a;
    border: 1px solid #333355;
}
QTabBar::tab {
    background-color: #22223a;
    color: #b0b0c0;
    padding: 8px 16px;
    border: 1px solid #333355;
    border-bottom: none;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: #2a2a4a;
    color: #00bcd4;
    border-bottom: 2px solid #00bcd4;
}
QTabBar::tab:hover {
    background-color: #2a2a4a;
}
QPushButton {
    background-color: #22223a;
    color: #e0e0e0;
    border: 1px solid #00bcd4;
    border-radius: 4px;
    padding: 6px 16px;
    min-height: 24px;
}
QPushButton:hover {
    background-color: #2a2a4a;
    border-color: #26c6da;
}
QPushButton:pressed {
    background-color: #00bcd4;
    color: #1a1a2e;
}
QLabel {
    color: #e0e0e0;
}
QProgressBar {
    background-color: #22223a;
    border: 1px solid #333355;
    border-radius: 3px;
    text-align: center;
    color: #e0e0e0;
}
QProgressBar::chunk {
    background-color: #00bcd4;
    border-radius: 2px;
}
QCheckBox {
    color: #e0e0e0;
    spacing: 6px;
}
QGroupBox {
    color: #00bcd4;
    border: 1px solid #333355;
    border-radius: 4px;
    margin-top: 8px;
    padding-top: 16px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}
QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit {
    background-color: #22223a;
    color: #e0e0e0;
    border: 1px solid #333355;
    border-radius: 3px;
    padding: 4px;
}
QSlider::groove:horizontal {
    background-color: #333355;
    height: 6px;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background-color: #00bcd4;
    width: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
"""

_WC3 = """
QMainWindow, QDialog {
    background-color: #000000;
    color: #00ff41;
    font-family: "Courier New", "Consolas", monospace;
}
QTabWidget::pane {
    background-color: #0a0a0a;
    border: 1px solid #00ff41;
}
QTabBar::tab {
    background-color: #0a0a0a;
    color: #00ff41;
    padding: 8px 16px;
    border: 1px solid #00ff41;
    border-bottom: none;
    margin-right: 2px;
    font-family: "Courier New", "Consolas", monospace;
}
QTabBar::tab:selected {
    background-color: #001a00;
    color: #00ff41;
    border-bottom: 2px solid #00ff41;
}
QTabBar::tab:hover {
    background-color: #001a00;
}
QPushButton {
    background-color: #0a0a0a;
    color: #00ff41;
    border: 1px solid #00ff41;
    border-radius: 2px;
    padding: 6px 16px;
    min-height: 24px;
    font-family: "Courier New", "Consolas", monospace;
}
QPushButton:hover {
    background-color: #001a00;
    color: #ffb000;
    border-color: #ffb000;
}
QPushButton:pressed {
    background-color: #00ff41;
    color: #000000;
}
QLabel {
    color: #00ff41;
    font-family: "Courier New", "Consolas", monospace;
}
QProgressBar {
    background-color: #0a0a0a;
    border: 1px solid #00ff41;
    border-radius: 2px;
    text-align: center;
    color: #00ff41;
    font-family: "Courier New", "Consolas", monospace;
}
QProgressBar::chunk {
    background-color: #00ff41;
}
QCheckBox {
    color: #00ff41;
    spacing: 6px;
    font-family: "Courier New", "Consolas", monospace;
}
QGroupBox {
    color: #ffb000;
    border: 1px solid #00ff41;
    border-radius: 2px;
    margin-top: 8px;
    padding-top: 16px;
    font-family: "Courier New", "Consolas", monospace;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: #ffb000;
}
QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit {
    background-color: #0a0a0a;
    color: #00ff41;
    border: 1px solid #00ff41;
    border-radius: 2px;
    padding: 4px;
    font-family: "Courier New", "Consolas", monospace;
}
QSlider::groove:horizontal {
    background-color: #001a00;
    height: 6px;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background-color: #00ff41;
    width: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
"""

_SKINS = {
    "professional": _PROFESSIONAL,
    "wc3": _WC3,
}


def get_skin(name: str) -> str:
    if name not in _SKINS:
        raise ValueError(f"Unknown skin: {name!r}. Available: {list(_SKINS)}")
    return _SKINS[name]
