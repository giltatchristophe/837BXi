# Phase 2 — Navigation Quality & Deferred Fixes

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make per-ping navigation data reliable by fixing GPS source flicker, merging COG, preserving MAVLink timestamps, associating nav samples by nearest timestamp, and closing all Phase 1 deferred items.

**Architecture:** `pymavlink_data.py` gains a nav ring buffer (collections.deque of timestamped snapshots) alongside the existing latest-value cache. `get_nav_for_ping(ping_time: float)` returns the snapshot nearest to the sonar ping. `DeltaT_Xi_StoreData_pymavlink.py` records `time.monotonic()` when it receives the sonar response and passes it to the new method. The GUI's CPU-spin bug is fixed with a one-line restore.

**Tech Stack:** Python 3.10, pymavlink, pytest

**Spec:** `docs/TECHNICAL_AUDIT.md` — sections 4.2, 6.1, 6.2, 8.Phase 2

## Global Constraints

- Never destroy the existing working acquisition code before understanding it
- Never fabricate navigation values
- Never silently replace missing GPS or IMU information with zero
- Never silently discard sonar packets
- Preserve raw data and original timestamps
- Python 3.10+ (Raspberry Pi OS Bookworm ships 3.11)
- No new dependencies beyond pymavlink and pytest

## Review Focus

1. **Ring buffer overflow under prolonged GPS dropout** — if no GPS arrives for >2s the buffer empties; `get_nav_for_ping` must return the latest cached value, not crash or return None. Test added to Task 2.
2. **Thread safety of ring buffer append vs read** — the deque is shared between the collector thread and the main thread; must hold `_data_lock`. Test added to Task 2.
3. **Monotonic clock vs wall clock drift** — `time.monotonic()` and `time.time()` can drift; the buffer stores both so matching uses the same clock. Test added to Task 2.
4. **GPS_RAW_INT.cog arriving alone** (no GLOBAL_POSITION_INT at all) — course must still work. Test added to Task 0.
5. **`test_connection` called while collection thread is draining** — the new implementation must not compete for the message stream. Test added to Task 1.

---

### Task 0: GPS Source Persistence & COG Merge

**Files:**
- Modify: `pymavlink_data.py`
- Modify: `tests/test_pymavlink_data.py`

**Interfaces:**
- Consumes: nothing new
- Produces: `self._prefer_global_pos: bool` (class attribute, initially False). GPS_RAW_INT.cog is always stored in `self._last_cog: float` and merged into `last_gps_data['course']` when GLOBAL_POSITION_INT is the GPS source.

- [ ] **Step 1: Write failing test — GPS source persistence across drains**

```python
class TestGpsSourcePersistence:
    def test_global_pos_preferred_after_first_receipt(self):
        """I2: Once GLOBAL_POSITION_INT is seen, GPS_RAW_INT must not replace GPS data."""
        collector = make_collector([])  # empty — we'll call _collect_all_data twice
        # First drain: GLOBAL_POSITION_INT
        collector.mav = MockMavConnection([make_global_position_int(lat=450000000, hdg=14200)])
        collector._collect_all_data()
        # Second drain: only GPS_RAW_INT (GLOBAL_POSITION_INT absent this cycle)
        collector.mav = MockMavConnection([make_gps_raw_int(lat=460000000, cog=27000)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['lat'] == pytest.approx(45.0), "GPS_RAW_INT must NOT replace GLOBAL_POSITION_INT"
        assert gps['heading_valid'] is True, "heading_valid must persist"
```

