# Phase 1: Navigation Integration Fixes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the bugs that prevent usable GPS/heading/pitch/roll in recorded IGX files, while preserving the working sonar acquisition path.

**Architecture:** Rewrite `pymavlink_data.py` to use a single-pass message reader that dispatches by type instead of sequential `recv_match` calls that starve each other. Fix the IGX header writer in `DeltaT_Xi_StoreData_pymavlink.py` to populate legacy PRH, set correct status flags, fix the month timestamp, convert speed to knots, separate heading from course, and add per-field validity tracking. Remove the custom external sensor format. Capture a golden-bytes baseline from the current writer before making changes. All fixes are validated by unit tests that parse binary IGX headers.

**Tech Stack:** Python 3.10, `struct` for binary format, `pymavlink` for MAVLink, `pytest` for tests.

**Spec:** `docs/TECHNICAL_AUDIT.md`

## Global Constraints

- Never destroy the existing working sonar acquisition (IMXD/IMXU TCP path)
- Never fabricate navigation values — if data is unavailable, leave fields at 0.0 and do NOT set the corresponding status flags
- Never silently replace missing GPS or IMU data with zero and claim it valid
- Preserve raw sonar data and original timestamps
- The `DeltaTXiStoreData` class's public interface (`__init__`, `run`, `write_ping_to_file`) must remain backward-compatible
- The `PymavlinkDataCollector` public interface (`get_gps_data`, `get_attitude_data`, `get_combined_data`) must remain backward-compatible in return-dict keys
- Speed conversion factor: 1 m/s = 1.94384 knots
- Legacy PRH encoding: `value_degrees * 65536 / 360.0`, with `+ 65536` for negative values, stored as uint16 little-endian
- Legacy sensor type for active PRH: 4 (TSS1)
- GLOBAL_POSITION_INT.hdg = 65535 (0xFFFF) means heading unknown — treat as unavailable, never encode 655.35°
- HDT bit (Status Byte 3 bit 3) must only be set for a true heading source (GLOBAL_POSITION_INT.hdg != 65535), never for GPS_RAW_INT.cog
- GPS, heading, and attitude each need independent timestamps and staleness checks
- Month encoding must use `datetime.month` directly (integer), not locale-dependent strftime('%b')

## Review Focus

1. **GPS coordinates at exactly 0.0**: The GPS-valid check `lat != 0.0 or lon != 0.0` could pass for a vessel at the null island; the status bit should require an actual fix quality check, but that is out of scope — the current check is preserved, and a test confirms the status bit is NOT set when both lat and lon are 0.0.
2. **Negative pitch/roll in legacy encoding**: Values like -5.0° must encode correctly via the `+ 65536` path; a rounding error could wrap to 360° instead.
3. **Heading unknown (hdg=65535)**: GLOBAL_POSITION_INT.hdg=65535 means unknown. Must NOT encode as 655.35°. Must NOT set HDT bit. Test covers this case.
4. **GPS_RAW_INT fallback must NOT set HDT**: When only GPS_RAW_INT is available, `cog` goes to course but NOT to heading, and HDT bit is NOT set. The GPS_RAW_INT path has no independent heading.
5. **Large data age after radio link loss**: GPS and attitude must each have their own staleness check. Test that GPS bit is cleared when gps_age > 5.0 seconds, and PRH/HDT bits cleared when attitude_age > 2.0 seconds.

---

### Task 0: Repository setup — git init, venv, pytest, golden-bytes baseline

**Files:**
- Create: `tests/__init__.py`
- Create: `tests/conftest.py`
- Create: `tests/test_golden_bytes.py`

**Interfaces:**
- Produces: A git repository with baseline commit, a venv with pymavlink and pytest, and a golden-bytes reference capturing the current writer's output at known offsets

- [ ] **Step 1: Initialize git repository and make baseline commit**

```bash
git init
git add -A
git commit -m "baseline: existing COSMA DeltaT-Xi codebase before Phase 1 fixes"
```

- [ ] **Step 2: Create venv and install dependencies**

```bash
python -m venv venv
venv\Scripts\activate
pip install pymavlink pytest
```

- [ ] **Step 3: Create `tests/__init__.py` (empty) and `tests/conftest.py`**

`conftest.py` adds the project root to `sys.path`.

