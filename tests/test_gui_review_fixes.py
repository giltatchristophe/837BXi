"""Tests for review fix pass: C1, C2, C3, I1, I2, I3, I4, I5, I7."""
import time
import pytest
from pathlib import Path
from collections import deque


def test_c1_coverage_draws_polygons():
    """C1: Coverage ribbons must draw filled polygons, not invisible lines."""
    import inspect
    from cosma.gui.track_plotter import TrackPlotterWidget
    source = inspect.getsource(TrackPlotterWidget._draw_coverage)
    assert 'NoPen' not in source, "Coverage must not use NoPen"
    assert 'drawPolygon' in source, "Coverage must draw filled polygons between consecutive points"
    assert 'QPen' in source or 'setPen' in source, "Coverage must set a visible pen"


def test_c2_timestamp_uses_wall_clock():
    """C2: _poll_nav must use time.time(), not time.monotonic(), for age."""
    import inspect
    from cosma.gui.survey_dashboard import SurveyDashboard
    source = inspect.getsource(SurveyDashboard._poll_nav)
    assert 'time.time()' in source, "_poll_nav should use time.time() for timestamp comparison"
    assert 'time.monotonic()' not in source, "_poll_nav should NOT use time.monotonic()"


def test_c3_slot_decorator():
    """C3: _on_acquisition_stopped must be a Qt Slot."""
    from cosma.gui.main_window import MainWindow
    import inspect
    source = inspect.getsource(MainWindow._on_acquisition_stopped)
    cls_source = inspect.getsource(MainWindow)
    idx = cls_source.find('def _on_acquisition_stopped')
    preceding = cls_source[max(0, idx - 100):idx]
    assert '@Slot' in preceding or 'Slot()' in preceding, \
        "_on_acquisition_stopped must have @Slot() decorator"


def test_i1_daemon_false():
    """I1: Acquisition thread must NOT be daemon."""
    import inspect
    from cosma.gui.main_window import MainWindow
    source = inspect.getsource(MainWindow._start_acquisition)
    assert 'daemon=False' in source or 'daemon' not in source, \
        "Acquisition thread must not be daemon=True"


def test_i2_stop_continuous_collection():
    """I2: closeEvent must call stop_continuous_collection(), not stop()."""
    import inspect
    from cosma.gui.main_window import MainWindow
    source = inspect.getsource(MainWindow.closeEvent)
    assert 'stop_continuous_collection' in source, \
        "closeEvent should call stop_continuous_collection()"


def test_i3_ini_uses_settings_section(tmp_path):
    """I3: INI must use [Settings] section with old key names."""
    from cosma.gui.config_dialog import save_config, load_config
    config = {
        'ip_addr': '10.0.0.1', 'port': 5050,
        'range_m': 75, 'gain_db': 20,
        'mavlink_connection': 'udpin:0.0.0.0:9002',
        'enable_mavlink': True,
        'export_path': '/tmp/test',
        'depth_estimate': 60.0,
    }
    ini = tmp_path / 'test.ini'
    save_config(ini, config)
    raw = ini.read_text()
    assert '[Settings]' in raw, "INI must use [Settings] section"
    assert 'IPAddress' in raw, "INI must use IPAddress key"
    assert 'ExportPath' in raw, "INI must use ExportPath key"
    loaded = load_config(ini)
    assert loaded['ip_addr'] == '10.0.0.1'
    assert loaded['port'] == 5050
    assert loaded['depth_estimate'] == 60.0


def test_i4_depth_estimate_applied_at_startup(qtbot):
    """I4: depth_estimate from config must be applied to plotter at startup."""
    from cosma.gui.main_window import MainWindow
    config = {
        'ip_addr': '192.168.0.2', 'port': 4040,
        'range_m': 100, 'gain_db': 10,
        'mavlink_connection': 'udpin:0.0.0.0:9002',
        'enable_mavlink': False,
        'export_path': '',
        'depth_estimate': 75.0,
    }
    window = MainWindow(config)
    qtbot.addWidget(window)
    assert window.dashboard.track_plotter._depth_estimate == 75.0, \
        "depth_estimate from config must be applied to plotter at startup"


def test_i5_track_points_capped(qtbot):
    """I5: Track plotter must cap points to prevent unbounded growth."""
    from cosma.gui.track_plotter import TrackPlotterWidget
    widget = TrackPlotterWidget()
    qtbot.addWidget(widget)
    for i in range(60000):
        widget.add_point(48.0 + i * 0.000001, -3.0, 90.0)
    assert len(widget._points) <= 50000, \
        f"Points must be capped, got {len(widget._points)}"


def test_i7_ping_rate_decays(qtbot):
    """I7: Ping rate must decay to zero when no new pings arrive."""
    from cosma.gui.survey_dashboard import SurveyDashboard
    dashboard = SurveyDashboard()
    qtbot.addWidget(dashboard)
    now = time.monotonic()
    dashboard._ping_times = [now - 10.0, now - 9.5, now - 9.0, now - 8.5]
    rate = dashboard.get_ping_rate()
    assert rate == 0.0, f"Old pings (>5s) should give rate 0.0, got {rate}"
