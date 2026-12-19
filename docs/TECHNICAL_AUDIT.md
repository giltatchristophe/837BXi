# COSMA DeltaT-Xi — Technical Audit

**Date:** 2026-12-19  
**Scope:** Complete audit of `DeltaT_Xi_StoreData_pymavlink.py` (v1.02), `pymavlink_data.py`, `DeltaT_Xi_GUI_pymavlink.py`, and their conformance to the IGX and 83P file format specifications.  
**Reference files:** `exemple IGX/20250811-174022-0001.IGX` (347 pings, 13 MB, produced by this code), Imagenex sample files `08AUG2025-0001.IGX` and `08AUG2025-0002.IGX` (produced by the C reference implementation v1.00).

---

## 1. Executive Summary

The existing Python application successfully acquires sonar data from the DeltaT-837BXi and records it in IGX files with valid sonar data (240 beams × 500 samples, Data Format 11). GPS coordinates are written to the correct byte positions and read back correctly.

However, **heading/pitch/roll data is NOT usable** in the recorded files for three independent reasons:

1. **Attitude data is never collected** — a message-consumption race condition in `pymavlink_data.py` starves the AHRS2/ATTITUDE receive path, so pitch and roll are always 0.0 (confirmed: 347/347 pings).
2. **Status Byte 3 (byte 65) only signals GPS** — bits 1 (PRH) and 3 (HDT) are never set, so downstream readers ignore heading/pitch/roll fields even if they were populated.
3. **Legacy PRH format (bytes 446-454) is never populated** — the IGX specification states this encoding is "required for correct operation with the Windows version of the DeltaT_Xi application."

Additionally, the **month in every ping timestamp is wrong** (always January), and ship speed is written in m/s instead of the specified knots.

---

## 2. Files Audited

| File | Lines | Role |
|------|-------|------|
| `DeltaT_Xi_StoreData_pymavlink.py` | ~1035 | Sonar TCP communication (IMXD/IMXU), IGX file writing, GPS/IMU integration |
| `pymavlink_data.py` | ~340 | MAVLink data collection from Pixhawk (GPS, attitude) |
| `DeltaT_Xi_GUI_pymavlink.py` | ~413 | Tkinter GUI wrapper |
| `imagenex/Sample Programs/DeltaT_Xi_StoreData.c` | ~962 | Imagenex reference C implementation by Jeff Patterson |
| `imagenex/Documentation/Imagenex IGX Raw Sonar Data File Format.pdf` | 10 pages | Official IGX v1.00 specification |
| `imagenex/Documentation/83P (Single Head Profile) Data Format (v112).pdf` | 11 pages | Official 83P v1.12 specification |

---

## 3. Critical Bugs

### 3.1 Attitude Data Never Collected (pymavlink_data.py)

**Severity:** Critical — pitch and roll are always 0.0 in recorded files.

**Evidence:** All 347 pings in the reference IGX file have `pitch=0.000000` and `roll=0.000000` with zero variation (1 distinct value each).

**Root cause:** The `is_connected()` method (line 79-90) drains the MAVLink message buffer:

```python
def is_connected(self):
    self.mav.recv_match(type='HEARTBEAT', blocking=False, timeout=0.1)
    return True
```

This `recv_match` call reads the wire for 0.1 seconds, parsing and discarding all messages that arrive during that window. It is called at the start of BOTH `_collect_gps_data()` (line 137) and `_collect_attitude_data()` (line 198), consuming ~0.2 seconds of messages per cycle just for connectivity checks.

By the time `recv_match(type='AHRS2', blocking=False, timeout=0.05)` executes, the buffer contains only messages from the most recent 0.05-second window. At Pixhawk's typical 10 Hz AHRS rate, there is at best a 50% chance of catching a message; at 4 Hz ATTITUDE rate, only ~20%. In practice, the attitude data never updates from its initial `{'roll': 0.0, 'pitch': 0.0, 'yaw': 0.0}`.

**Additional factor:** Even if attitude data WERE collected, the `yaw` field from the attitude message is stored under the key `yaw` but never mapped to the IGX header's `heading` field. The heading in the IGX file comes exclusively from `GLOBAL_POSITION_INT.hdg`.

### 3.2 Status Byte 3 Flags Incomplete (DeltaT_Xi_StoreData_pymavlink.py:596-602)

**Severity:** Critical — Imagenex software may ignore valid navigation data.

The code conditionally sets bit 0 (GPS available) but never sets:
- **Bit 1** (PRH data available) — even if pitch/roll/heading were non-zero
- **Bit 3** (HDT — true heading available) — even though heading IS written at byte 418

