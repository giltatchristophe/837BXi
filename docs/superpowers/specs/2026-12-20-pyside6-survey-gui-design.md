# PySide6 Survey GUI — Design Specification

## Intent and Why

Replace the 412-line tkinter GUI (`DeltaT_Xi_GUI_pymavlink.py`) with a PySide6
application that serves as the primary operator interface during multibeam sonar
surveys on a USV. The existing GUI is a configuration form with a text log — it
offers no situational awareness to the survey operator monitoring the USV over a
radio link. The operator needs to see where the USV is, where it has been, that
the sonar is pinging, and that the coverage has no gaps between survey lines.

This is **Sub-project A** of three:
- **A. PySide6 GUI + Survey Dashboard** (this spec) — real-time monitoring on Pi
- B. Georeferencing Engine — beam geometry → world XYZ
- C. Post-Processing GUI — replay, merge, export, 3D viewer, despiking

Sub-project A delivers a working PySide6 replacement immediately usable on the
Raspberry Pi. Sub-projects B and C add post-processing tabs later in the same
application shell.

## Goals

1. **Track plotter** showing the USV's GPS track in real time, with geometric
   swath-coverage ribbons calculated from an operator-supplied depth estimate and
   the sonar's 120° sector angle.
2. **Navigation indicators** for heading, pitch, roll, latitude, longitude, and
   speed — all sourced from the existing `PymavlinkDataCollector`.
3. **Acquisition controls** (start, stop, config) equivalent to the current GUI,
   with the same INI-file persistence.
4. **Connection status** for sonar TCP link and MAVLink link.
5. **Activity log** replacing the current `scrolledtext` widget.
6. **Cross-platform**: runs on Raspberry Pi OS (ARM64) and Windows 11 (x86_64).
7. **Lightweight**: no heavy 3D or map tile dependencies — pure QPainter 2D
   rendering for all custom widgets.

## Non-Goals

- Real-time beamformed sonar display (raw IGX data cannot be beamformed on Pi).
- Chart/map tile background behind the track plotter (would require network on
  the USV; a plain grid with lat/lon labels is sufficient).
- Post-processing features (Sub-project C).
- Georeferencing or depth computation (Sub-project B).
- Changing the acquisition engine (`DeltaTXiStoreData`). The GUI wraps it; it
  does not rewrite it.

## Anti-Goals (would make this a failure)

- GUI that blocks or crashes the acquisition loop.
- GUI death killing the recording (the existing daemon-thread design).
- CPU spin on the Pi (the existing `update_status` tight loop).
- Unusable over a laggy radio link (heavy redraws, unresponsive controls).

## Constraints

- **Python ≥ 3.9** (Raspberry Pi OS Bookworm ships 3.11).
- **PySide6 ≥ 6.5** (available on ARM64 via pip).
- **No new binary dependencies** beyond PySide6 and pymavlink (already installed).
- **Acquisition engine: one small change allowed.** The existing
  `DeltaTXiStoreData` class is used as-is except for one modification: its
  constructor accepts an optional `pymavlink_collector` parameter. When provided,
  it uses that collector instead of creating a new one. This lets the GUI create
  a single `PymavlinkDataCollector` at startup and share it with each
  `DeltaTXiStoreData` instance, so nav data is available before acquisition
  starts (critical for survey planning — the operator needs to see the USV's
  position and heading before clicking Start). The change is ~5 lines in the
  constructor. The GUI does not fork the acquisition into a separate process
  yet — that is a Phase 6+ concern. What changes NOW is: the acquisition thread
  is no longer a daemon thread, so it survives brief GUI restarts, and the GUI
  polls data from the collector instead of being push-updated.
- **No os.chdir()**: the existing GUI calls `os.chdir(export_path)` which is
  process-global and would break post-processing tabs later. The new GUI passes
  an absolute path to the acquisition engine instead.
- **Existing file layout preserved**: `DeltaT_Xi_StoreData_pymavlink.py` and
  `pymavlink_data.py` stay at the project root. New GUI code goes under
  `cosma/gui/`.

## Approaches Considered

### A. Minimal port — PySide6 version of the current form (rejected)
Just replace tkinter with PySide6 widgets. Same layout, same text log. Solves
the CPU spin and cross-platform issues but adds zero situational awareness. Does
not meet the user's requirement for track plotter and nav indicators.

### B. Full marine GIS — tiled maps, AIS overlay, depth grid (rejected)
Requires network access on the USV for map tiles, adds significant complexity,
and would strain the Pi's GPU. Overkill for a track plotter that shows survey
lines on a plain grid.

### C. Custom QPainter dashboard — chosen
A PySide6 `QMainWindow` with custom-painted widgets for the track plotter and
nav gauges. All rendering uses `QPainter` — no OpenGL, no map tiles, no heavy
dependencies. The track plotter draws lat/lon waypoints, connects them, and
paints swath-width ribbons as semi-transparent polygons. Nav indicators are
painted compass/gauge widgets. Lightweight enough for Pi, visually clear for a
remote operator.

**Why C**: balances information density with Pi performance. Custom QPainter
widgets are fast, don't require GPU, and give full control over the display.

## Architecture