- [ ] **Step 4: Write `tests/test_golden_bytes.py` — capture a reference ping header from the current writer**

Call the existing `write_ping_to_file()` with a fixed clock and known GPS/attitude data (all zeros — the current default). Capture the full 2048-byte header. Assert byte-identity against a saved golden reference at all offsets OUTSIDE the ones this plan changes (bytes 10-27 timestamp, 65 status byte 3, 394-454 navigation fields). This guarantees the unchanged parts of the header remain identical after Phase 1 edits.

```python
def test_header_unchanged_bytes_match_golden():
    """Bytes outside the fix zone must not change."""
    header = build_header_with_current_code()
    golden = load_golden_reference()
    CHANGED_RANGES = [(10, 28), (65, 66), (394, 455)]
    for i in range(2048):
        if any(start <= i < end for start, end in CHANGED_RANGES):
            continue
        assert header[i] == golden[i], f"Byte {i} differs: {header[i]} != {golden[i]}"
```

- [ ] **Step 5: Run test to capture and save the golden reference**

Run: `pytest tests/test_golden_bytes.py -v`
Expected: PASS (first run saves the golden reference, subsequent runs compare against it)

- [ ] **Step 6: Commit**

```bash
git add tests/ requirements.txt
git commit -m "test: add golden-bytes baseline for IGX header regression detection"
```

---

### Task 1: Fix pymavlink message collection (single-pass reader)

**Files:**
- Modify: `pymavlink_data.py`
- Create: `tests/test_pymavlink_data.py`

**Interfaces:**
- Produces: `PymavlinkDataCollector` with same public API, plus:
  - `get_gps_data()` returns dict with keys: `lat, lon, alt, heading, heading_valid, speed, course, timestamp`
  - `get_attitude_data()` returns dict with keys: `roll, pitch, yaw, timestamp`
  - `get_combined_data()` returns dict with keys: `gps, attitude, gps_age, attitude_age`
  - New key `heading_valid` (bool): `True` only when heading comes from GLOBAL_POSITION_INT.hdg and hdg != 65535

- [ ] **Step 1: Create `tests/test_pymavlink_data.py` with MockMavConnection**

Write a `MockMavConnection` class. Its `recv_match(type=None, blocking=False, timeout=...)` pops from a list; with `type=<name>` it filters. Each message is a `SimpleNamespace` with a `get_type()` method returning the message name.

```python
def test_attitude_data_is_collected():
    """The old code starved ATTITUDE reads. After the fix, attitude must update."""
    msgs = interleave([
        make_global_position_int(lat=450416740, lon=23274120, hdg=14200),
        make_attitude(roll=0.1, pitch=-0.05, yaw=2.4),
    ] * 5)
    collector = make_collector(msgs)
    collector._collect_all_data()
    attitude = collector.get_attitude_data()
    assert attitude['pitch'] != 0.0
    assert attitude['roll'] != 0.0
```

- [ ] **Step 2: Write test for heading_valid flag**

```python
def test_heading_valid_true_when_hdg_known():
    collector = make_collector([make_global_position_int(hdg=14200)])
    collector._collect_all_data()
    gps = collector.get_gps_data()
    assert gps['heading'] == pytest.approx(142.0)
    assert gps['heading_valid'] is True

def test_heading_valid_false_when_hdg_unknown():
    """hdg=65535 means unknown — heading must be 0.0, heading_valid must be False."""
    collector = make_collector([make_global_position_int(hdg=65535)])
    collector._collect_all_data()
    gps = collector.get_gps_data()
    assert gps['heading'] == 0.0
    assert gps['heading_valid'] is False

def test_gps_raw_int_heading_not_valid():
    """GPS_RAW_INT provides COG not heading — heading_valid must be False."""
    collector = make_collector([make_gps_raw_int(cog=18000)])
    collector._collect_all_data()
    gps = collector.get_gps_data()
    assert gps['course'] == pytest.approx(180.0)
    assert gps['heading_valid'] is False
```

- [ ] **Step 3: Write test for course separation from heading**

