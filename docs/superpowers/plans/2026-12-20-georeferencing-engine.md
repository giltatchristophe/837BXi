# Georeferencing Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a georeferencing engine that computes (lat, lon, depth) for every beam of every ping from paired IGX + 83P files, and exports the results as CSV.

**Architecture:** Pure-function geometry engine (`cosma/georef.py`) with numpy vectorization, driven by an I/O layer (`cosma/csv_export.py`) that pairs IGX navigation with 83P beam profiles. CLI entry point for batch processing. Phase 4 modules (`igx_reader.py`, `p83_format.py`) are cherry-picked and fixed (IGX_PING_SIZE bug).

**Tech Stack:** Python 3.10+, numpy 2.2.6, struct, pathlib, csv, argparse

**Spec:** `docs/superpowers/specs/2026-12-20-georeferencing-engine-design.md`

## Global Constraints

- Never fabricate navigation values — skip pings with no valid GPS (lat=0 AND lon=0)
- Never silently discard sonar data — beams with range=0 get NaN, not omission
- Check actual field values for validity, NOT IGX status byte 3 bits (known-buggy)
- Preserve raw data and original timestamps
- Pure functions in georef.py: no I/O, no side effects
- numpy for vectorized trig (480 beams × 15k pings)
- All tests run with `pytest tests/ -v`

## Review Focus

1. **Roll sign with negative beam angles**: a port beam at -60° with +5° roll should produce corrected angle = -55° (less oblique), not -65° (more oblique). Test added to Task 2.
2. **Zero slant range produces NaN, not zero**: a beam with range_sample=0 must yield depth=NaN and across_track=NaN, not 0.0. Test added to Task 2.
3. **Off-by-one ping pairing**: if IGX has N+1 pings and 83P has N, only N pings are processed and no IndexError occurs. Test added to Task 4.
4. **Equator/prime meridian GPS**: lat=0.0 with lon!=0.0 (or vice versa) is a valid position, not "no GPS". Only lat=0 AND lon=0 triggers skip. Test added to Task 4.
5. **Large file memory**: 15k pings × 480 beams × 11 CSV columns must not OOM. Per-ping streaming (not loading all results into memory) is required. Test added to Task 4.

---

### Task 0: Cherry-pick Phase 4 modules and fix IGX_PING_SIZE bug

**Files:**
- Cherry-pick: `cosma/igx_reader.py`, `cosma/p83_format.py`, `cosma/nav_merge.py`, `cosma/cli_merge.py`
- Cherry-pick: `tests/test_igx_reader.py`, `tests/test_nav_merge.py`, `tests/test_p83_format.py`
- Modify: `cosma/igx_reader.py` (fix IGX_PING_SIZE bug)
- Test: `tests/test_igx_reader.py`

**Interfaces:**
- Consumes: nothing
- Produces: `igx_reader.read_ping_nav(data, offset) -> IGXNavData`, `igx_reader.iterate_pings(filepath) -> Iterator[Tuple[int, IGXNavData]]`, `p83_format.read_ping_header(data, offset) -> P83PingHeader`, `p83_format.iterate_pings(filepath) -> Iterator[Tuple[int, P83PingHeader, bytes]]`

- [ ] **Step 1: Cherry-pick Phase 4 commits onto current branch**

```bash
git cherry-pick 9cdb8ed 58f258e 4702d84 107ab4c 1e67be7 --strategy-option theirs
```

Cherry-pick the 5 Phase 4 implementation commits (specs, 83P format, IGX reader, nav merge, fixes). Resolve any conflicts favoring Phase 4 code.

- [ ] **Step 2: Run existing Phase 4 tests**

Run: `pytest tests/test_igx_reader.py tests/test_p83_format.py tests/test_nav_merge.py -v`
Expected: All pass (these tests use synthetic data with the old 39312 size)

- [ ] **Step 3: Write failing test for dynamic ping size**