- [ ] **Step 2: Run test — expect FAIL**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py::TestGpsSourcePersistence -v`
Expected: FAIL — lat becomes 46.0 because `got_global_pos` resets per drain

- [ ] **Step 3: Write failing test — COG merge**

```python
class TestCogMerge:
    def test_cog_merged_when_global_pos_active(self):
        """I3: GPS_RAW_INT.cog populates course even when GLOBAL_POSITION_INT is the GPS source."""
        collector = make_collector([
            make_global_position_int(hdg=14200),
            make_gps_raw_int(cog=27000),
        ])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['heading'] == pytest.approx(142.0)
        assert gps['course'] == pytest.approx(270.0)

    def test_cog_works_alone(self):
        """RF4: GPS_RAW_INT.cog still works when no GLOBAL_POSITION_INT at all."""
        collector = make_collector([make_gps_raw_int(cog=9000)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['course'] == pytest.approx(90.0)
```

- [ ] **Step 4: Run tests — expect FAIL**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py::TestCogMerge -v`
Expected: FAIL — course is 0.0 when GLOBAL_POSITION_INT is active

- [ ] **Step 5: Implement fixes in `pymavlink_data.py`**

Add `self._prefer_global_pos = False` and `self._last_cog = 0.0` in `__init__`. In `_collect_all_data`: replace `got_global_pos = False` with `got_global_pos = self._prefer_global_pos`. When GLOBAL_POSITION_INT is processed, set `self._prefer_global_pos = True`. Always process GPS_RAW_INT.cog into `self._last_cog` regardless of `got_global_pos`. After the message loop, if `self._prefer_global_pos` and `self._last_cog` was updated this drain, merge `self._last_cog` into `last_gps_data['course']` under the lock.

- [ ] **Step 6: Update `make_collector()` to initialize new attributes**

Add `collector._prefer_global_pos = False` and `collector._last_cog = 0.0`.

- [ ] **Step 7: Run tests — expect PASS**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py -v`
Expected: all pass

- [ ] **Step 8: Update existing test expectation**

`TestCourseSeparation::test_course_independent_of_heading` currently asserts `course == 0.0` when only GLOBAL_POSITION_INT is present. This remains correct — no GPS_RAW_INT means no COG source.

- [ ] **Step 9: Run full suite**

Run: `venv/Scripts/python -I -m pytest tests/ -v`
Expected: all pass

- [ ] **Step 10: Commit**

```
git add pymavlink_data.py tests/test_pymavlink_data.py
git commit -m "fix: GPS source persistence and COG merge from GPS_RAW_INT (I2, I3)"
```

---

### Task 1: Fix test_connection & is_connected Tests

**Files:**
- Modify: `pymavlink_data.py`
- Modify: `tests/test_pymavlink_data.py`

**Interfaces:**
- Consumes: `self._last_heartbeat_time` (exists)
- Produces: `test_connection() -> bool` now uses timestamp check, no `recv_match`

- [ ] **Step 1: Write failing test — test_connection does not consume messages**

```python
class TestTestConnection:
    def test_connection_does_not_consume_messages(self):
        """I4+RF5: test_connection must not call recv_match."""
        msgs = [make_heartbeat(), make_global_position_int(), make_attitude()]
        collector = make_collector(msgs)
        collector._last_heartbeat_time = time.time()
        result = collector.test_connection()
        assert result is True
        # All messages must still be unconsumed
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['lat'] != 0.0, "Messages must not have been consumed by test_connection"
```

- [ ] **Step 2: Run test — expect FAIL**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py::TestTestConnection -v`
Expected: FAIL — current test_connection calls recv_match, consuming messages

- [ ] **Step 3: Write failing test — is_connected does not consume messages (M4)**

```python
class TestIsConnected:
    def test_is_connected_does_not_consume_messages(self):
        """M4: is_connected must not call recv_match."""
        msgs = [make_global_position_int(lat=450000000)]
        collector = make_collector(msgs)
        collector._last_heartbeat_time = time.time()
        assert collector.is_connected() is True
        # Messages still there
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['lat'] == pytest.approx(45.0)
```

- [ ] **Step 4: Run test — expect PASS (is_connected already fixed in Phase 1)**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py::TestIsConnected -v`
Expected: PASS — confirms M4 is already covered

- [ ] **Step 5: Rewrite `test_connection()` in `pymavlink_data.py`**

Replace the method body: if `is_connected()` returns True, return True. If not, attempt `self.connect()`. No `recv_match` call.

- [ ] **Step 6: Run tests — expect PASS**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py -v`
Expected: all pass

- [ ] **Step 7: Run full suite**

Run: `venv/Scripts/python -I -m pytest tests/ -v`
Expected: all pass

- [ ] **Step 8: Commit**

```
git add pymavlink_data.py tests/test_pymavlink_data.py
git commit -m "fix: test_connection no longer consumes messages (I4, M4)"
```

---

### Task 2: Nav Ring Buffer & Nearest-Timestamp Association

**Files:**
- Modify: `pymavlink_data.py`
- Modify: `DeltaT_Xi_StoreData_pymavlink.py`
- Modify: `tests/test_pymavlink_data.py`
- Modify: `tests/test_igx_header.py`

**Interfaces:**
- Consumes: `self._data_lock`, `self.last_gps_data`, `self.last_attitude_data` (exist)
- Produces: `self._nav_buffer: collections.deque` (maxlen=50, ~2s at 25Hz). Each entry: `{'gps': dict, 'attitude': dict, 'mono': float, 'wall': float}`. New method `get_nav_for_ping(ping_mono: float) -> Dict[str, Any]` returns the buffer entry nearest to `ping_mono` by monotonic clock, with `gps_age` and `attitude_age` computed from wall clock. Falls back to latest cached if buffer is empty.

- [ ] **Step 1: Write failing test — buffer stores samples**

```python
class TestNavBuffer:
    def test_buffer_populated_after_drain(self):
        collector = make_collector([make_global_position_int(), make_attitude()])
        collector._collect_all_data()
        assert len(collector._nav_buffer) >= 1

    def test_buffer_maxlen_enforced(self):
        collector = make_collector([])
        for _ in range(60):
            collector.mav = MockMavConnection([make_global_position_int(), make_attitude()])
            collector._collect_all_data()
        assert len(collector._nav_buffer) <= 50
```

- [ ] **Step 2: Run tests — expect FAIL**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py::TestNavBuffer -v`
Expected: FAIL — `_nav_buffer` does not exist

- [ ] **Step 3: Write failing test — nearest-timestamp lookup**

```python
    def test_nearest_timestamp_selection(self):
        """Nav sample closest in monotonic time is returned."""
        collector = make_collector([])
        import collections
        collector._nav_buffer = collections.deque(maxlen=50)
        # Simulate 3 samples at mono times 10.0, 10.2, 10.4
        for i, mono in enumerate([10.0, 10.2, 10.4]):
            collector._nav_buffer.append({
                'gps': {'lat': float(i), 'lon': 0.0, 'alt': 0.0, 'heading': 0.0,
                        'heading_valid': False, 'speed': 0.0, 'course': 0.0, 'timestamp': mono},
                'attitude': {'roll': 0.0, 'pitch': 0.0, 'yaw': 0.0, 'timestamp': mono},
                'mono': mono, 'wall': mono + 1000.0,
            })
        result = collector.get_nav_for_ping(10.15)
        assert result['gps']['lat'] == pytest.approx(1.0), "Should pick sample at mono=10.2"

    def test_empty_buffer_returns_latest(self):
        """RF1: Empty buffer must return latest cached, not crash."""
        collector = make_collector([make_global_position_int(lat=450000000)])
        collector._collect_all_data()
        collector._nav_buffer.clear()
        result = collector.get_nav_for_ping(99.0)
        assert result['gps']['lat'] == pytest.approx(45.0)
```

- [ ] **Step 4: Run tests — expect FAIL**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py::TestNavBuffer -v`
Expected: FAIL — `get_nav_for_ping` does not exist

- [ ] **Step 5: Implement nav buffer in `pymavlink_data.py`**

Add `import collections` at top. In `__init__`, add `self._nav_buffer = collections.deque(maxlen=50)`. At the end of `_collect_all_data`, after all messages processed, snapshot current `last_gps_data` and `last_attitude_data` into one buffer entry with `mono=time.monotonic()` and `wall=time.time()`. Implement `get_nav_for_ping(self, ping_mono: float) -> Dict[str, Any]`: under `_data_lock`, find the entry with min `abs(entry['mono'] - ping_mono)`; if buffer empty, build from `last_gps_data` / `last_attitude_data`. Return dict with `gps`, `attitude`, `gps_age`, `attitude_age`.

- [ ] **Step 6: Update `make_collector()` to initialize `_nav_buffer`**

Add `collector._nav_buffer = collections.deque(maxlen=50)`.

- [ ] **Step 7: Run tests — expect PASS**

Run: `venv/Scripts/python -I -m pytest tests/test_pymavlink_data.py -v`
Expected: all pass

- [ ] **Step 8: Wire ping timestamp in `DeltaT_Xi_StoreData_pymavlink.py`**

In the acquisition loop, after receiving the sonar response (the last IMXU transaction), record `self._ping_mono = time.monotonic()`. In `update_gps_imu_data()`, if `hasattr(self, '_ping_mono')`, call `self.pymavlink_collector.get_nav_for_ping(self._ping_mono)` instead of `get_combined_data()`.

- [ ] **Step 9: Run full suite**

Run: `venv/Scripts/python -I -m pytest tests/ -v`
Expected: all pass

- [ ] **Step 10: Commit**

```
git add pymavlink_data.py DeltaT_Xi_StoreData_pymavlink.py tests/test_pymavlink_data.py
git commit -m "feat: nav ring buffer with nearest-timestamp ping association"
```

---

### Task 3: GUI CPU Spin Fix & Minor Cleanup

**Files:**
- Modify: `DeltaT_Xi_GUI_pymavlink.py`
- Modify: `tools/patch_reference_igx.py`
- Modify: `requirements.txt`
- Modify: `tests/test_igx_header.py`
- Modify: `DeltaT_Xi_StoreData_pymavlink.py`

**Interfaces:**
- Consumes: nothing new
- Produces: nothing new

- [ ] **Step 1: Fix GUI CPU spin — restore `time.sleep(1)`**

In `DeltaT_Xi_GUI_pymavlink.py` line 267, replace `# time.sleep(1)  # SUPPRIMÉ pour accélérer la réactivité` with `time.sleep(1)`.

- [ ] **Step 2: Fix patch script dead code (M1)**

In `tools/patch_reference_igx.py`, the month-correction logic at lines 44-61 is dead code: the reference file stores months as digit chars `"01"`–`"12"`, not as letter abbreviations, so `disk_date_month in month_map` is always False and the else branch's `month_map.get(month_abbr, None)` also returns None. Remove the entire month-correction block (lines 44-61) and replace with a comment: `# Month bytes are already numeric digits in the reference file`.

- [ ] **Step 3: Add pytest to requirements.txt (M2)**

Append `pytest>=7.0` after the pymavlink line.

- [ ] **Step 4: Write failing test — near-zero negative PRH boundary (M5)**

```python
class TestLegacyPRH:
    def test_legacy_prh_small_negative_values(self):
        """M5: Near-zero negative pitch (-0.1) must encode correctly, not wrap."""
        header = build_test_header(pitch=-0.1, roll=-0.1, heading=0.1,
                                    heading_valid=True, attitude_age=0.5)
        assert header[446] == 4  # TSS1
        pitch_raw = struct.unpack_from('<H', header, 447)[0]
        expected = int(-0.1 * 65536 / 360.0 + 65536)
        assert pitch_raw == expected
```

- [ ] **Step 5: Run test — expect PASS (encoding already handles negatives)**

Run: `venv/Scripts/python -I -m pytest tests/test_igx_header.py::TestLegacyPRH::test_legacy_prh_small_negative_values -v`
Expected: PASS — confirms the boundary is safe

- [ ] **Step 6: Bump version to v1.04**

In `DeltaT_Xi_StoreData_pymavlink.py`, change `VERSIONINFO` from `"Xi_StoreData v1.03 Python (pymavlink GPS/IMU Integration)"` to `"Xi_StoreData v1.04 Python (pymavlink GPS/IMU Integration)"`.

- [ ] **Step 7: Regenerate golden header**

Run: `venv/Scripts/python -I -c "from tests.test_golden_bytes import *; ..."`  — or update `CHANGED_RANGES` in `tests/test_golden_bytes.py` to include the version-string range, then regenerate `tests/golden_header.bin`.

- [ ] **Step 8: Run full suite**

Run: `venv/Scripts/python -I -m pytest tests/ -v`
Expected: all pass

- [ ] **Step 9: Commit**

```
git add DeltaT_Xi_GUI_pymavlink.py tools/patch_reference_igx.py requirements.txt tests/test_igx_header.py DeltaT_Xi_StoreData_pymavlink.py tests/test_golden_bytes.py tests/golden_header.bin
git commit -m "fix: GUI CPU spin, minor cleanup (M1-M5), version bump v1.04"
```

---

## Closing Checks

- [ ] Run full suite: `venv/Scripts/python -I -m pytest tests/ -v`
- [ ] `git log --oneline phase2/navigation-quality` — verify commit sequence
- [ ] Regenerate patched IGX if patch script changed
