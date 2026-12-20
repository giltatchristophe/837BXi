# Georeferencing Engine — Design Specification

## Intent

After a survey, the operator has an IGX file (raw sonar + navigation) and a matching 83P file (beamformed profiles, created by Imagenex DeltaT-Xi software). This engine computes a geographic position (lat, lon, depth) for every beam of every ping, and exports the result as a CSV file suitable for GIS tools, point cloud viewers, and bathymetric analysis.

**Why:** The Imagenex software creates 83P files but does not export georeferenced depth grids. The operator needs per-beam positions for chart production, volume calculation, and 3D visualization (Sub-project C).

## Goals

1. Compute (lat, lon, depth) for every beam of every ping in a paired IGX + 83P dataset.
2. Export as CSV: `timestamp, ping_number, beam_number, lat, lon, depth_m, intensity, across_track_m`.
3. Handle both 240-beam and 480-beam 83P files (the DeltaT supports both modes).
4. Validate inputs: ping count match, valid navigation, beam range sanity.
5. CLI entry point for batch processing without a GUI.

## Non-Goals

- Lever arm corrections (GPS-to-transducer offset) — deferred to a future version. On the user's small USV, the offset is under 1m; at typical survey depths (5–30m) this is acceptable for initial work.
- Sound velocity profiling — uses the constant SV from the 83P header. Adequate for shallow water with well-mixed conditions.
- Tide corrections — the operator applies these externally.
- Real-time georeferencing during acquisition — this is a post-processing tool.
- Beamforming from raw IGX data — the Imagenex software does this.

## Anti-Goals

- Fabricating navigation: if a ping has no valid GPS data (lat=0.0 AND lon=0.0), do NOT interpolate or zero-fill. Skip the ping and log it.
- Silently dropping beams: if a beam range is 0 (no detection), write the row with depth=NaN, not omit it.
- Claiming correct georeferencing without validating the geometry: the test suite must verify known beam positions against hand-calculated values.

## Constraints

