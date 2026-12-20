# PySide6 Survey GUI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the tkinter GUI with a PySide6 survey dashboard showing real-time track plotter with coverage ribbons and navigation indicators.

**Architecture:** PySide6 `QMainWindow` with custom QPainter widgets for the track plotter and nav gauges. A shared `PymavlinkDataCollector` created at startup provides nav data before and during acquisition. A `GUIAdapter` bridges the acquisition engine's callback interface to Qt signals.

**Tech Stack:** Python ≥ 3.9, PySide6 ≥ 6.5, pymavlink (existing)

**Spec:** `docs/superpowers/specs/2026-12-20-pyside6-survey-gui-design.md`

## Global Constraints

- Python ≥ 3.9; PySide6 ≥ 6.5
- No new binary dependencies beyond PySide6 and pymavlink
- Cross-platform: Raspberry Pi OS (ARM64) and Windows 11 (x86_64)
- All custom rendering via QPainter — no OpenGL, no map tile libraries
- Acquisition engine (`DeltaT_Xi_StoreData_pymavlink.py`) modified only to accept optional `pymavlink_collector` parameter
- No `os.chdir()` — absolute paths only
- Dark background, bright foreground — daylight-readable

## Review Focus

1. **MAVLink port conflict**: if the GUI creates a `PymavlinkDataCollector` and then `DeltaTXiStoreData` creates a second one (because the constructor change wasn't applied correctly), `bind()` fails and nav stops. Test: Task 0 test verifies a pre-supplied collector is used, not replaced.
2. **Stale nav data with no GPS fix**: at startup with no Pixhawk connected, every nav field is 0.0 and timestamp is 0.0, so "age" computes as hours. The nav panel must show "No Fix" rather than stale-red values. Test: Task 3 test for `format_coordinate(0.0, 0.0)` returning a no-fix indicator.
3. **Track plotter with zero or one point**: add_point called once gives a bounding box of zero area; the equirectangular projection divides by zero. Test: Task 2 test for `compute_view_transform` with a single point.
4. **Acquisition stop during socket connect**: if the operator clicks Stop while `sock.connect()` blocks (10s timeout), the UI freezes until timeout expires. The GUIAdapter's `is_running` flag must be checked, but `connect()` is not interruptible. Test: not unit-testable (network), noted for review.
5. **Config dialog with invalid values**: a non-numeric port or negative range should not crash the app. Test: Task 4 test for config validation.

---

### Task 0: Engine Constructor Change + GUIAdapter

**Files:**
- Modify: `DeltaT_Xi_StoreData_pymavlink.py` (constructor only)
- Create: `cosma/gui/__init__.py`
- Create: `cosma/gui/adapter.py`
- Test: `tests/test_gui_adapter.py`

**Interfaces:**
- Consumes: `DeltaTXiStoreData.__init__()` (existing), `PymavlinkDataCollector` (existing)
- Produces: `DeltaTXiStoreData(pymavlink_collector=collector)` accepts optional collector; `GUIAdapter` class with `log_message(str)`, `is_running: bool`, `log_signal: Signal(str)`, `ping_signal: Signal(int)`

- [ ] **Step 1: Write failing test for constructor accepting external collector**

```python
# tests/test_gui_adapter.py
import pytest
from unittest.mock import MagicMock

def test_engine_uses_supplied_collector():
    """When pymavlink_collector is passed, the engine uses it instead of creating one."""
    mock_collector = MagicMock()
    mock_collector.is_connected.return_value = True
    from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData
    engine = DeltaTXiStoreData(
        enable_mavlink=True,
        pymavlink_collector=mock_collector,
    )
    assert engine.pymavlink_collector is mock_collector
    assert engine.enable_mavlink is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_gui_adapter.py::test_engine_uses_supplied_collector -v`
Expected: FAIL — `TypeError: __init__() got an unexpected keyword argument 'pymavlink_collector'`

- [ ] **Step 3: Modify `DeltaTXiStoreData.__init__()` to accept `pymavlink_collector=None`**

Add the parameter. When it is not None, assign `self.pymavlink_collector = pymavlink_collector` and skip the creation block (lines 66-82). When it is None, existing behavior unchanged.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_gui_adapter.py::test_engine_uses_supplied_collector -v`
Expected: PASS

- [ ] **Step 5: Write failing test for GUIAdapter signal emission**

```python
def test_gui_adapter_log_signal(qtbot):
    """GUIAdapter.log_message() emits log_signal with the message text."""
    from cosma.gui.adapter import GUIAdapter
    adapter = GUIAdapter()
    received = []
    adapter.log_signal.connect(received.append)
    adapter.log_message("test message")
    assert received == ["test message"]

def test_gui_adapter_is_running():
    """GUIAdapter.is_running starts True and can be set to False."""
    from cosma.gui.adapter import GUIAdapter
    adapter = GUIAdapter()
    assert adapter.is_running is True
    adapter.is_running = False
    assert adapter.is_running is False
```

- [ ] **Step 6: Run tests to verify they fail**

Run: `pytest tests/test_gui_adapter.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'cosma.gui'`

- [ ] **Step 7: Create `cosma/gui/__init__.py` (empty) and `cosma/gui/adapter.py`**

`GUIAdapter(QObject)` with:
- `log_signal = Signal(str)`
- `ping_signal = Signal(int)` — emitted when a ping line is detected in the log
- `is_running: bool` property (default True)
- `log_message(self, message: str)` — emits `log_signal`, detects ping log pattern and emits `ping_signal`

- [ ] **Step 8: Run tests to verify they pass**

Run: `pytest tests/test_gui_adapter.py -v`
Expected: PASS

- [ ] **Step 9: Run full test suite**

Run: `pytest`
Expected: all tests PASS (existing 55 + new tests)

- [ ] **Step 10: Commit**

```bash
git add DeltaT_Xi_StoreData_pymavlink.py cosma/gui/__init__.py cosma/gui/adapter.py tests/test_gui_adapter.py
git commit -m "feat: add GUIAdapter and engine collector injection for PySide6 GUI"
```

---

### Task 1: Coordinate Math and Track Data Model

**Files:**
- Create: `cosma/gui/geo.py`
- Test: `tests/test_gui_geo.py`

**Interfaces:**
- Consumes: nothing
- Produces: `TrackPoint(lat, lon, heading, timestamp)` namedtuple; `equirect_project(lat, lon, center_lat, center_lon) -> (x_m, y_m)` — returns meters from center; `compute_view_transform(points, widget_w, widget_h, margin) -> ViewTransform` — computes scale and offset for rendering; `swath_half_width(depth_m, sector_deg=120.0) -> float` — returns half-width in meters; `format_dms(deg) -> str` — formats decimal degrees to DMS string

- [ ] **Step 1: Write failing tests**

```python
# tests/test_gui_geo.py
import pytest
import math

def test_equirect_project_origin():
    from cosma.gui.geo import equirect_project
    x, y = equirect_project(48.0, -3.0, 48.0, -3.0)
    assert x == pytest.approx(0.0)
    assert y == pytest.approx(0.0)

def test_equirect_project_offset():
    from cosma.gui.geo import equirect_project
    x, y = equirect_project(48.001, -3.001, 48.0, -3.0)
    assert y == pytest.approx(111.32, rel=0.01)  # ~111m per 0.001° lat
    assert x == pytest.approx(-74.4, rel=0.05)   # cos(48°) * 111.32

def test_swath_half_width():
    from cosma.gui.geo import swath_half_width
    hw = swath_half_width(50.0, 120.0)
    assert hw == pytest.approx(50.0 * math.tan(math.radians(60.0)), rel=0.001)

def test_compute_view_transform_single_point():
    """Single point must not cause division by zero."""
    from cosma.gui.geo import compute_view_transform, TrackPoint
    pts = [TrackPoint(48.0, -3.0, 0.0, 0.0)]
    vt = compute_view_transform(pts, 800, 600, margin=50)
    assert vt.scale > 0
    assert vt.offset_x is not None

def test_compute_view_transform_empty():
    from cosma.gui.geo import compute_view_transform
    vt = compute_view_transform([], 800, 600, margin=50)
    assert vt.scale > 0

def test_format_dms_north():
    from cosma.gui.geo import format_dms
    result = format_dms(48.8583)
    assert "48°" in result
    assert "51'" in result
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_gui_geo.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement `cosma/gui/geo.py`**

- `TrackPoint = namedtuple('TrackPoint', ['lat', 'lon', 'heading', 'timestamp'])`
- `equirect_project(lat, lon, center_lat, center_lon)` — standard equirectangular: `x = (lon - center_lon) * 111320 * cos(center_lat_rad)`, `y = (lat - center_lat) * 111320`
- `ViewTransform = namedtuple('ViewTransform', ['scale', 'offset_x', 'offset_y', 'center_lat', 'center_lon'])` — computed from bounding box of projected points; for empty or single point, use a default extent of 200m
- `swath_half_width(depth_m, sector_deg=120.0)` — `depth_m * tan(sector_deg/2 in radians)`
- `format_dms(deg)` — degrees, minutes, decimal seconds

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_gui_geo.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add cosma/gui/geo.py tests/test_gui_geo.py
git commit -m "feat: add coordinate math and track data model for survey GUI"
```

---

### Task 2: Track Plotter Widget

**Files:**
- Create: `cosma/gui/track_plotter.py`
- Test: visual verification (QPainter widget)

**Interfaces:**
- Consumes: `TrackPoint`, `equirect_project`, `compute_view_transform`, `swath_half_width` from Task 1
- Produces: `TrackPlotterWidget(QWidget)` with `add_point(lat, lon, heading, depth_estimate)`, `clear()`, `set_depth_estimate(depth_m: float)`

- [ ] **Step 1: Create `cosma/gui/track_plotter.py`**

`TrackPlotterWidget(QWidget)`:
- `_points: list[TrackPoint]` — track history
- `_depth_estimate: float` — default 50.0
- `_pan_offset: QPointF` — for drag-to-pan
- `_zoom: float` — mouse wheel zoom
- `add_point(lat, lon, heading, depth_estimate=None)` — appends point, calls `update()`
- `paintEvent(QPaintEvent)`:
  1. Fill background dark navy (#1a1a2e)
  2. Compute `ViewTransform` from `_points`, `_zoom`, `_pan_offset`
  3. Draw grid lines (gray, with lat/lon labels at edges)
  4. Draw coverage ribbons: for each point, compute polygon perpendicular to heading with half-width from `swath_half_width`, fill semi-transparent cyan (#00ffff40)
  5. Draw track line (yellow, 2px)
  6. Draw vessel icon at last point (white triangle, 12px, rotated by heading)
  7. Draw scale bar in bottom-right corner
- `wheelEvent` — zoom in/out around cursor
- `mousePressEvent` / `mouseMoveEvent` — middle-button pan

- [ ] **Step 2: Run existing test suite to ensure nothing broke**

Run: `pytest`
Expected: all PASS

- [ ] **Step 3: Commit**

```bash
git add cosma/gui/track_plotter.py
git commit -m "feat: add track plotter widget with coverage ribbons"
```

---

### Task 3: Navigation Panel Widget

**Files:**
- Create: `cosma/gui/nav_panel.py`
- Test: `tests/test_gui_geo.py` (add format tests)

**Interfaces:**
- Consumes: `format_dms` from Task 1
- Produces: `NavPanelWidget(QWidget)` with `update_nav(heading, pitch, roll, lat, lon, speed_mps, gps_age, attitude_age)`

- [ ] **Step 1: Add format tests for edge cases**

```python
# append to tests/test_gui_geo.py
def test_format_coordinate_no_fix():
    """Zero lat and zero lon should indicate no GPS fix."""
    from cosma.gui.geo import format_coordinate
    result = format_coordinate(0.0, is_lat=True)
    assert result == "No Fix"

def test_format_coordinate_valid():
    from cosma.gui.geo import format_coordinate
    result = format_coordinate(48.8583, is_lat=True)
    assert "N" in result or "48°" in result

def test_format_speed_knots():
    from cosma.gui.geo import mps_to_knots
    assert mps_to_knots(1.0) == pytest.approx(1.9438, rel=0.01)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_gui_geo.py -v -k "coordinate or speed"`
Expected: FAIL — `ImportError`

- [ ] **Step 3: Add `format_coordinate(deg, is_lat) -> str` and `mps_to_knots(mps) -> float` to `cosma/gui/geo.py`**

`format_coordinate`: when `deg == 0.0`, return `"No Fix"`. Otherwise format as DMS with N/S or E/W suffix.
`mps_to_knots`: `mps * 1.9438444924574`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_gui_geo.py -v`
Expected: PASS

- [ ] **Step 5: Create `cosma/gui/nav_panel.py`**

`NavPanelWidget(QWidget)`:
- Internal state: `_heading`, `_pitch`, `_roll`, `_lat`, `_lon`, `_speed_kn`, `_gps_age`, `_attitude_age`
- `update_nav(heading, pitch, roll, lat, lon, speed_mps, gps_age, attitude_age)` — stores values, calls `update()`
- `paintEvent(QPaintEvent)`:
  1. **Compass** (top section): circle with tick marks every 10°, N/E/S/W labels, ship triangle at center pointing north, card rotates so heading is at top. Large text: `{heading:.1f}°`
  2. **Pitch/Roll** (middle section): two horizontal bars. Center = 0°. Bar extends left/right for roll, up/down for pitch. Color: green (<5°), yellow (5-10°), red (>10°). Text: `P: {pitch:.1f}° R: {roll:.1f}°`
  3. **Position** (bottom section): lat/lon in DMS (using `format_coordinate`). Large font.
  4. **Speed**: `{speed:.1f} kn` in large font
  5. **Staleness**: if `gps_age > 2.0`, position/speed/heading text turns red. If `attitude_age > 2.0`, pitch/roll text turns red. If age is inf or timestamp was 0.0, show "No Fix" / "No IMU".

- [ ] **Step 6: Run full test suite**

Run: `pytest`
Expected: all PASS

- [ ] **Step 7: Commit**

```bash
git add cosma/gui/nav_panel.py cosma/gui/geo.py tests/test_gui_geo.py
git commit -m "feat: add navigation panel widget with compass and gauges"
```

---

### Task 4: Config Dialog and Persistence

**Files:**
- Create: `cosma/gui/config_dialog.py`
- Test: `tests/test_gui_config.py`

**Interfaces:**
- Consumes: nothing
- Produces: `ConfigDialog(QDialog)` with `get_config() -> dict`; `load_config(path) -> dict`; `save_config(path, config: dict)`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_gui_config.py
import pytest
from pathlib import Path

def test_save_load_config_roundtrip(tmp_path):
    from cosma.gui.config_dialog import save_config, load_config
    config = {
        'ip_addr': '192.168.0.2', 'port': 4040,
        'range_m': 100, 'gain_db': 10,
        'mavlink_connection': 'udpin:0.0.0.0:9002',
        'enable_mavlink': True,
        'export_path': str(tmp_path / 'data'),
        'depth_estimate': 75.0,
    }
    ini = tmp_path / 'test.ini'
    save_config(ini, config)
    loaded = load_config(ini)
    assert loaded['ip_addr'] == '192.168.0.2'
    assert loaded['port'] == 4040
    assert loaded['depth_estimate'] == 75.0
    assert loaded['enable_mavlink'] is True

def test_load_config_missing_file(tmp_path):
    from cosma.gui.config_dialog import load_config
    config = load_config(tmp_path / 'nonexistent.ini')
    assert config['ip_addr'] == '192.168.0.2'  # defaults
    assert config['depth_estimate'] == 50.0

def test_validate_config_bad_port():
    from cosma.gui.config_dialog import validate_config
    errors = validate_config({'port': -1, 'range_m': 100, 'gain_db': 10, 'depth_estimate': 50.0})
    assert any('port' in e.lower() for e in errors)

def test_validate_config_bad_range():
    from cosma.gui.config_dialog import validate_config
    errors = validate_config({'port': 4040, 'range_m': 0, 'gain_db': 10, 'depth_estimate': 50.0})
    assert any('range' in e.lower() for e in errors)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_gui_config.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement `cosma/gui/config_dialog.py`**

Free functions (testable without Qt):
- `load_config(path: Path) -> dict` — reads INI file with `configparser`, returns dict with typed values and defaults for missing keys. Default `depth_estimate=50.0`.
- `save_config(path: Path, config: dict)` — writes INI file.
- `validate_config(config: dict) -> list[str]` — returns list of error strings. Checks: port 1-65535, range_m 1-250, gain_db 0-40, depth_estimate > 0.

`ConfigDialog(QDialog)`:
- Constructor populates form fields from config dict.
- OK button calls `validate_config()`; if errors, shows `QMessageBox.warning`.
- `get_config() -> dict` returns current form values.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_gui_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add cosma/gui/config_dialog.py tests/test_gui_config.py
git commit -m "feat: add config dialog with INI persistence and validation"
```

---

### Task 5: Log Panel, Status Indicators, and Main Window Assembly

**Files:**
- Create: `cosma/gui/log_panel.py`
- Create: `cosma/gui/status_indicators.py`
- Create: `cosma/gui/survey_dashboard.py`
- Create: `cosma/gui/main_window.py`
- Create: `cosma/gui/app.py`
- Test: visual verification + smoke test

**Interfaces:**
- Consumes: `TrackPlotterWidget` (Task 2), `NavPanelWidget` (Task 3), `ConfigDialog` / `load_config` / `save_config` (Task 4), `GUIAdapter` (Task 0), `PymavlinkDataCollector` (existing), `DeltaTXiStoreData` (existing, modified Task 0)
- Produces: `python -m cosma.gui` launches the application

- [ ] **Step 1: Create `cosma/gui/log_panel.py`**

`LogPanel(QPlainTextEdit)`:
- Read-only, max 5000 lines (remove oldest when exceeded).
- `append_log(message: str)` — prepends timestamp `[HH:MM:SS]`, appends text, scrolls to bottom.
- Dark background, light monospace text.

- [ ] **Step 2: Create `cosma/gui/status_indicators.py`**

`StatusIndicator(QWidget)`:
- Paints a colored dot (green/red/gray) + label text.
- `set_status(connected: bool, label: str)`

`StatusBar(QWidget)`:
- Contains 4 `StatusIndicator` instances: sonar, mavlink, ping_rate, file.
- `update_sonar(connected: bool)`
- `update_mavlink(connected: bool, age: float)`
- `update_ping_rate(rate: float)`
- `update_file(filename: str, size_bytes: int)`

- [ ] **Step 3: Create `cosma/gui/survey_dashboard.py`**

`SurveyDashboard(QWidget)`:
- Layout: `QHBoxLayout` — left 70% track plotter, right 30% `QVBoxLayout` with nav panel (top 60%) and log panel (bottom 40%). Split by `QSplitter` for resizability.
- Owns the 200ms `QTimer` that polls `PymavlinkDataCollector` and updates track plotter + nav panel.
- Connects `GUIAdapter.log_signal` to `LogPanel.append_log`.
- Connects `GUIAdapter.ping_signal` to ping rate computation.

- [ ] **Step 4: Create `cosma/gui/main_window.py`**

`MainWindow(QMainWindow)`:
- Central widget: `SurveyDashboard`
- Menu bar: File → Config, File → Exit
- Toolbar: Start (green icon), Stop (red icon), Config (gear icon)
- Status bar: `StatusBar` from `status_indicators`
- Owns the `PymavlinkDataCollector` (created at startup if MAVLink enabled in config).
- Start action: creates `DeltaTXiStoreData(pymavlink_collector=self._collector)` and `GUIAdapter`, starts acquisition in `QThread`. Passes absolute `export_path` (no chdir).
- Stop action: sets `adapter.is_running = False`, waits for thread to join (with timeout).
- Close event: if acquisition running, confirm dialog. Saves config.

- [ ] **Step 5: Create `cosma/gui/app.py`**

```python
def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # consistent cross-platform look
    config = load_config(Path("DeltaT_Xi_GUI.ini"))
    window = MainWindow(config)
    window.showMaximized()
    sys.exit(app.exec())
```

- [ ] **Step 6: Update `cosma/gui/__init__.py`** to expose `main`.

- [ ] **Step 7: Run existing test suite to ensure nothing broke**

Run: `pytest`
Expected: all PASS

- [ ] **Step 8: Manual smoke test — launch the GUI**

Run: `python -m cosma.gui`
Expected: window opens, shows dark track plotter (empty), nav panel (No Fix / No IMU), log panel, status bar. Close without crash.

- [ ] **Step 9: Commit**

```bash
git add cosma/gui/log_panel.py cosma/gui/status_indicators.py cosma/gui/survey_dashboard.py cosma/gui/main_window.py cosma/gui/app.py cosma/gui/__init__.py
git commit -m "feat: assemble PySide6 survey dashboard with all widgets"
```

---

### Task 6: Integration Test and Polish

**Files:**
- Modify: `cosma/gui/main_window.py` (bug fixes from smoke test)
- Modify: any widget files as needed
- Test: `tests/test_gui_smoke.py`

**Interfaces:**
- Consumes: all previous tasks
- Produces: working `python -m cosma.gui` application, full test suite green

- [ ] **Step 1: Write smoke test**

```python
# tests/test_gui_smoke.py
import pytest

def test_main_window_creates(qtbot):
    """MainWindow can be instantiated with default config."""
    from cosma.gui.main_window import MainWindow
    from cosma.gui.config_dialog import load_config
    from pathlib import Path
    config = load_config(Path("nonexistent.ini"))  # defaults
    config['enable_mavlink'] = False  # no hardware in CI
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
```

- [ ] **Step 2: Run smoke tests**

Run: `pytest tests/test_gui_smoke.py -v`
Expected: PASS (requires `pytest-qt` — install with `pip install pytest-qt`)

- [ ] **Step 3: Fix any issues found in smoke tests or manual testing**

- [ ] **Step 4: Run full test suite**

Run: `pytest`
Expected: all tests PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_gui_smoke.py
git commit -m "test: add GUI smoke tests for main window, track plotter, nav panel"
```

---

## Closing Checks

- [ ] Run `pytest` — all tests green
- [ ] Run `python -m cosma.gui` — application launches, shows dashboard
- [ ] Verify config dialog opens, saves, and loads settings
- [ ] Verify log panel shows timestamped messages
- [ ] Verify track plotter zooms and pans with mouse
- [ ] Verify status bar shows connection states