```python
def test_course_independent_of_heading():
    """GLOBAL_POSITION_INT does not provide COG. course defaults to 0.0."""
    collector = make_collector([make_global_position_int(hdg=14200)])
    collector._collect_all_data()
    gps = collector.get_gps_data()
    assert gps['heading'] == pytest.approx(142.0)
    assert gps['course'] == 0.0, "No COG from GLOBAL_POSITION_INT — course must be 0.0"

def test_gps_raw_int_cog_used_for_course():
    """GPS_RAW_INT.cog → course."""
    collector = make_collector([make_gps_raw_int(cog=18000)])
    collector._collect_all_data()
    gps = collector.get_gps_data()
    assert gps['course'] == pytest.approx(180.0)
```

- [ ] **Step 4: Run tests to verify they fail on the old code**

Run: `pytest tests/test_pymavlink_data.py -v`
Expected: FAIL

- [ ] **Step 5: Rewrite `_collection_loop` in `pymavlink_data.py` to use single-pass message dispatch**

Replace `is_connected()` drain with a timestamp-based heartbeat tracker. `is_connected()` returns `self.connected and (time.time() - self._last_heartbeat_time < 5.0)` — no `recv_match`.

Replace `_collect_gps_data()` + `_collect_attitude_data()` with `_collect_all_data()`:
- Call `self.mav.recv_match(type=None, blocking=False, timeout=0.05)` in a loop until `None`
- Dispatch by `get_type()`:
  - `HEARTBEAT` → `self._last_heartbeat_time = time.time()`
  - `GLOBAL_POSITION_INT` → extract lat, lon, alt, speed from vx/vy. heading = `hdg / 100` if `hdg != 65535` else `0.0`. `heading_valid = (hdg != 65535)`. `course = 0.0` (GLOBAL_POSITION_INT has no COG field).
  - `GPS_RAW_INT` → update GPS only if no GLOBAL_POSITION_INT this cycle. course = `cog / 100`. heading = 0.0, `heading_valid = False`.
  - `ATTITUDE` → extract roll, pitch, yaw in degrees via `math.degrees()`. Prefer ATTITUDE over AHRS2 (AHRS2 is secondary estimator in ArduPilot).

Each source writes to its own timestamped cache dict under `self._data_lock`.

- [ ] **Step 6: Fix `update_gps_imu_data()` in `DeltaT_Xi_StoreData_pymavlink.py`**

Remove line 419: `self.current_gps_data['course'] = gps_data['heading']`. The course already comes correctly from the collector.

Add explicit timestamp propagation:
```python
if gps_data:
    self.current_gps_data.update(gps_data)
    self.current_gps_data['gps_timestamp'] = gps_data.get('timestamp', 0.0)
if attitude_data:
    self.current_gps_data['pitch'] = attitude_data.get('pitch', 0.0)
    self.current_gps_data['roll'] = attitude_data.get('roll', 0.0)
    self.current_gps_data['yaw'] = attitude_data.get('yaw', 0.0)
    self.current_gps_data['attitude_timestamp'] = attitude_data.get('timestamp', 0.0)
```

Do NOT blindly `self.current_gps_data.update(attitude_data)` as that overwrites the GPS `timestamp` key.

- [ ] **Step 7: Run all tests, verify they pass**

Run: `pytest tests/test_pymavlink_data.py -v`
Expected: all PASS

- [ ] **Step 8: Commit**

```bash
git add pymavlink_data.py DeltaT_Xi_StoreData_pymavlink.py tests/test_pymavlink_data.py
git commit -m "fix: rewrite MAVLink collection to single-pass dispatch

The old code called recv_match per message type sequentially.
is_connected() drained the buffer with a 0.1s HEARTBEAT check,
starving both GPS and ATTITUDE reads (only 1 GPS update in 347
pings). Now reads all available messages in one pass and dispatches
by type. heading_valid flag distinguishes true heading from COG.
Course no longer copied from heading."
```

---

### Task 2: Fix IGX header — month, speed, Status Byte 3, legacy PRH

**Files:**
- Modify: `DeltaT_Xi_StoreData_pymavlink.py`
- Create: `tests/test_igx_header.py`

**Interfaces:**
- Consumes: `PymavlinkDataCollector.get_combined_data()` from Task 1 (with `heading_valid` key)
- Produces: Correctly formatted IGX ping headers with working status flags and legacy PRH

- [ ] **Step 1: Write `tests/test_igx_header.py` — month encoding test**

