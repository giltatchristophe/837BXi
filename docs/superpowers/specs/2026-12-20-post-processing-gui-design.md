# Post-Processing GUI — Design Specification

## Intent

Provide a Windows desktop application for post-processing multibeam sonar
data acquired by the COSMA DeltaT-Xi system. The surveyor loads paired
IGX + 83P files and can: inject navigation into 83P headers, export
georeferenced CSV, view the point cloud in 3D, and despike the data
with both automatic filters and manual editing. A sidecar mask file
preserves reject decisions without modifying raw data.

## Goals

- One-click workflows: load files → process → export
- Real-time 3D point cloud visualization from georef engine output
- Statistical and manual despiking with undo
- Dual skin: professional dark theme and "Wing Commander 3-inspired" retro theme
- Never import acquisition-only code (pymavlink, DeltaT_Xi_StoreData)

## Non-Goals

- Real-time acquisition (that's the Pi survey GUI)
- Beamforming from raw IGX element data (Imagenex software does this)
- Networking or multi-user features

## Anti-Goals

- Modifying raw IGX or 83P files (all edits are sidecar masks)
- Silently discarding or fabricating navigation data
- Importing Wing Commander assets, fonts, audio, or names

## Constraints

- Python 3.10+, PySide6, pyqtgraph (GLViewWidget for 3D)
- Must not import `cosma.gui.*`, `pymavlink`, or acquisition modules
- Shared core: `cosma.igx_reader`, `cosma.p83_format`, `cosma.georef`,
  `cosma.csv_export`, `cosma.nav_merge`
- Long operations in worker threads with progress and cancel
- 3D viewer fed with local east/north/depth float32 arrays, not lat/lon
- Despiking filters in pure-numpy module, testable without Qt
- Skins are stylesheet/theme layers only — no structural code changes

## Package Structure

```
cosma/postproc/
    __init__.py
    __main__.py          # entry point: python -m cosma.postproc
    app.py               # QApplication setup, skin chooser dialog
    main_window.py       # QMainWindow with QTabWidget
    skin.py              # Professional and WC3-inspired stylesheets
    workers.py           # QThread workers for long jobs
    tab_merge.py         # Tab: IGX→83P nav merge
    tab_export.py        # Tab: georeferenced CSV export
    tab_viewer.py        # Tab: 3D point cloud viewer
    tab_despike.py       # Tab: despiking tools
    despike_filters.py   # Pure-numpy statistical filters (no Qt)
    despike_mask.py      # Sidecar mask I/O (numpy .npz)
    cloud_builder.py     # Builds east/north/depth arrays from georef engine
```

## Approaches

### A. Monolithic single-file GUI
All tabs in one file. Quick to write but unmaintainable. **Rejected.**

### B. Separate tab modules in cosma/postproc/ (chosen)
Each tab is its own module with a QWidget. Shared workers module handles
threading. Despiking logic is pure-numpy, tested independently. Clean
separation of concerns. Each tab can be developed and tested incrementally.

### C. Plugin-based tab system
Over-engineered for 4 known tabs. No benefit for a fixed feature set.
**Rejected.**

## Tab Details

### Tab 1: Nav Merge (IGX → 83P)
- File selectors: IGX file, 83P file, output 83P path
- Wraps `cosma.nav_merge.merge_nav_into_p83()`
- Progress bar during merge
- Summary: pings processed, nav fields injected

### Tab 2: Georeferenced CSV Export
- File selectors: IGX file, 83P file, output CSV path
- Options: skip_no_attitude checkbox, verbose checkbox
- Wraps `cosma.csv_export.export_georeferenced_csv()`
- Progress bar (requires callback addition to export function)
- Summary: processed/total pings, skipped counts, beam count

### Tab 3: 3D Point Cloud Viewer
- Loads paired IGX + 83P (both required for georeferencing)
- Builds point cloud via `cosma.georef.georeference_ping()` per ping
- Stores as east/north/depth float32 arrays in local coordinates
- Decimation for display (every Nth ping, random subsample)
- pyqtgraph GLViewWidget with GLScatterPlotItem
- Color by depth (blue gradient) or intensity
- Mouse orbit, pan, zoom
- Ping range slider for temporal exploration

### Tab 4: Despiking
- 2D cross-section view: across-track (x) vs depth (y) for selected ping range
- Automatic filters (pure-numpy, `despike_filters.py`):
  - Range gate: reject depths outside min/max
  - Angle gate: reject beams outside angle range
  - Median/MAD filter: reject outliers per beam column
- Manual editing: ROI rectangle selection in 2D view to reject points
- Mask stored in sidecar `.npz` file: boolean ping×beam array
- Undo/redo for mask edits
- CSV and 3D viewer honor the active mask

## Skins

### Professional (default)
Dark theme similar to survey GUI (#1a1a2e background, #22223a panels,
clean sans-serif text, blue/teal accents).

### Wing Commander 3-inspired
Retro-futuristic green phosphor CRT aesthetic:
- Black background, green (#00ff41) text and borders
- Scanline overlay effect via stylesheet
- Amber (#ffb000) for warnings/highlights
- Monospace font for all text
- "CRT glow" via subtle text-shadow in stylesheet
- No copyrighted assets — purely palette and CSS effects

Skin selection: dialog at launch with two buttons. Choice saved in config.

## Worker Thread Pattern

```python
class ExportWorker(QThread):
    progress = Signal(int, int)  # current, total
    finished = Signal(object)    # ExportStats
    error = Signal(str)

    def run(self):
        try:
            stats = export_georeferenced_csv(...)
            self.finished.emit(stats)
        except Exception as e:
            self.error.emit(str(e))
```

## Builder's Decisions

- Exact widget layout within tabs
- Decimation strategy for large point clouds (suggested: max 500K points)
- Specific MAD threshold for outlier detection (suggested: 3.0)
- File dialog filters and default paths
- Config file format and location (suggested: `postproc.ini`)