- Python 3.10+, no new dependencies beyond stdlib + numpy (numpy for vectorized trig on 480 beams × thousands of pings).
- Must work on Windows 11 (operator's post-processing machine) and Raspberry Pi (not required, but no platform-specific code).
- Pure functions: the georeferencing engine has no side effects, no file I/O, no GUI dependency.
- All project-wide rules from the master spec apply (never fabricate nav, preserve raw data, log errors with diagnostics).

## Architecture

```
cosma/georef.py          — Pure beam geometry math
cosma/csv_export.py      — Pairs IGX + 83P, drives georef, writes CSV
cosma/cli_georef.py      — CLI entry point (argparse)
cosma/__main__.py        — Updated to route 'georef' subcommand
tests/test_georef.py     — Beam geometry unit tests
tests/test_csv_export.py — Integration tests with real/synthetic data
```

### Dependencies

- `cosma/igx_reader.py` (Phase 4) — `read_ping_nav()`, `iterate_pings()`, `IGXNavData`
- `cosma/p83_format.py` (Phase 4) — `read_ping_header()`, `iterate_pings()`, `P83PingHeader`

**Note:** These files exist on `phase4/igx-to-83p-merge` but not yet on the current working branch. They must be cherry-picked or the branch must be based on that commit.

## Beam Geometry

### 83P Angle Convention

The 83P format encodes beam angles where **180° = nadir (vertical down)**:

- `start_angle_raw` (2 bytes, big-endian at offset 76): first beam angle × 100
- `angle_increment_raw` (1 byte at offset 78): angle step × 100
- Port beams have angle < 180° (negative from nadir)
- Starboard beams have angle > 180° (positive from nadir)

For the user's real data: start=120.13°, increment=0.25°, 480 beams → last beam at 239.88°.

### Per-Beam Computation

For each beam `b` of ping `p`:

```
# 1. Beam angle in sonar frame
beam_angle_deg = (start_angle_raw + b * angle_increment_raw) / 100.0
angle_from_nadir_deg = beam_angle_deg - 180.0

# 2. Slant range from profile data
slant_range_m = range_sample[b] * range_resolution_mm / 1000.0

# 3. Roll correction (roll tilts the entire beam fan)
corrected_angle_rad = radians(angle_from_nadir_deg + roll_deg)

# 4. Depth and across-track in sonar frame (depth below transducer, no heave)
depth_m = slant_range_m * cos(corrected_angle_rad)
across_track_m = slant_range_m * sin(corrected_angle_rad)

# 5. Along-track displacement from pitch
along_track_m = depth_m * tan(radians(pitch_deg))

# 6. Rotate to geographic frame by heading
heading_rad = radians(heading_deg)
east_m = across_track_m * cos(heading_rad) + along_track_m * sin(heading_rad)
north_m = -across_track_m * sin(heading_rad) + along_track_m * cos(heading_rad)

# 7. Geographic position
lat = vessel_lat + north_m / 111320.0
lon = vessel_lon + east_m / (111320.0 * cos(radians(vessel_lat)))
```

### Roll Sign Convention

Positive roll = starboard side down (MAVLink convention, stored as-is in IGX).
When the vessel rolls starboard-down by +R degrees, the entire beam fan rotates
clockwise (looking from stern): port beams become less oblique, starboard beams
become more oblique. The formula `angle_from_nadir + roll_deg` is correct:
a nadir beam with +10° roll lands at +10° from vertical (starboard side).

### Edge Cases

**Navigation validity uses field values, not status bits.** The IGX status byte 3
(byte 65) is known-buggy in existing files: bits 1 (PRH) and 3 (HDT) are never
set even when heading/pitch/roll fields contain valid data (Technical Audit §3.2).
The engine checks actual field values:

- **No GPS**: lat == 0.0 AND lon == 0.0 → skip entire ping, log warning
- **No heading**: heading_deg == 0.0 AND course_deg == 0.0 → skip ping (across-track direction undefined)
- **No attitude**: pitch_deg == 0.0 AND roll_deg == 0.0 → georeference with flat assumption (no correction needed), flag in output
- **Range = 0**: no seafloor detection → write depth=NaN, lat/lon=NaN

### Ping Pairing Strategy

IGX and 83P files may have off-by-one ping count differences (observed: IGX=15789,
83P=15788). Ping numbering schemes differ between formats. The engine uses
**sequential index pairing**: IGX ping[i] pairs with 83P ping[i]. If counts differ,
process min(igx_count, p83_count) pings and log a warning about skipped pings.
Strict count-match validation is NOT enforced.

## 83P Profile Data Layout

After the 256-byte header, beam data is packed as:

```
[range_beam_0 (uint16 BE)] [range_beam_1] ... [range_beam_N-1]
[intensity_beam_0 (uint16 BE)] [intensity_beam_1] ... [intensity_beam_N-1]
```

When `intensity_included == 1`: total data = num_beams × 4 bytes.
When `intensity_included == 0`: total data = num_beams × 2 bytes (range only).

Range value → meters: `range_m = value * range_resolution_mm / 1000.0`

## CSV Output Format

```csv
timestamp,ping_number,beam_number,lat,lon,depth_m,heave_m,intensity,across_track_m,slant_range_m,beam_angle_deg
2025-09-08T14:49:45.123,0,0,48.12345678,-3.98765432,10.52,0.00,255,-8.73,11.24,-59.87
2025-09-08T14:49:45.123,0,1,48.12345679,-3.98765430,10.48,0.00,246,-8.61,11.18,-59.62
...
```

Fields:
- `timestamp`: from IGX ping header (ISO 8601)
- `ping_number`: sequential index
- `beam_number`: 0 to num_beams-1 (port to starboard)
- `lat`, `lon`: georeferenced beam footprint position (decimal degrees, 8 dp)
- `depth_m`: acoustic depth below transducer, no heave (meters, 2 dp)
- `heave_m`: heave from IGX (meters, positive up)
- `intensity`: backscatter intensity (0–65535)
- `across_track_m`: signed distance from track (negative=port, positive=starboard)
- `slant_range_m`: raw slant range from 83P profile
- `beam_angle_deg`: angle from nadir after roll correction

Skipped pings (no nav) are omitted. Beams with no detection have NaN for lat, lon, depth_m, across_track_m.

## IGX Timestamp Extraction

The IGX header stores date/time as **ASCII characters** at bytes 10–27, confirmed
from `DeltaT_Xi_StoreData_pymavlink.py` lines 508–526:

```
Bytes 10-11: DD (day, 2 ASCII digits)
Bytes 12-13: MM (month, 2 ASCII digits)
Bytes 14-17: YYYY (year, 4 ASCII digits)
Bytes 18-19: HH (hour)
Bytes 20-21: MM (minute)
Bytes 22-23: SS (second)
Bytes 24-26: mmm (milliseconds, 3 ASCII digits)
Byte 27: '0' (padding)
```

**Known issue:** Files recorded before Phase 1 fixes have month=01 always (Technical
Audit §3.4). The engine parses whatever is in the bytes and does not attempt repair.

The `igx_reader.py` will be extended with `read_ping_timestamp()` to extract and
parse this into a `datetime` object.

## CLI Interface

```
python -m cosma georef --igx path/to/file.IGX --p83 path/to/file.83P --output path/to/output.csv [--skip-no-attitude] [--verbose]
```

- `--igx`: IGX file with navigation
- `--p83`: matching 83P file (same ping count)
- `--output`: output CSV path
- `--skip-no-attitude`: skip pings with no attitude data instead of assuming flat
- `--verbose`: log per-ping diagnostics

Exit codes: 0 = success, 1 = validation error, 2 = I/O error.

## Approaches Considered

**A. Pure Python with numpy vectorization (chosen):**
Beam geometry for all 480 beams computed as numpy arrays per ping. Fast enough for 15k pings (~2–5 seconds). No external dependencies beyond numpy. Clean separation between math and I/O.

**B. Per-beam Python loops:**
Simpler code but ~100× slower for large files. At 480 × 15788 = 7.6M iterations, this takes minutes. Not acceptable for interactive use in Sub-project C.

**C. C extension for geometry:**
Maximum performance but adds build complexity, cross-platform issues, and makes debugging harder. Overkill for post-processing where numpy vectorization is plenty fast.

**Decision:** Approach A. Numpy is already a standard scientific Python dependency and will also be needed for Sub-project C's 3D viewer.

## Builder Check Resolutions

The following questions were raised by a builder review and resolved here:

1. **Status byte skip rules (my call):** IGX status byte 3 bits 1 and 3 are never set in
   existing files due to a known acquisition bug (Technical Audit §3.2). The engine checks
   actual field values (lat/lon, heading, pitch/roll) rather than status bits. This means
   ALL existing survey data can be processed. Status bits are logged but not gating.

2. **Ping count mismatch (my call):** Real data shows IGX=15789 vs 83P=15788 (off by 1).
   Engine uses sequential index pairing and processes min(igx_count, p83_count) pings.
   Mismatch is logged as a warning, not an error.

3. **Roll sign convention (my call):** The original formula `angle_from_nadir + roll_deg`
   is correct. Positive roll (starboard down) rotates the entire beam fan clockwise,
   shifting the nadir beam toward starboard. The reviewer confused sonar lateral
   displacement (lever arm effect) with beam direction (which dominates at typical
   depth-to-draft ratios). Validation: a synthetic test with +10° roll verifies that
   the nadir beam lands starboard of the vessel.

4. **Attitude source (answered):** IGX provides ALL navigation including attitude. The 83P
   beam profiles provide only range/intensity data. The engine reads nav from IGX and
   beam data from 83P.

5. **Depth reference (my call):** `depth_m` is pure acoustic depth below transducer:
   `slant_range * cos(corrected_angle)`. Heave is provided as a separate CSV column
   so the user can apply their own vertical datum. No heave in the depth formula.

6. **IGX_PING_SIZE bug (must fix):** Phase 4's `igx_reader.py` hardcodes
   `IGX_PING_SIZE = 39312` but the user's 20250908 file has pings of 39348 bytes.
   The `iterate_pings()` function must be fixed to read `total_bytes` from the
   IGX header (bytes 4-7, uint32 LE) instead of using the constant.

## What's Left to the Builder

- Test fixtures: synthetic 83P ping data with known geometry for deterministic verification
- Integration with Phase 4 modules (cherry-pick or rebase)
- numpy 2.2.6 is confirmed available in the current environment