The C reference code's commented legacy PRH section (line 564) explicitly states: "make sure to set Bits 1 and 3 in Status Byte 3."

**Current code:**
```python
if self.current_gps_data['lat'] != 0.0 or self.current_gps_data['lon'] != 0.0:
    pbBuf[65] = 0x01   # GPS only
else:
    pbBuf[65] = 0x00
```

**Hypothesis:** Imagenex DeltaT software checks these bits to determine data validity. Without bits 1 and 3, heading/pitch/roll fields are ignored even when populated. **Validation required:** Opening a patched IGX file in the Imagenex Windows application.

### 3.3 Legacy PRH Format Not Populated (bytes 446-454)

**Severity:** Critical — required by Imagenex Windows application.

The IGX specification states: *"Bytes 446-454 contain legacy values for sensors containing Pitch, Roll and Heading. Storage of these values is required for correct operation with the Windows version of the DeltaT_Xi application."*

The conversion formulas are documented in the C reference code (lines 566-592, commented out):
```c
pbBuf[446] = 4;                              // sensor type = TSS1
temp = (int)(pitch * 65536 / 360.0);         // bytes 447-448
temp = (int)(roll * 65536 / 360.0);          // bytes 449-450
temp = (int)(heading * 65536 / 360.0);       // bytes 451-452
pbBuf[453] = 0; pbBuf[454] = 0;             // heave = 0
```

For negative values: `temp = (int)(value * 65536 / 360.0 + 65536)`.

**Confirmed:** All 347 pings have `legacy_sensor_type=0`, `legacy_pitch_raw=0`, `legacy_roll_raw=0`, `legacy_heading_raw=0`.

### 3.4 Month Timestamp Bug (DeltaT_Xi_StoreData_pymavlink.py:551-558)

**Severity:** High — every ping has the wrong month.

```python
self.disk_date = now.strftime("%d-%b-%Y")   # e.g., "11-Aug-2025"
month_str = self.disk_date[3:6]              # "Aug"
month_map = {'JAN': 1, 'FEB': 2, ... 'AUG': 8, ...}
month_num = month_map.get(month_str, 1)      # "Aug" != "AUG" → default 1
```

`strftime("%b")` returns locale-dependent mixed-case abbreviations (e.g., "Aug"), but all `month_map` keys are UPPERCASE. The `.get()` lookup always fails, defaulting to month 1 (January).

**Confirmed:** Filename `20250811-174022-0001.IGX` (August 11) but header timestamp reads `2025-01-11` (January 11).

**Fix:** `month_map.get(month_str.upper(), 1)` or use `now.strftime("%m")` directly.

---

## 4. Significant Bugs

### 4.1 Speed Units Mismatch (line 709)

The IGX specification says "Ships speed (knots)" at bytes 410-413. The pymavlink code provides speed in m/s from `GLOBAL_POSITION_INT.vx/vy` (cm/s → m/s). No conversion to knots is performed.

**Reference data:** Speed values are 0.02–0.04 m/s = 0.04–0.08 knots (stationary vessel). At survey speeds (2–5 knots ≈ 1–2.5 m/s), the error is a factor of ~1.944.

### 4.2 Heading-Course Conflation (pymavlink_data.py:159)

```python
course = heading  # Par défaut, le cap est le heading
```