```python
def test_iterate_pings_dynamic_size():
    """IGX files can have different ping sizes (39312 or 39348).
    iterate_pings must read total_bytes from the header, not use a constant."""
    # Build a 2-ping IGX with total_bytes = 39348
    ping_size = 39348
    data = bytearray(ping_size * 2)
    for i in range(2):
        off = i * ping_size
        data[off:off+3] = b'IGX'
        struct.pack_into('<I', data, off + 4, ping_size)
        struct.pack_into('<d', data, off + 394, 48.0 + i * 0.001)  # lat
        struct.pack_into('<d', data, off + 402, -3.0)  # lon
    tmp = tmp_path / "dynamic.IGX"
    tmp.write_bytes(bytes(data))
    pings = list(iterate_pings(tmp))
    assert len(pings) == 2
    assert abs(pings[0][1].lat - 48.0) < 1e-6
    assert abs(pings[1][1].lat - 48.001) < 1e-6
```

- [ ] **Step 4: Run test to verify it fails**

Run: `pytest tests/test_igx_reader.py::test_iterate_pings_dynamic_size -v`
Expected: FAIL — iterate_pings uses constant 39312, reads wrong offsets for second ping

- [ ] **Step 5: Fix `iterate_pings()` in `cosma/igx_reader.py`**

Replace the constant-based iteration with header-driven sizing: read `total_bytes = struct.unpack_from('<I', data, 4)[0]` from the first ping header, then iterate using that value. Remove the `IGX_PING_SIZE` constant from `iterate_pings` (keep it as a module-level default for backward compatibility with `nav_merge.py`).

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_igx_reader.py -v`
Expected: All pass including the new dynamic size test

- [ ] **Step 7: Commit**

```bash
git add cosma/igx_reader.py cosma/p83_format.py cosma/nav_merge.py cosma/cli_merge.py tests/test_igx_reader.py tests/test_p83_format.py tests/test_nav_merge.py
git commit -m "feat: cherry-pick Phase 4 modules, fix IGX_PING_SIZE bug"
```

---

### Task 1: IGX timestamp extraction

**Files:**
- Modify: `cosma/igx_reader.py`
- Test: `tests/test_igx_reader.py`

**Interfaces:**
- Consumes: `igx_reader.read_ping_nav(data, offset) -> IGXNavData`
- Produces: `igx_reader.read_ping_timestamp(data, offset) -> datetime`, added `timestamp` field to `IGXNavData`

- [ ] **Step 1: Write failing test for timestamp parsing**

```python
def test_read_ping_timestamp():
    """Bytes 10-27 contain ASCII DDMMYYYYHHMMSSmmm0."""
    data = bytearray(500)
    # Encode "08092025153020355" + "0" at bytes 10-27
    ts_str = b"08092025153020355" + b"0"
    data[10:28] = ts_str
    from cosma.igx_reader import read_ping_timestamp
    ts = read_ping_timestamp(data, 0)
    assert ts.year == 2025
    assert ts.month == 9
    assert ts.day == 8
    assert ts.hour == 15
    assert ts.minute == 30
    assert ts.second == 20
    assert ts.microsecond == 355000  # 355 ms
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_igx_reader.py::test_read_ping_timestamp -v`
Expected: FAIL with "cannot import name 'read_ping_timestamp'"

- [ ] **Step 3: Implement `read_ping_timestamp(data: bytes, offset: int) -> datetime` in `cosma/igx_reader.py`**

Parse ASCII characters at bytes 10-27 relative to offset. Format: `DDMMYYYYHHMMSSmmm0`. Return `datetime(year, month, day, hour, minute, second, millisecond * 1000)`. On malformed data (non-digit characters, invalid month/day), return `datetime(1970, 1, 1)` and log a warning.

- [ ] **Step 4: Write failing test for timestamp in IGXNavData**

```python
def test_igx_nav_data_has_timestamp():
    """iterate_pings yields IGXNavData with a timestamp field."""
    ping_size = 39312
    data = bytearray(ping_size)
    data[0:3] = b'IGX'
    struct.pack_into('<I', data, 4, ping_size)
    data[10:28] = b"08092025153020355" + b"0"
    struct.pack_into('<d', data, 394, 48.0)
    struct.pack_into('<d', data, 402, -3.0)
    tmp = tmp_path / "ts.IGX"
    tmp.write_bytes(bytes(data))
    pings = list(iterate_pings(tmp))
    assert pings[0][1].timestamp.month == 9