Create a helper `build_test_header(now, lat, lon, heading, heading_valid, pitch, roll, speed_ms, course, gps_age, attitude_age)` that calls the header-building code path with injected values. The function patches the clock and GPS/attitude data, calls `write_ping_to_file()` into a BytesIO, and returns the first 2048 bytes.

```python
def test_month_encoded_correctly_for_august():
    header = build_test_header(now=datetime(2025, 8, 11, 17, 40, 22))
    month_chars = chr(header[12]) + chr(header[13])
    assert month_chars == "08"

def test_month_encoded_correctly_for_december():
    header = build_test_header(now=datetime(2025, 12, 1, 0, 0, 0))
    month_chars = chr(header[12]) + chr(header[13])
    assert month_chars == "12"
```

- [ ] **Step 2: Write test for speed conversion to knots**

```python
def test_speed_converted_to_knots():
    header = build_test_header(speed_ms=2.0)
    speed_knots = struct.unpack_from('<f', header, 410)[0]
    assert speed_knots == pytest.approx(2.0 * 1.94384, abs=0.001)
```

- [ ] **Step 3: Write tests for Status Byte 3 — GPS, PRH, HDT with independent validity**

```python
def test_sb3_all_valid():
    header = build_test_header(
        lat=45.0, lon=2.3, heading=142.0, heading_valid=True,
        pitch=-1.5, roll=0.8, gps_age=0.5, attitude_age=0.5
    )
    sb3 = header[65]
    assert sb3 & 0x01, "GPS bit set"
    assert sb3 & 0x02, "PRH bit set"
    assert sb3 & 0x08, "HDT bit set"

def test_sb3_gps_cleared_when_stale():
    header = build_test_header(
        lat=45.0, lon=2.3, heading=142.0, heading_valid=True,
        gps_age=10.0, attitude_age=0.5
    )
    sb3 = header[65]
    assert not (sb3 & 0x01), "GPS bit NOT set when gps_age > 5s"

def test_sb3_prh_cleared_when_attitude_stale():
    header = build_test_header(
        lat=45.0, lon=2.3, heading=142.0, heading_valid=True,
        pitch=-1.5, roll=0.8, gps_age=0.5, attitude_age=5.0
    )
    sb3 = header[65]
    assert sb3 & 0x01, "GPS bit still set"
    assert not (sb3 & 0x02), "PRH NOT set when attitude stale"
    assert not (sb3 & 0x08), "HDT NOT set when attitude stale"

def test_sb3_hdt_not_set_for_cog_only():
    """heading_valid=False means heading comes from COG, not a true heading sensor."""
    header = build_test_header(
        lat=45.0, lon=2.3, heading=0.0, heading_valid=False,
        pitch=-1.5, roll=0.8, gps_age=0.5, attitude_age=0.5
    )
    sb3 = header[65]
    assert sb3 & 0x01, "GPS bit set"
    assert sb3 & 0x02, "PRH bit set (pitch/roll are valid)"
    assert not (sb3 & 0x08), "HDT NOT set — no true heading"

def test_sb3_gps_not_set_at_null_island():
    header = build_test_header(lat=0.0, lon=0.0)
    assert not (header[65] & 0x01)
```

- [ ] **Step 4: Write tests for legacy PRH encoding**

```python
def test_legacy_prh_positive_heading():
    header = build_test_header(heading=142.0, heading_valid=True, attitude_age=0.5)
    assert header[446] == 4  # TSS1
    heading_raw = struct.unpack_from('<H', header, 451)[0]
    expected = int(142.0 * 65536 / 360.0)
    assert heading_raw == expected

def test_legacy_prh_negative_pitch():
    header = build_test_header(pitch=-5.0, roll=3.0, heading=90.0, heading_valid=True, attitude_age=0.5)
    pitch_raw = struct.unpack_from('<H', header, 447)[0]
    expected = int(-5.0 * 65536 / 360.0 + 65536)
    assert pitch_raw == expected

def test_legacy_prh_zeros_when_no_attitude():
    header = build_test_header(attitude_age=0.0)
    assert header[446] == 0, "sensor type must be 0 when no attitude"
```

- [ ] **Step 5: Run tests to verify they all fail**

Run: `pytest tests/test_igx_header.py -v`
Expected: FAIL