Heading (the direction the vessel's bow points) and course-over-ground (the direction of travel from GPS) are conceptually different. The code sets `course = heading`, making them identical. The IGX header has separate fields for both (bytes 414-417 and 418-421).

**Note:** `GLOBAL_POSITION_INT.hdg` is documented in MAVLink as "Vehicle heading (yaw angle)" — it IS the vehicle heading, not COG. For COG, `GPS_RAW_INT.cog` should be used.

### 4.3 External Sensor Data — Non-Standard Format (line 432-483)

The `create_external_sensor_data()` method writes a custom 36-byte structure with sensor ID "MAVL" (0x4D41564C). The IGX specification says the external sensor section is "reserved for future use" with length = 0.

**However:** The reference IGX file shows `external_sensor_length=0` for all 347 pings, indicating this code path may not have been active during the recording (possibly an older version). This custom format would not be recognized by any Imagenex software and should be removed.

### 4.4 GUI CPU Spin (DeltaT_Xi_GUI_pymavlink.py:245-267)

The `update_status()` method runs in a daemon thread with `time.sleep(1)` commented out. This creates a tight loop consuming 100% of one CPU core.

### 4.5 GUI Controls Acquisition Lifetime

The acquisition runs as a daemon thread inside the GUI process. If the GUI exits (e.g., radio link loss to the Raspberry Pi), the daemon thread is killed, stopping the recording. There is no independent acquisition service.

### 4.6 Working Directory Side Effect (DeltaT_Xi_GUI_pymavlink.py)

`acquisition_thread()` calls `os.chdir(self.export_path_var.get())` which changes the entire process CWD, affecting all subsequent file operations.

---

## 5. Data Integrity Findings from Reference IGX File

Analysis of `exemple IGX/20250811-174022-0001.IGX` (347 pings, ~16 seconds):

| Field | Distinct Values | Min | Max | Range | Assessment |
|-------|----------------|-----|-----|-------|------------|
| latitude | 2 | 45.041672° | 45.041674° | 0.000002° | **STARVED** — only 1 update at ping 101 |
| longitude | 2 | 2.327408° | 2.327412° | 0.000004° | **STARVED** — same single update |
| speed | 2 | 0.020 m/s | 0.041 m/s | 0.021 | **STARVED** + wrong units (m/s not knots) |
| course | 2 | 141.96° | 142.00° | 0.04° | **STARVED** — identical to heading |
| heading | 2 | 141.96° | 142.00° | 0.04° | **STARVED** — identical to course |
| pitch | 1 | 0.0 | 0.0 | 0.0 | **DEAD — never updated** |
| roll | 1 | 0.0 | 0.0 | 0.0 | **DEAD — never updated** |

**All five GPS fields (lat, lon, speed, heading, course) change at exactly one ping: ping 101.** This confirms the `is_connected()` message consumption bug (Section 3.1) starves GPS data too, not just attitude. In 347 pings (~16 seconds), only ONE GPS update was received. At 5 Hz collection with GLOBAL_POSITION_INT at 10 Hz, there should be ~80 updates.

**Comparison with Imagenex sample files** (`08AUG2025-0001.IGX`, written by C reference v1.00):
- Same ping structure: 39312 bytes = 2048 header + 1024 device list + 36240 sonar data
- No GPS data (lat/lon = 0.0, Status Byte 3 = 0x00) — expected, C reference has no GPS integration
- Heading = 49.2° — this is a **hardcoded constant** in the C reference code (`*fptr = 49.2;` at line 540), not from a sensor
- Sonar data: range=30m (vs 10m in Python file), 240 beams, 500 samples

---

## 6. Architecture Issues

### 6.1 No Timestamp Synchronization

Navigation data is associated with pings by grabbing the latest cached value at write time. There is no:
- MAVLink message timestamp preservation (only `time.time()` is stored)
- Staleness detection (data could be seconds old)
- Interpolation between nav samples
- Monotonic clock for latency measurement

### 6.2 Data Flow Race Conditions

The pymavlink collection thread's `is_connected()` check (Section 3.1) consumes the shared message stream. Additionally, the main thread's potential calls to `recv_match()` during other operations could further drain the buffer.

### 6.3 No Sonar Data Validation

Raw sonar data is copied byte-by-byte without checking for:
- Expected data format (should be Format 11 for DeltaT-837BXi)
- Expected transaction count (4 per ping)
- Expected byte count (9060 bytes per transaction × 4 = 36240)
- Corrupted or incomplete transactions

### 6.4 Single-Threaded Sonar + Write Path

The main acquisition loop is: send IMXD → receive IMXU (×4 transactions) → write to file → repeat. File I/O blocks the sonar acquisition. A ping that arrives during a slow write is not lost (TCP buffers it), but the acquisition rate is bounded by disk speed.

---

## 7. What Works Correctly

- **Sonar communication:** The IMXD/IMXU TCP protocol implementation faithfully ports the C reference. The 4-transaction handshake for Data Format 11 is correct.
- **IGX ping structure:** The header layout (2048 bytes) + device list (1024 bytes) + raw sonar data (36240 bytes) matches the reference implementation.
- **GPS coordinate storage:** Latitude and longitude are written as IEEE 754 doubles at bytes 394-401 and 402-409, matching the IGX specification.
- **File rotation:** Files are split at a configurable maximum size with sequential numbering.
- **Thread-safe data cache:** The `PymavlinkDataCollector` uses `threading.Lock()` for concurrent access to GPS/attitude data.
- **`last_nBytes` offset:** The previous-ping offset mechanism matches the C reference's `static int` semantics.

---

## 8. Recommended Fix Priority

### Immediate (Phase 1 — Navigation Integration)

1. **Fix `is_connected()` to not consume messages** — use a timestamp-based last-heartbeat check instead of `recv_match`
2. **Restructure collection loop** — read ALL incoming messages in one pass, dispatch by type (GPS, attitude, heartbeat)
3. **Populate legacy PRH fields** (bytes 446-454) using the C reference formulas
4. **Set Status Byte 3 bits** — bit 1 when pitch/roll/heading are available, bit 3 when heading is available
5. **Fix month_map case sensitivity** — `.upper()` or use `strftime("%m")`
6. **Convert speed to knots** — multiply by 1.94384
7. **Use `GPS_RAW_INT.cog` for course** instead of copying heading
8. **Remove custom external sensor format** — set `num_external_sensor_bytes = 0`

### Short-term (Phase 2 — Navigation Quality)

9. **Preserve MAVLink message timestamps** alongside local `time.time()`
10. **Add staleness detection** — flag when GPS/attitude data is older than a threshold
11. **Associate nav data with ping by nearest timestamp**, not by "latest at write time"
12. **Add nav data age to Status Byte 3** — clear PRH bit if attitude is stale

### Medium-term (Phase 3 — Autonomous Acquisition)

13. **Decouple acquisition from GUI** into a standalone service
14. **Add sonar data validation** (format, transaction count, byte count)
15. **Implement watchdog and auto-restart**

---

## 9. Validation Plan

After implementing the Phase 1 fixes:

1. **Binary comparison:** Parse patched IGX file with the inspector tool, verify Status Byte 3 flags, legacy PRH values, and timestamp month
2. **Imagenex software test:** Open patched IGX file in the Imagenex DeltaT Windows application — verify heading/pitch/roll are displayed correctly
3. **Navigation accuracy:** Compare recorded GPS coordinates against known survey line positions
4. **Attitude plausibility:** Verify pitch/roll values are non-zero and vary as expected during vessel motion
5. **83P conversion:** Convert patched IGX to 83P and verify navigation fields carry through

---

## Appendix A: IGX Ping Header Layout (bytes 0-454)

Byte offsets as implemented in `DeltaT_Xi_StoreData_pymavlink.py`:

| Offset | Size | Type | Field |
|--------|------|------|-------|
| 0-2 | 3 | ASCII | "IGX" magic |
| 3 | 1 | uint8 | Sonar type (2 = 837AXi/BXi) |
| 4-7 | 4 | uint32 | Total bytes this ping |
| 8-9 | 2 | uint16 | File version (1) |
| 10-27 | 18 | ASCII | Timestamp (DDMMYYYYHHMMSSmmm0) |
| 28 | 1 | - | Reserved |
| 29-58 | 30 | ASCII | Program version string |
| 59-62 | 4 | uint32 | Offset to previous ping |
| 63 | 1 | uint8 | Status Byte 1 |
| 64 | 1 | uint8 | Status Byte 2 |
| 65 | 1 | uint8 | Status Byte 3 (bit0=GPS, bit1=PRH, bit2=Heave, bit3=HDT) |
| 66-69 | 4 | - | Status Bytes 4-7 (zero) |
| 71-74 | 4 | uint32 | Video Frame Length |
| 75-78 | 4 | uint32 | Ping File Header Length (2048) |
| 79-82 | 4 | uint32 | Offset to Device List |
| 83-86 | 4 | uint32 | Device List Length (1024) |
| 87-90 | 4 | uint32 | Offset to Sonar Packets |
| 91-94 | 4 | uint32 | Sonar Packets Length |
| 95-98 | 4 | uint32 | Offset to Internal Sensors |
| 99-102 | 4 | uint32 | Internal Sensors Length |
| 103-106 | 4 | uint32 | Offset to External Sensors |
| 107-110 | 4 | uint32 | External Sensors Length |
| 320 | 1 | uint8 | Gain |
| 342-345 | 4 | float | Acoustic Transmit Frequency |
| 351-352 | 2 | uint16 | Number of beams (240) |
| 353-356 | 4 | uint32 | Samples per beam (500) |
| 357-360 | 4 | float | Sector size (120.0°) |
| 369-372 | 4 | float | Acoustic operating range |
| 373-376 | 4 | float | Range resolution |
| 377-380 | 4 | uint32 | Ping number |
| 394-401 | 8 | double | Latitude (decimal degrees) |
| 402-409 | 8 | double | Longitude (decimal degrees) |
| 410-413 | 4 | float | Ship speed (spec: knots; code: m/s) |
| 414-417 | 4 | float | Ship course |
| 418-421 | 4 | float | Heading |
| 422-425 | 4 | float | Pitch |
| 426-429 | 4 | float | Roll |
| 430-433 | 4 | float | Heave |
| 446 | 1 | uint8 | Legacy sensor type (0=none, 4=TSS1) |
| 447-448 | 2 | uint16 | Legacy Pitch (value × 65536 / 360) |
| 449-450 | 2 | uint16 | Legacy Roll (same encoding) |
| 451-452 | 2 | uint16 | Legacy Heading (same encoding) |
| 453-454 | 2 | uint16 | Legacy Heave |
