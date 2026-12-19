"""Golden-bytes baseline: captures the IGX header from the current writer
and asserts unchanged bytes survive Phase 1 edits."""

import struct
import os
import io
import datetime
from pathlib import Path
from unittest.mock import patch

GOLDEN_PATH = Path(__file__).parent / "golden_header.bin"

CHANGED_RANGES = [
    (10, 28),    # timestamp (month fix)
    (29, 59),    # version string (version bump)
    (65, 66),    # status byte 3
    (107, 111),  # external sensor length (removal)
    (394, 455),  # navigation fields + legacy PRH
]


def _build_header():
    """Build a 2048-byte IGX header using the current writer code."""
    from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData

    with patch('DeltaT_Xi_StoreData_pymavlink.MAVLINK_AVAILABLE', False):
        store = DeltaTXiStoreData.__new__(DeltaTXiStoreData)
        store.ip_addr = "192.168.0.2"
        store.port = 4040
        store.range = 100
        store.gain = 5
        store.pulse_length = 1000
        store.filter = 1
        store.enable_mavlink = False
        store.pymavlink_collector = None
        store.ping_number = 0
        store.last_nBytes = 0
        store.rep_rate = 500
        store.total_raw_sonar_packets = 0
        store.raw_sonar_packets = bytearray(100000)
        store.raw_sonar_packets_ctr = 0
        store.nRecBytes = 0
        store.current_file_size = 0
        store.max_file_size = 1 * 1024 * 1024 * 1024
        store.current_gps_data = {
            'lat': 0.0, 'lon': 0.0, 'alt': 0.0,
            'heading': 0.0, 'roll': 0.0, 'pitch': 0.0,
            'speed': 0.0, 'course': 0.0, 'yaw': 0.0,
        }

        fixed_now = datetime.datetime(2025, 8, 11, 17, 40, 22, 123000)
        with patch('DeltaT_Xi_StoreData_pymavlink.datetime') as mock_dt:
            mock_dt.datetime.now.return_value = fixed_now
            mock_dt.datetime.side_effect = lambda *a, **kw: datetime.datetime(*a, **kw)
            store.get_date_time()

        buf = io.BytesIO()
        store.record_file = buf
        store.record_file_open = True

        store.write_ping_to_file()

        buf.seek(0)
        data = buf.read()
        return data[:2048]


def test_header_unchanged_bytes_match_golden():
    """Bytes outside the fix zone must not change after Phase 1 edits."""
    header = _build_header()
    assert len(header) == 2048, f"Header is {len(header)} bytes, expected 2048"

    if not GOLDEN_PATH.exists():
        GOLDEN_PATH.write_bytes(header)
        return

    golden = GOLDEN_PATH.read_bytes()
    assert len(golden) == 2048

    diffs = []
    for i in range(2048):
        if any(start <= i < end for start, end in CHANGED_RANGES):
            continue
        if header[i] != golden[i]:
            diffs.append(f"byte {i}: got {header[i]:02x}, golden {golden[i]:02x}")
    assert not diffs, f"Unchanged bytes differ:\n" + "\n".join(diffs[:20])


def test_header_starts_with_igx_signature():
    """Sanity: the builder produces a valid IGX header."""
    header = _build_header()
    assert header[0:3] == b'IGX'
    assert header[3] == 2  # sonar type 837BXi