- [ ] **Step 6: Fix month encoding — use `datetime.month` directly**

Replace the `strftime` → `month_map` chain (lines 550-558) with:
```python
now = datetime.now()
month_num = now.month
month_str_formatted = f"{month_num:02d}"
```
This eliminates the locale dependency entirely. Update `get_date_time()` to store the datetime object for reuse.

- [ ] **Step 7: Fix speed — convert m/s to knots at byte 410**

```python
struct.pack_into('<f', pbBuf, 410, self.current_gps_data['speed'] * 1.94384)
```

- [ ] **Step 8: Fix Status Byte 3 — GPS, PRH, HDT with independent validity**

Replace lines 596-602:
```python
sb3 = 0x00
gps_age = self.current_gps_data.get('gps_age', float('inf'))
attitude_age = self.current_gps_data.get('attitude_age', float('inf'))
heading_valid = self.current_gps_data.get('heading_valid', False)

gps_valid = (
    (self.current_gps_data['lat'] != 0.0 or self.current_gps_data['lon'] != 0.0)
    and gps_age < 5.0
)
attitude_fresh = (
    self.current_gps_data.get('attitude_timestamp', 0.0) > 0.0
    and attitude_age < 2.0
)

if gps_valid:
    sb3 |= 0x01
if attitude_fresh:
    sb3 |= 0x02  # PRH
if attitude_fresh and heading_valid:
    sb3 |= 0x08  # HDT — only for true heading, never COG
pbBuf[65] = sb3
```

- [ ] **Step 9: Add legacy PRH encoding at bytes 446-454**

After the Z-Offset write (byte 442), before the raw sonar data copy:
```python
if sb3 & 0x02:
    pitch = self.current_gps_data['pitch']
    roll = self.current_gps_data['roll']
    heading = self.current_gps_data['heading']
    pbBuf[446] = 4  # TSS1
    for field_val, offset in [(pitch, 447), (roll, 449), (heading, 451)]:
        if field_val < 0.0:
            raw = int(field_val * 65536 / 360.0 + 65536)
        else:
            raw = int(field_val * 65536 / 360.0)
        struct.pack_into('<H', pbBuf, offset, raw & 0xFFFF)
    pbBuf[453] = 0
    pbBuf[454] = 0
```

- [ ] **Step 10: Run all tests, verify they pass**

Run: `pytest tests/test_igx_header.py tests/test_golden_bytes.py -v`
Expected: all PASS

- [ ] **Step 11: Commit**

```bash
git add DeltaT_Xi_StoreData_pymavlink.py tests/test_igx_header.py
git commit -m "fix: correct IGX header month, speed, status flags, and legacy PRH

Month: use datetime.month directly, eliminating locale-dependent strftime.
Speed: multiply by 1.94384 to convert m/s to knots (IGX spec unit).
Status Byte 3: GPS bit gated by age < 5s; PRH bit by attitude age < 2s;
HDT bit only when heading_valid (true heading, not COG).
Legacy PRH: encode heading/pitch/roll at bytes 446-454 per C reference."
```

---

### Task 3: Remove custom external sensor format and clean up

**Files:**
- Modify: `DeltaT_Xi_StoreData_pymavlink.py`
- Modify: `tests/test_igx_header.py` (add external sensor assertion)

**Interfaces:**
- Consumes: Header-building logic from Task 2
- Produces: IGX files with `external_sensor_length = 0` and correct `nBytes` total

- [ ] **Step 1: Add test for zero external sensor length**

In `tests/test_igx_header.py`:
```python
def test_no_external_sensor_data():
    header = build_test_header(heading=142.0, heading_valid=True)
    ext_len = struct.unpack_from('<I', header, 107)[0]
    assert ext_len == 0
```

- [ ] **Step 2: Run test**

Run: `pytest tests/test_igx_header.py::test_no_external_sensor_data -v`

- [ ] **Step 3: Remove `create_external_sensor_data()` method**

Delete the method (lines 432-483). Set `num_external_sensor_bytes = 0` and `external_sensor_data = b''` in `write_ping_to_file()`.

- [ ] **Step 4: Run full test suite**