```
cosma/gui/
├── __init__.py
├── app.py               # QApplication entry, argument parsing, mode detection
├── main_window.py        # QMainWindow shell, menu bar, status bar, layout
├── survey_dashboard.py   # Survey mode: assembles track plotter + nav panel + log
├── track_plotter.py      # QWidget: 2D lat/lon track with coverage ribbons
├── nav_panel.py          # QWidget: heading compass, pitch/roll gauge, lat/lon/speed
├── config_dialog.py      # QDialog: sonar IP, port, range, gain, MAVLink, export path
├── log_panel.py          # QPlainTextEdit-based activity log with max line cap
└── status_indicators.py  # Status bar widgets: sonar link, MAVLink link, ping rate
```

### Entry point

`python -m cosma.gui` launches the application. On Raspberry Pi (detected via
`platform.machine()` returning `aarch64`), the survey dashboard opens by
default. On Windows, the same dashboard opens — post-processing tabs will be
added in Sub-project C.

### Data flow

```
PymavlinkDataCollector (created once at GUI startup, shared with engine)
        │  runs in its own daemon thread at 5Hz
        │
        ▼
   QTimer (200ms)  ←── polls get_combined_data() / get_gps_data() / get_attitude_data()
        │                (available immediately, before acquisition starts)
        ├──► TrackPlotter.add_point(lat, lon, heading, depth_estimate)
        ├──► NavPanel.update(heading, pitch, roll, lat, lon, speed)
        └──► StatusIndicators.update(sonar_connected, mavlink_connected, ping_rate)

DeltaTXiStoreData(pymavlink_collector=shared_collector)
        │  .run_with_gui(adapter) in QThread
        ▼
   GUIAdapter  ←── receives log_message() calls, emits Qt signal
        │
        └──► LogPanel.append(message)
             StatusIndicators.update_ping_count()
```

The GUI **never** calls the acquisition engine directly from the main thread.
A `GUIAdapter` object implements the same interface that `run_with_gui()` expects
(`log_message()`, `is_running` property) but emits Qt signals instead of calling
tkinter's `root.after()`. The acquisition thread posts through these signals;
Qt's signal-slot mechanism handles the cross-thread dispatch safely.

### Track Plotter design

- Maintains a list of `(lat, lon, heading, timestamp)` tuples.
- Converts lat/lon to pixel coordinates using a simple equirectangular
  projection centered on the data's bounding box, with auto-zoom.
- Draws:
  - **Grid lines** with lat/lon labels at regular intervals.
  - **Track line** connecting all points (white/yellow on dark background).
  - **Coverage ribbon**: at each point, computes swath half-width as
    `depth_estimate * tan(60°)` (for 120° sector), draws a semi-transparent
    polygon perpendicular to the heading. Overlapping ribbons become more opaque,
    making gaps visible.
  - **Current position** as a vessel icon (triangle pointing in heading direction).
  - **Scale bar** in the corner.
- Pan and zoom with mouse wheel / middle-drag.
- Redraws at ~5 FPS (every 200ms QTimer tick) — only the latest points added.

### Nav Panel design

- **Heading compass**: circular gauge with ship icon at center, heading value in
  large text. Source: `gps_data['heading']` or `attitude_data['yaw']`.
- **Pitch/Roll bars**: two horizontal/vertical bar gauges showing degrees,
  color-coded (green < 5°, yellow 5-10°, red > 10°).
  Source: `attitude_data['pitch']` and `attitude_data['roll']`.
- **Position display**: lat/lon in degrees-minutes-seconds format, large font.
  Source: `gps_data['lat']`, `gps_data['lon']`.
- **Speed display**: speed in knots, large font.
  Source: `gps_data['speed']` converted from m/s to knots.
- All values show age indicators — if data is stale (> 2s), the value turns red.

### Configuration

- Settings persisted in `DeltaT_Xi_GUI.ini` (same as current GUI).
- **New setting**: `DepthEstimate` (float, meters) — used for coverage ribbon
  width calculation. Default: 50.0.
- Config dialog is modal, opened from menu or toolbar button.
- Changes to sonar/MAVLink settings take effect on next acquisition start.

### Acquisition lifecycle

1. User clicks "Start" → GUI creates `DeltaTXiStoreData` instance and
   `GUIAdapter`, starts acquisition in a **non-daemon** `QThread`.
2. Acquisition loop runs, posting log messages via `GUIAdapter.log_message()`
   which emits a Qt signal → `LogPanel` appends the text.
3. `PymavlinkDataCollector` runs independently (its own daemon thread at 5Hz).
   The 200ms QTimer polls it for the latest nav data.
4. User clicks "Stop" → sets `adapter.is_running = False`, acquisition loop
   exits naturally, thread joins.
5. If the GUI crashes/closes while acquisition is running, the non-daemon thread
   continues until its current ping completes, then exits cleanly because
   `is_running` is now False. This is an improvement over the daemon thread which
   was killed instantly.

### Status Bar

- **Sonar**: green/red dot + "Connected" / "Disconnected"
- **MAVLink**: green/red dot + "Active" / "Inactive" + data age
- **Ping rate**: "X.X pings/s" computed from acquisition log messages
- **File**: current IGX filename and size

## What is left to the builder

- Exact widget dimensions and layout proportions (should be responsive).
- Exact colors for the track plotter and nav gauges (should work on a daylight-
  readable display — dark background, bright foreground).
- Font sizes (should be readable from a distance on a small screen).
- The precise QPainter rendering code for compass, gauges, and track plotter.
- Error handling for edge cases (no GPS fix yet, MAVLink not connected, etc.).
- The `QThread` lifecycle management details.
