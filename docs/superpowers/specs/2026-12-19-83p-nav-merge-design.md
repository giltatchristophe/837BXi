# 83P Navigation Merge Tool — Design

## Intent

Inject Pixhawk navigation (heading, pitch, roll, speed, heave) from COSMA-recorded IGX files into Imagenex-produced 83P files. The Imagenex DeltaT software beamforms raw element data and performs bottom detection, producing 83P files with correct profile ranges but incomplete navigation. Our acquisition tool records accurate GPS/IMU data from the Pixhawk autopilot into the IGX file. This tool merges the two, producing a complete 83P ready for processing in CARIS, Hypack, or QPS.

## Why

The DeltaT sonar's raw data (32 int16 channels × 500 range samples per ping) requires proprietary beamforming to produce the 240/480-beam profile. The Imagenex desktop software performs this beamforming and bottom detection during IGX playback. However, the resulting 83P files have:
- Lat/lon: carried correctly from IGX
- Course: carried correctly
- **Heading: zeroed out (valid flag unset)**
- **Pitch/roll: zeroed out (valid flags unset)**
- **Speed: truncated to 0**
- **External sensor flags: all unset**
- **Heave: zero**

Heading is essential for swath georeferencing. Without it, the multibeam data cannot be processed.

## Goals

1. Produce valid 83P files that open correctly in survey processing software
2. Inject all available navigation fields from IGX into 83P
3. Set valid flags and external sensor flags correctly (never claim valid data that doesn't exist)
4. Handle the IGX → 83P field format conversions exactly (endianness, encoding, units)
5. Validate every field mapping against the matched reference pair

## Non-Goals

- Beamforming or bottom detection from raw IGX data
- Real-time 83P capture during acquisition
- Modifying profile range or intensity data
- Supporting file formats other than IGX and 83P v1.12

## Anti-Goals

- Fabricating navigation values when IGX lacks them
- Silently replacing missing GPS/IMU data with zero
- Claiming successful conversion without byte-level validation
- Overwriting profile ranges or intensity data

## Constraints

- 83P header: multi-byte integers are big-endian; float fields (offsets, heave, external angles, CPU temp) are little-endian IEEE 754
- IGX header: all fields little-endian; nav stored as double (lat/lon) and float (heading/pitch/roll/speed/course)
- IGX timestamps are ASCII at known offsets; 83P timestamps are formatted text strings
- Matched pair has 347 pings, 1:1 by index — Imagenex playback preserves ping order
- 83P may have different beam count than IGX (480 vs 240) — only header fields are merged
- Engineering rules: never fabricate, never silently discard, preserve raw data, log diagnostics

## Approaches

### A. Nav merge tool (chosen)
Read Imagenex 83P + matching IGX, inject nav fields per ping, write merged 83P.
- Proven feasible: we have a matched pair, field mapping is verified
- Well-defined scope: only header bytes 61-69, 83-84, 128-149 change
- Validates against byte-level comparison with known-good files

### B. Full offline converter (IGX → 83P with beamforming)
Requires reimplementing proprietary beamforming (32-element array geometry unknown).
- **Rejected**: not feasible without array documentation from Imagenex

### C. Real-time UDP capture during acquisition
Only our software runs on the Raspberry Pi; no beamforming program available during acquisition.
- **Rejected**: the DeltaT_Xi beamforming software does not run alongside our tool

## Field Mapping

### Fields injected from IGX into 83P

| 83P Field | 83P Offset | 83P Format | IGX Source Offset | IGX Format | Conversion |
|-----------|-----------|------------|-------------------|------------|------------|
| Speed | 61 | uint8, knots×10 | 410 | float32 LE, knots | clamp(0,25.5), round(speed×10) |
| Course | 62-63 | uint16 BE, deg×10 | 414 | float32 LE, degrees | round(course×10) |
| Pitch | 64-65 | uint16 BE, (angle×10+900), P flag bit 15 | 422 | float32 LE, degrees | encode + set P flag if IMU valid |
| Roll | 66-67 | uint16 BE, (angle×10+900), R flag bit 15 | 426 | float32 LE, degrees | encode + set R flag if IMU valid |
| Heading | 68-69 | uint16 BE, (angle×10), H flag bit 15 | 418 | float32 LE, degrees | encode + set H flag if nav valid |
| Sound vel | 83-84 | uint16 BE, (sv×10), V flag bit 15 | 386 | float32 LE, m/s | encode + set V flag |
| Heave | 128-131 | float32 LE, meters | 430 | float32 LE, meters | direct copy |
| Ext sensor flags | 137 | uint8 bitfield | 65 (status byte 3) | uint8 bitfield | set bits for valid sensors |
| Ext pitch | 138-141 | float32 LE, degrees | 422 | float32 LE, degrees | direct copy |
| Ext roll | 142-145 | float32 LE, degrees | 426 | float32 LE, degrees | direct copy |
| Ext heading | 146-149 | float32 LE, degrees | 418 | float32 LE, degrees | direct copy |

### Fields preserved from 83P (not modified)

- Magic, version, total bytes
- Date/time strings (Imagenex formats these correctly)
- Lat/lon strings (Imagenex converts correctly from IGX)
- Beam count, samples, sector, start angle, angle increment
- Range, frequency, range resolution
- Ping number, repetition rate
- Profile tilt angle, sample rate, option flags
- Sonar type, serial number, CPU temperature
- All profile range data (bytes 256+)
- All intensity data

### Validity rules

- Heading valid flag (H, bit 15 of byte 68-69): set only when IGX status byte 3 bit 0 (GPS valid) OR bit 3 (HDT) is set
- Pitch valid flag (P, bit 15 of byte 64-65): set only when IGX status byte 3 bit 1 (PRH) is set
- Roll valid flag (R, bit 15 of byte 66-67): set only when IGX status byte 3 bit 1 (PRH) is set
- External sensor flags byte 137: bit 0 (heading) set when HDT valid; bit 2 (pitch) set when PRH valid; bit 1 (roll) set when PRH valid; bit 3 (heave) set when heave != 0.0
- When a flag is unset, the corresponding value is left at whatever the 83P already has (typically 0)

## Modules

1. **`cosma/igx_reader.py`** — Iterator yielding per-ping nav + params from IGX files
2. **`cosma/p83_format.py`** — Read/write 83P ping headers and profile data; round-trip tested
3. **`cosma/nav_merge.py`** — Core merge logic: match pings, inject fields, enforce validity rules
4. **`cosma/cli_merge.py`** — CLI entry point: `python -m cosma.cli_merge input.83P input.IGX -o output.83P`

## Validation

- **Round-trip test**: read test.83p, write it back, assert byte-identical output
- **Field mapping tests**: construct IGX nav data, run through conversion, verify 83P bytes match expected encoding
- **Matched pair test**: merge the reference pair, verify heading=142.0° appears in output with H flag set
- **Missing nav test**: when IGX has status_byte_3 = 0 (no nav), verify flags remain unset and values unchanged
