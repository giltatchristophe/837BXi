"""End-to-end round-trip test for IGX navigation fields."""

import struct
import datetime
import pytest

from tests.test_igx_header import build_test_header


def test_igx_round_trip_navigation():
    header = build_test_header(
        lat=45.04167, lon=2.32741, heading=142.0, heading_valid=True,
        pitch=-1.5, roll=0.8, speed_ms=2.0, course=180.0,
        gps_age=0.5, attitude_age=0.5,
        now=datetime.datetime(2025, 8, 11, 17, 40, 22),
    )
    assert struct.unpack_from('<d', header, 394)[0] == pytest.approx(45.04167)
    assert struct.unpack_from('<d', header, 402)[0] == pytest.approx(2.32741)
    assert struct.unpack_from('<f', header, 418)[0] == pytest.approx(142.0)
    assert struct.unpack_from('<f', header, 422)[0] == pytest.approx(-1.5)
    assert struct.unpack_from('<f', header, 426)[0] == pytest.approx(0.8)
    assert struct.unpack_from('<f', header, 410)[0] == pytest.approx(2.0 * 1.94384, abs=0.01)
    sb3 = header[65]
    assert sb3 == 0x0B, f"Expected GPS|PRH|HDT (0x0B), got 0x{sb3:02X}"
    assert header[446] == 4, "TSS1 sensor type"
    month = chr(header[12]) + chr(header[13])
    assert month == "08"
