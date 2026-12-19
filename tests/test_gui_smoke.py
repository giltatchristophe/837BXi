import pytest


def test_main_window_creates(qtbot):
    """MainWindow can be instantiated with default config."""
    from cosma.gui.main_window import MainWindow
    from cosma.gui.config_dialog import load_config
    from pathlib import Path
    config = load_config(Path("nonexistent.ini"))
    config['enable_mavlink'] = False
    window = MainWindow(config)
    qtbot.addWidget(window)
    window.show()
    assert window.isVisible()


def test_track_plotter_add_points(qtbot):
    """TrackPlotterWidget handles multiple points without crash."""
    from cosma.gui.track_plotter import TrackPlotterWidget
    widget = TrackPlotterWidget()
    qtbot.addWidget(widget)
    widget.show()
    for i in range(100):
        widget.add_point(48.0 + i * 0.0001, -3.0 + i * 0.00005, float(i), 50.0)
    widget.repaint()


def test_nav_panel_update(qtbot):
    """NavPanelWidget handles update_nav without crash."""
    from cosma.gui.nav_panel import NavPanelWidget
    widget = NavPanelWidget()
    qtbot.addWidget(widget)
    widget.show()
    widget.update_nav(142.0, 2.5, -1.3, 48.858, -3.012, 2.5, 0.5, 0.3)
    widget.repaint()