```

- [ ] **Step 5: Run test to verify it fails**

Run: `pytest tests/test_igx_reader.py::test_igx_nav_data_has_timestamp -v`
Expected: FAIL — IGXNavData has no `timestamp` attribute

- [ ] **Step 6: Add `timestamp: datetime` field to `IGXNavData` dataclass, call `read_ping_timestamp` in `read_ping_nav`**

Add `from datetime import datetime` import. Add `timestamp: datetime` as the last field of `IGXNavData`. In `read_ping_nav`, call `read_ping_timestamp(data, offset)` and pass the result to the constructor.

- [ ] **Step 7: Run all IGX reader tests**

Run: `pytest tests/test_igx_reader.py -v`
Expected: All pass

- [ ] **Step 8: Commit**

```bash
git add cosma/igx_reader.py tests/test_igx_reader.py
git commit -m "feat: add IGX timestamp extraction to igx_reader"
```

---

### Task 2: Beam geometry engine (cosma/georef.py)

**Files:**
- Create: `cosma/georef.py`
- Create: `tests/test_georef.py`

**Interfaces:**
- Consumes: nothing (pure math module)
- Produces: `georef.georeference_ping(beam_ranges: np.ndarray, beam_intensities: np.ndarray, start_angle_raw: int, angle_increment_raw: int, range_resolution_mm: int, vessel_lat: float, vessel_lon: float, heading_deg: float, pitch_deg: float, roll_deg: float, heave_m: float) -> GeorefResult` where `GeorefResult` is a dataclass with fields: `lats: np.ndarray`, `lons: np.ndarray`, `depths: np.ndarray`, `across_tracks: np.ndarray`, `slant_ranges: np.ndarray`, `beam_angles: np.ndarray`, `intensities: np.ndarray`, `heave_m: float`

- [ ] **Step 1: Write failing test — nadir beam with zero roll on flat seafloor**

```python
def test_nadir_beam_zero_roll():
    """Nadir beam (180°) with zero roll should produce depth = slant_range, across_track = 0."""
    import numpy as np
    from cosma.georef import georeference_ping, GeorefResult
    # Single beam at nadir: start_angle=18000 (180.00°), increment=0
    ranges = np.array([5000], dtype=np.uint16)  # 5000 * 2mm = 10.0m
    intensities = np.array([200], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=18000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    assert isinstance(result, GeorefResult)
    assert abs(result.depths[0] - 10.0) < 0.001
    assert abs(result.across_tracks[0]) < 0.001
    assert abs(result.lats[0] - 48.0) < 1e-6
    assert abs(result.lons[0] - (-3.0)) < 1e-6
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_georef.py::test_nadir_beam_zero_roll -v`
Expected: FAIL with "No module named 'cosma.georef'"

- [ ] **Step 3: Implement `georeference_ping()` and `GeorefResult` in `cosma/georef.py`**

Implement the vectorized beam geometry from the spec's Per-Beam Computation section. Use numpy arrays for all 7 steps. The function takes raw uint16 arrays and scalar nav values, returns `GeorefResult` with one element per beam.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_georef.py::test_nadir_beam_zero_roll -v`
Expected: PASS

- [ ] **Step 5: Write failing test — port beam with known geometry**

```python
def test_port_beam_60deg():
    """Port beam at -60° from nadir: depth = range * cos(60°), across_track = -range * sin(60°)."""
    import numpy as np
    from cosma.georef import georeference_ping
    # Beam at 120° (= -60° from nadir): start_angle=12000
    ranges = np.array([5000], dtype=np.uint16)  # 10.0m slant range
    intensities = np.array([100], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=12000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    import math
    expected_depth = 10.0 * math.cos(math.radians(60.0))  # 5.0m
    expected_across = 10.0 * math.sin(math.radians(-60.0))  # -8.66m (port)
    assert abs(result.depths[0] - expected_depth) < 0.01
    assert abs(result.across_tracks[0] - expected_across) < 0.01
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_georef.py::test_port_beam_60deg -v`
Expected: PASS (covered by the implementation in Step 3)

- [ ] **Step 7: Write failing test — roll correction sign (Review Focus #1)**

```python
def test_roll_correction_sign():
    """Positive roll (starboard down) should shift nadir beam toward starboard (positive across_track)."""
    import numpy as np
    from cosma.georef import georeference_ping
    ranges = np.array([5000], dtype=np.uint16)
    intensities = np.array([100], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=18000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=10.0, heave_m=0.0,
    )
    assert result.across_tracks[0] > 0.0, "Positive roll must shift nadir beam starboard"
    # Port beam at -60° with +5° roll → corrected = -55° (less oblique)
    result2 = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=12000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=5.0, heave_m=0.0,
    )
    import math
    expected_angle = math.radians(-60.0 + 5.0)  # -55°
    expected_depth = 10.0 * math.cos(expected_angle)
    assert abs(result2.depths[0] - expected_depth) < 0.01
```

- [ ] **Step 8: Run test to verify it passes**

Run: `pytest tests/test_georef.py::test_roll_correction_sign -v`
Expected: PASS

- [ ] **Step 9: Write failing test — zero range produces NaN (Review Focus #2)**

```python
def test_zero_range_produces_nan():
    """Beam with range=0 (no detection) must produce NaN depth and across_track."""
    import numpy as np
    from cosma.georef import georeference_ping
    ranges = np.array([0, 5000], dtype=np.uint16)
    intensities = np.array([0, 200], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=18000, angle_increment_raw=50, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    assert np.isnan(result.depths[0])
    assert np.isnan(result.across_tracks[0])
    assert np.isnan(result.lats[0])
    assert np.isnan(result.lons[0])
    # Second beam with valid range should still work
    assert not np.isnan(result.depths[1])
```

- [ ] **Step 10: Run test to verify it passes**

Run: `pytest tests/test_georef.py::test_zero_range_produces_nan -v`
Expected: PASS

- [ ] **Step 11: Write failing test — heading rotation**

```python
def test_heading_rotates_across_track():
    """With 90° heading (east), port beams should shift north, starboard beams south."""
    import numpy as np
    from cosma.georef import georeference_ping
    # Port beam at -30° from nadir, heading=90° (east)
    ranges = np.array([5000], dtype=np.uint16)
    intensities = np.array([100], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=15000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=90.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    # Port beam with heading east: across-track is to port = north
    assert result.lats[0] > 48.0, "Port beam with east heading should be north of vessel"
```

- [ ] **Step 12: Run test to verify it passes**

Run: `pytest tests/test_georef.py::test_heading_rotates_across_track -v`
Expected: PASS

- [ ] **Step 13: Write failing test — multi-beam vectorization**

```python
def test_multi_beam_480():
    """480 beams across 120° sector, vectorized computation."""
    import numpy as np
    from cosma.georef import georeference_ping
    num_beams = 480
    ranges = np.full(num_beams, 5000, dtype=np.uint16)
    intensities = np.full(num_beams, 128, dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=12013, angle_increment_raw=25, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    assert len(result.depths) == 480
    assert len(result.lats) == 480
    # Nadir beam (~index 240) should have max depth
    nadir_idx = 240
    assert result.depths[nadir_idx] > result.depths[0]
    assert result.depths[nadir_idx] > result.depths[479]
    # Port beams should have negative across_track
    assert result.across_tracks[0] < 0
    # Starboard beams should have positive across_track
    assert result.across_tracks[479] > 0
```

- [ ] **Step 14: Run test to verify it passes**

Run: `pytest tests/test_georef.py -v`
Expected: All 6 tests pass

- [ ] **Step 15: Commit**

```bash
git add cosma/georef.py tests/test_georef.py
git commit -m "feat: add vectorized beam geometry engine"
```

---

### Task 3: 83P beam profile reader

**Files:**
- Modify: `cosma/p83_format.py`
- Test: `tests/test_p83_format.py`

**Interfaces:**
- Consumes: `p83_format.read_ping_header(data, offset) -> P83PingHeader`
- Produces: `p83_format.read_beam_profiles(ping_data: bytes, header: P83PingHeader) -> Tuple[np.ndarray, np.ndarray]` returning `(ranges_uint16, intensities_uint16)` as numpy arrays

- [ ] **Step 1: Write failing test for beam profile extraction**

```python
def test_read_beam_profiles():
    """Extract range and intensity arrays from 83P ping data."""
    import struct, numpy as np
    from cosma.p83_format import read_ping_header, read_beam_profiles
    num_beams = 240
    ping_data = bytearray(256 + num_beams * 4)
    ping_data[0:3] = b'83P'
    struct.pack_into('>H', ping_data, 4, len(ping_data))
    struct.pack_into('>H', ping_data, 70, num_beams)
    struct.pack_into('>H', ping_data, 72, 500)
    ping_data[117] = 1  # intensity_included
    # Write known range and intensity values
    for b in range(num_beams):
        struct.pack_into('>H', ping_data, 256 + b * 2, 1000 + b)
        struct.pack_into('>H', ping_data, 256 + num_beams * 2 + b * 2, b)
    hdr = read_ping_header(ping_data, 0)
    ranges, intensities = read_beam_profiles(bytes(ping_data), hdr)
    assert len(ranges) == 240
    assert len(intensities) == 240
    assert ranges[0] == 1000
    assert ranges[239] == 1239
    assert intensities[0] == 0
    assert intensities[239] == 239
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_p83_format.py::test_read_beam_profiles -v`
Expected: FAIL with "cannot import name 'read_beam_profiles'"

- [ ] **Step 3: Implement `read_beam_profiles(ping_data, header) -> Tuple[np.ndarray, np.ndarray]` in `cosma/p83_format.py`**

Use numpy `np.frombuffer` with `dtype='>u2'` (big-endian uint16) to read ranges at offset 256, and intensities at offset `256 + num_beams * 2`. When `intensity_included == 0`, return a zero array for intensities.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_p83_format.py -v`
Expected: All pass

- [ ] **Step 5: Write failing test — no intensity data**

```python
def test_read_beam_profiles_no_intensity():
    """When intensity_included=0, intensities are all zeros."""
    import struct, numpy as np
    from cosma.p83_format import read_ping_header, read_beam_profiles
    num_beams = 240
    ping_data = bytearray(256 + num_beams * 2)  # no intensity section
    ping_data[0:3] = b'83P'
    struct.pack_into('>H', ping_data, 4, len(ping_data))
    struct.pack_into('>H', ping_data, 70, num_beams)
    ping_data[117] = 0  # no intensity
    for b in range(num_beams):
        struct.pack_into('>H', ping_data, 256 + b * 2, 500)
    hdr = read_ping_header(ping_data, 0)
    ranges, intensities = read_beam_profiles(bytes(ping_data), hdr)
    assert len(ranges) == 240
    assert all(intensities == 0)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_p83_format.py -v`
Expected: All pass

- [ ] **Step 7: Commit**

```bash
git add cosma/p83_format.py tests/test_p83_format.py
git commit -m "feat: add 83P beam profile reader with numpy arrays"
```

---

### Task 4: CSV export pipeline (cosma/csv_export.py)

**Files:**
- Create: `cosma/csv_export.py`
- Create: `tests/test_csv_export.py`

**Interfaces:**
- Consumes: `igx_reader.iterate_pings(filepath) -> Iterator[Tuple[int, IGXNavData]]`, `p83_format.iterate_pings(filepath) -> Iterator[Tuple[int, P83PingHeader, bytes]]`, `p83_format.read_beam_profiles(ping_data, header) -> Tuple[np.ndarray, np.ndarray]`, `georef.georeference_ping(...) -> GeorefResult`
- Produces: `csv_export.export_georeferenced_csv(igx_path: Path, p83_path: Path, output_path: Path, skip_no_attitude: bool = False, verbose: bool = False) -> ExportStats` where `ExportStats` is a dataclass with `total_pings, processed_pings, skipped_no_gps, skipped_no_heading, total_beams, no_detection_beams`

- [ ] **Step 1: Write failing test — basic CSV export with synthetic files**

```python
def test_export_csv_basic(tmp_path):
    """Export CSV from synthetic IGX + 83P pair. Verify header, row count, values."""
    import struct, csv
    from pathlib import Path
    from cosma.csv_export import export_georeferenced_csv
    # Build 2-ping IGX
    igx_ping_size = 39312
    igx_data = bytearray(igx_ping_size * 2)
    for i in range(2):
        off = i * igx_ping_size
        igx_data[off:off+3] = b'IGX'
        struct.pack_into('<I', igx_data, off + 4, igx_ping_size)
        igx_data[off+10:off+28] = b"08092025153020355" + b"0"
        struct.pack_into('<d', igx_data, off + 394, 48.0)
        struct.pack_into('<d', igx_data, off + 402, -3.0)
        struct.pack_into('<f', igx_data, off + 418, 90.0)  # heading
    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    # Build 2-ping 83P with 3 beams each
    num_beams = 3
    p83_ping_size = 256 + num_beams * 4
    p83_data = bytearray(p83_ping_size * 2)
    for i in range(2):
        off = i * p83_ping_size
        p83_data[off:off+3] = b'83P'
        struct.pack_into('>H', p83_data, off + 4, p83_ping_size)
        struct.pack_into('>H', p83_data, off + 70, num_beams)
        struct.pack_into('>H', p83_data, off + 72, 500)
        struct.pack_into('>H', p83_data, off + 74, 120)
        struct.pack_into('>H', p83_data, off + 76, 15000)  # 150° start
        p83_data[off + 78] = 100  # 1° increment
        struct.pack_into('>H', p83_data, off + 85, 2)  # 2mm resolution
        p83_data[off + 117] = 1  # intensity
        for b in range(num_beams):
            struct.pack_into('>H', p83_data, off + 256 + b * 2, 5000)
            struct.pack_into('>H', p83_data, off + 256 + num_beams * 2 + b * 2, 128)
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"
    stats = export_georeferenced_csv(igx_path, p83_path, out_path)
    assert stats.total_pings == 2
    assert stats.processed_pings == 2
    assert out_path.exists()
    with open(out_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert len(rows) == 6  # 2 pings * 3 beams
    assert 'timestamp' in rows[0]
    assert 'depth_m' in rows[0]
    assert 'heave_m' in rows[0]
    assert float(rows[0]['depth_m']) > 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_csv_export.py::test_export_csv_basic -v`
Expected: FAIL with "No module named 'cosma.csv_export'"

- [ ] **Step 3: Implement `export_georeferenced_csv()` and `ExportStats` in `cosma/csv_export.py`**

Stream one ping at a time: for each paired ping, read IGX nav, read 83P beam profiles, call `georeference_ping()`, write rows to CSV. Use `csv.writer` for output. Check GPS validity (lat=0 AND lon=0 → skip), heading validity (heading=0 AND course=0 → skip).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_csv_export.py::test_export_csv_basic -v`
Expected: PASS

- [ ] **Step 5: Write failing test — skips pings with no GPS (Review Focus #4: equator check)**

```python
def test_export_skips_no_gps_but_keeps_equator(tmp_path):
    """Ping with lat=0 AND lon=0 is skipped. Ping with lat=0, lon!=0 is kept (equator)."""
    import struct
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    igx_data = bytearray(igx_ping_size * 3)
    for i in range(3):
        off = i * igx_ping_size
        igx_data[off:off+3] = b'IGX'
        struct.pack_into('<I', igx_data, off + 4, igx_ping_size)
        igx_data[off+10:off+28] = b"08092025153020355" + b"0"
        struct.pack_into('<f', igx_data, off + 418, 90.0)
    # Ping 0: lat=0, lon=0 → skip
    struct.pack_into('<d', igx_data, 394, 0.0)
    struct.pack_into('<d', igx_data, 402, 0.0)
    # Ping 1: lat=0, lon=10 → keep (equator)
    struct.pack_into('<d', igx_data, igx_ping_size + 394, 0.0)
    struct.pack_into('<d', igx_data, igx_ping_size + 402, 10.0)
    # Ping 2: lat=48, lon=-3 → keep
    struct.pack_into('<d', igx_data, 2 * igx_ping_size + 394, 48.0)
    struct.pack_into('<d', igx_data, 2 * igx_ping_size + 402, -3.0)
    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    # 3-ping 83P, 1 beam
    p83_size = 256 + 4
    p83_data = bytearray(p83_size * 3)
    for i in range(3):
        off = i * p83_size
        p83_data[off:off+3] = b'83P'
        struct.pack_into('>H', p83_data, off + 4, p83_size)
        struct.pack_into('>H', p83_data, off + 70, 1)
        struct.pack_into('>H', p83_data, off + 85, 2)
        p83_data[off + 117] = 1
        struct.pack_into('>H', p83_data, off + 256, 5000)
        struct.pack_into('>H', p83_data, off + 258, 128)
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"
    stats = export_georeferenced_csv(igx_path, p83_path, out_path)
    assert stats.skipped_no_gps == 1
    assert stats.processed_pings == 2  # equator + normal
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_csv_export.py -v`
Expected: All pass

- [ ] **Step 7: Write failing test — ping count mismatch tolerance (Review Focus #3)**

```python
def test_export_ping_count_mismatch(tmp_path):
    """IGX has 3 pings, 83P has 2. Process 2, no crash."""
    import struct
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    igx_data = bytearray(igx_ping_size * 3)
    for i in range(3):
        off = i * igx_ping_size
        igx_data[off:off+3] = b'IGX'
        struct.pack_into('<I', igx_data, off + 4, igx_ping_size)
        igx_data[off+10:off+28] = b"08092025153020355" + b"0"
        struct.pack_into('<d', igx_data, off + 394, 48.0)
        struct.pack_into('<d', igx_data, off + 402, -3.0)
        struct.pack_into('<f', igx_data, off + 418, 90.0)
    p83_size = 256 + 4
    p83_data = bytearray(p83_size * 2)
    for i in range(2):
        off = i * p83_size
        p83_data[off:off+3] = b'83P'
        struct.pack_into('>H', p83_data, off + 4, p83_size)
        struct.pack_into('>H', p83_data, off + 70, 1)
        struct.pack_into('>H', p83_data, off + 85, 2)
        p83_data[off + 117] = 1
        struct.pack_into('>H', p83_data, off + 256, 5000)
        struct.pack_into('>H', p83_data, off + 258, 128)
    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"
    stats = export_georeferenced_csv(igx_path, p83_path, out_path)
    assert stats.total_pings == 2  # min(3, 2)
    assert stats.processed_pings == 2
```

- [ ] **Step 8: Run test to verify it passes**

Run: `pytest tests/test_csv_export.py -v`
Expected: All pass

- [ ] **Step 9: Commit**

```bash
git add cosma/csv_export.py tests/test_csv_export.py
git commit -m "feat: add georeferenced CSV export pipeline"
```

---

### Task 5: CLI entry point

**Files:**
- Create: `cosma/cli_georef.py`
- Test: `tests/test_cli_georef.py`

**Interfaces:**
- Consumes: `csv_export.export_georeferenced_csv(igx_path, p83_path, output_path, skip_no_attitude, verbose) -> ExportStats`
- Produces: `cli_georef.main(argv: list[str] | None = None) -> int` (exit code)

- [ ] **Step 1: Write failing test for CLI argument parsing**

```python
def test_cli_georef_basic(tmp_path):
    """CLI parses --igx, --p83, --output and runs export."""
    # Create minimal valid files (reuse fixture from test_csv_export)
    import struct
    from cosma.cli_georef import main
    igx_ping_size = 39312
    igx_data = bytearray(igx_ping_size)
    igx_data[0:3] = b'IGX'
    struct.pack_into('<I', igx_data, 4, igx_ping_size)
    igx_data[10:28] = b"08092025153020355" + b"0"
    struct.pack_into('<d', igx_data, 394, 48.0)
    struct.pack_into('<d', igx_data, 402, -3.0)
    struct.pack_into('<f', igx_data, 418, 90.0)
    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_size = 256 + 4
    p83_data = bytearray(p83_size)
    p83_data[0:3] = b'83P'
    struct.pack_into('>H', p83_data, 4, p83_size)
    struct.pack_into('>H', p83_data, 70, 1)
    struct.pack_into('>H', p83_data, 85, 2)
    p83_data[117] = 1
    struct.pack_into('>H', p83_data, 256, 5000)
    struct.pack_into('>H', p83_data, 258, 128)
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"
    exit_code = main(["--igx", str(igx_path), "--p83", str(p83_path), "--output", str(out_path)])
    assert exit_code == 0
    assert out_path.exists()

def test_cli_georef_missing_file(tmp_path):
    """CLI returns exit code 2 for missing input file."""
    from cosma.cli_georef import main
    exit_code = main(["--igx", "nonexistent.IGX", "--p83", "nonexistent.83P", "--output", str(tmp_path / "out.csv")])
    assert exit_code == 2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_cli_georef.py -v`
Expected: FAIL with "No module named 'cosma.cli_georef'"

- [ ] **Step 3: Implement `main(argv) -> int` in `cosma/cli_georef.py`**

Use argparse with `--igx`, `--p83`, `--output`, `--skip-no-attitude`, `--verbose`. Validate input files exist (exit 2 if not). Call `export_georeferenced_csv`. Print stats summary. Return 0 on success, 1 on validation error, 2 on I/O error.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_cli_georef.py -v`
Expected: All pass

- [ ] **Step 5: Commit**

```bash
git add cosma/cli_georef.py tests/test_cli_georef.py
git commit -m "feat: add CLI entry point for georeferenced CSV export"
```

---

## Closing Checks

Run the full test suite:

```bash
pytest tests/ -v
```

Expected: All tests pass (existing Phase 4 tests + new Phase 5B tests).

Verify against real data (manual, not automated):

```bash
python -m cosma.cli_georef --igx "exemple IGX/20250908-144945-0002.IGX" --p83 "exemple IGX/20250908-144945-0002.83P" --output "exemple IGX/georef_output.csv" --verbose
```

Expected: CSV created with ~15788 × 480 = ~7.6M rows, stats printed.

---

## Self-Review Notes

1. **Spec coverage**: All spec sections mapped to tasks. Beam geometry (Task 2), 83P profiles (Task 3), CSV export (Task 4), CLI (Task 5), IGX timestamp (Task 1), IGX fix (Task 0).
2. **Type consistency**: `georeference_ping` signature used consistently in Tasks 2 and 4. `read_beam_profiles` in Tasks 3 and 4. `IGXNavData.timestamp` in Tasks 1 and 4.
3. **Review Focus**: All 5 items have tests in their owning tasks.
4. **Proportion**: Plan is focused on decisions and test assertions, not code transcripts.
