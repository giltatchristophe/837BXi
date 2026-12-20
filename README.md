# COSMA DeltaT-Xi Professional

Multibeam sonar acquisition and post-processing suite for the **Imagenex DeltaT 837BXi** (240/480 beams, 120 deg sector) on an unmanned surface vehicle (USV) with Pixhawk autopilot.

## Architecture

```
Raspberry Pi (onboard USV)          Windows 11 (office)
 +--------------------------+        +----------------------------+
 | Sonar acquisition (UDP)  |        | Post-processing GUI        |
 | MAVLink GPS/IMU          |        |   Nav Merge                |
 | IGX recording            |        |   CSV Export (georef)      |
 | Real-time survey GUI     |        |   3D Point Cloud Viewer    |
 +--------------------------+        |   Despiking tools          |
            |                        +----------------------------+
            +-- IGX + 83P files transferred after survey --+
```

### Shared modules (both platforms)

| Module | Purpose |
|--------|---------|
| `cosma/igx_reader.py` | IGX raw sonar file reader (header-driven, variable ping size) |
| `cosma/p83_format.py` | 83P beamformed profile reader/writer |
| `cosma/nav_merge.py` | Inject GPS/heading from IGX nav fields into 83P headers |
| `cosma/georef.py` | Full-swath georeferencing engine (roll, pitch, heading correction) |
| `cosma/csv_export.py` | Georeferenced CSV export (timestamp, lat, lon, depth per beam) |

### Raspberry Pi only

| Module | Purpose |
|--------|---------|
| `pymavlink_data.py` | MAVLink GPS/IMU data collector from Pixhawk |
| `DeltaT_Xi_StoreData_pymavlink.py` | Sonar acquisition + recording |
| `cosma/gui/` | Real-time survey dashboard (swath, track, attitude) |

### Windows only

| Module | Purpose |
|--------|---------|
| `cosma/postproc/` | Post-processing GUI (4 tabs) |

## Installation

### Windows (post-processing)

```bash
# Option 1: Use the launcher (recommended)
launch_postproc.bat

# Option 2: Manual
python -m venv venv
venv\Scripts\activate
pip install -r requirements-windows.txt
python -m cosma.postproc
```

### Raspberry Pi (acquisition)

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements-pi.txt
python DeltaT_Xi_StoreData_pymavlink.py
```

## Post-Processing GUI

Launch with `python -m cosma.postproc` or use `launch_postproc.bat`.

At startup, choose between **Professional** mode or the **Wing Commander 3**-inspired fun mode.

### Tabs

1. **Nav Merge** -- Inject navigation from IGX into 83P file headers
2. **CSV Export** -- Full-swath georeferenced export (all beams, roll/pitch/heading corrected)
3. **3D Viewer** -- Interactive point cloud with depth or intensity coloring, optional despike mask overlay
4. **Despiking** -- Cross-section view with range gate, angle gate, median filter, ROI selection, undo/redo, mask save/load

## Data Formats

- **IGX** -- Raw sonar data (32 hydrophone elements x 500 range samples per ping, plus navigation)
- **83P** -- Beamformed profile data (480 beams, range + intensity per beam)
- **Despike mask** -- `.npz` compressed numpy boolean array (pings x beams)

## Development Phases

| Phase | Branch | Status |
|-------|--------|--------|
| 1. Navigation fixes | `phase1/navigation-fixes` | Complete |
| 2. Navigation quality | `phase2/navigation-quality` | Complete |
| 3. Autonomous acquisition | `phase3/autonomous-acquisition` | Complete |
| 4. IGX-to-83P merge | `phase4/igx-to-83p-merge` | Complete |
| 5A. Survey GUI (Pi) | `phase5a/pyside6-survey-gui` | Complete |
| 5B. Georeferencing engine | `phase5b/georeferencing-engine` | Complete |
| 5C. Post-processing GUI | `phase5c/post-processing-gui` | Complete |

## Testing

```bash
# Full suite (excludes pymavlink-dependent tests on Windows)
pytest tests/ --ignore=tests/test_pymavlink_data.py -v

# Post-processing only
pytest tests/test_postproc_shell.py tests/test_despike.py tests/test_cloud_builder.py tests/test_csv_export.py tests/test_georef.py -v
```

## Engineering Rules

- Never fabricate navigation values
- Never silently replace missing GPS/IMU with zero
- Never silently discard sonar packets
- Preserve raw data and original timestamps
- Validate output before claiming successful conversion
- Keep the system operationally robust for real marine survey work

## License

Proprietary -- Christophe Giltat