Run: `pytest tests/ -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add DeltaT_Xi_StoreData_pymavlink.py tests/test_igx_header.py
git commit -m "fix: remove non-standard MAVL external sensor format

Navigation data is now carried solely in the standard header fields
(bytes 394-454) with correct status flags and legacy PRH encoding."
```

---

### Task 4: End-to-end validation and version bump

**Files:**
- Modify: `DeltaT_Xi_StoreData_pymavlink.py` (version bump)
- Create: `tests/test_igx_round_trip.py`

**Interfaces:**
- Consumes: All fixes from Tasks 0-3
- Produces: A round-trip test and a patched reference file for Imagenex software validation

- [ ] **Step 1: Write round-trip test**

Build a complete ping buffer (2048 header + 1024 device list + 36240 dummy sonar data), write to a temp file, parse back with struct, assert all navigation fields.

```python
def test_igx_round_trip_navigation():
    header = build_test_header(
        lat=45.04167, lon=2.32741, heading=142.0, heading_valid=True,
        pitch=-1.5, roll=0.8, speed_ms=2.0, course=180.0,
        gps_age=0.5, attitude_age=0.5,
        now=datetime(2025, 8, 11, 17, 40, 22)
    )
    assert struct.unpack_from('<d', header, 394)[0] == pytest.approx(45.04167)
    assert struct.unpack_from('<d', header, 402)[0] == pytest.approx(2.32741)
    assert struct.unpack_from('<f', header, 418)[0] == pytest.approx(142.0)
    assert struct.unpack_from('<f', header, 422)[0] == pytest.approx(-1.5)
    assert struct.unpack_from('<f', header, 426)[0] == pytest.approx(0.8)
    assert struct.unpack_from('<f', header, 410)[0] == pytest.approx(2.0 * 1.94384, abs=0.01)
    sb3 = header[65]
    assert sb3 == 0x0B  # GPS | PRH | HDT
    assert header[446] == 4  # TSS1
    month = chr(header[12]) + chr(header[13])
    assert month == "08"
```

- [ ] **Step 2: Write a script to produce a patched reference file for Imagenex software validation**

Create `tools/patch_reference_igx.py`. It reads the existing reference file `exemple IGX/20250811-174022-0001.IGX`, patches each ping's header to set:
- Status Byte 3 with bits 0, 1, 3 set
- Legacy PRH at bytes 446-454 with the existing heading value and zeros for pitch/roll
- Correct month encoding
Writes output to `exemple IGX/20250811-174022-0001_PATCHED.IGX`. This file is for the user to open in Imagenex Windows software to verify the format is accepted.

- [ ] **Step 3: Run round-trip test**

Run: `pytest tests/test_igx_round_trip.py -v`
Expected: PASS

- [ ] **Step 4: Bump VERSIONINFO**

```python
VERSIONINFO = "Xi_StoreData v1.03 Python (pymavlink GPS/IMU Integration)"
```

- [ ] **Step 5: Run full test suite including golden-bytes regression**

Run: `pytest tests/ -v`
Expected: all PASS

- [ ] **Step 6: Run the patch script and confirm the patched file exists**

Run: `python tools/patch_reference_igx.py`
Verify: Output file created, same number of pings, navigation fields populated.

- [ ] **Step 7: Commit**

```bash
git add DeltaT_Xi_StoreData_pymavlink.py tests/test_igx_round_trip.py tools/patch_reference_igx.py
git commit -m "test: add round-trip validation, produce patched IGX for Imagenex verification

Bump version to v1.03. The patched reference file has correct Status
Byte 3, legacy PRH, and month encoding for manual validation in
Imagenex Windows software."
```

---

### Review Focus Tests (assigned to owning tasks)

| # | Condition | Test | Task |
|---|-----------|------|------|
| 1 | GPS at null island | `test_sb3_gps_not_set_at_null_island` | Task 2 Step 3 |
| 2 | Negative pitch legacy encoding | `test_legacy_prh_negative_pitch` | Task 2 Step 4 |
| 3 | hdg=65535 unknown | `test_heading_valid_false_when_hdg_unknown` | Task 1 Step 2 |
| 4 | GPS_RAW_INT → no HDT | `test_sb3_hdt_not_set_for_cog_only` | Task 2 Step 3 |
| 5 | Stale GPS after radio loss | `test_sb3_gps_cleared_when_stale` | Task 2 Step 3 |
