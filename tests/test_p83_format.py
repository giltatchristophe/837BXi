import pathlib
import struct
from cosma.p83_format import (
    read_ping_header,
    iterate_pings,
    encode_pitch_roll,
    encode_heading,
    encode_speed,
    inject_nav_into_ping,
)

TEST_83P = pathlib.Path("imagenex/files/test.83p")
MATCHED_83P = pathlib.Path("exemple IGX/20250811-174022-0001.83P")


def test_read_header_magic_and_version():
    data = TEST_83P.read_bytes()
    hdr = read_ping_header(data)
    assert hdr.magic == b"83P"
    assert hdr.version == 12
    assert hdr.total_bytes == 1216
    assert hdr.num_beams == 240
    assert hdr.samples_per_beam == 500
    assert hdr.acoustic_range_m == 30
    assert hdr.frequency_khz == 260
    assert hdr.sound_velocity_mps == 1500.0
    assert hdr.sv_valid is True
    assert hdr.sonar_type == 1
    assert hdr.serial_number == 10563
    assert hdr.intensity_included == 1
    assert hdr.sample_rate == 1


def test_iterate_pings_count():
    pings = list(iterate_pings(TEST_83P))
    assert len(pings) == 10
    for idx, hdr, raw in pings:
        assert len(raw) == 1216
        assert hdr.ping_number == idx + 1


def test_round_trip_byte_identical():
    original = TEST_83P.read_bytes()
    reassembled = bytearray()
    for idx, hdr, raw in iterate_pings(TEST_83P):
        reassembled.extend(raw)
    assert bytes(reassembled) == original


def test_encode_pitch_zero():
    assert encode_pitch_roll(0.0, valid=False) == 900
    assert encode_pitch_roll(0.0, valid=True) == 0x8384


def test_encode_pitch_roll_negative():
    assert encode_pitch_roll(-5.0, valid=True) == (850 | 0x8000)


def test_encode_heading_142():
    assert encode_heading(142.0, valid=True) == (1420 | 0x8000)


def test_encode_heading_wrap_360():
    assert encode_heading(359.96, valid=True) == (0 | 0x8000)


def test_encode_speed_normal():
    assert encode_speed(3.5) == 35


def test_encode_speed_clamp():
    assert encode_speed(30.0) == 255
    assert encode_speed(-1.0) == 0


def test_inject_heading_into_ping():
    matched = MATCHED_83P.read_bytes()
    ping = bytearray(matched[:2176])
    orig_pitch = struct.unpack_from(">H", ping, 64)[0]
    orig_roll = struct.unpack_from(">H", ping, 66)[0]

    inject_nav_into_ping(
        ping,
        heading_deg=142.0,
        pitch_deg=None,
        roll_deg=None,
        speed_kn=0.04, course_deg=142.0,
        sv_mps=1500.0, sv_valid=True,
        heave_m=0.0, ext_flags=0x01,
        ext_heading=142.0, ext_pitch=None, ext_roll=None,
    )

    assert struct.unpack_from(">H", ping, 68)[0] == 0x858C
    assert ping[61] == 0
    assert struct.unpack_from(">H", ping, 62)[0] == 1420
    assert abs(struct.unpack_from("<f", ping, 146)[0] - 142.0) < 0.01
    assert ping[137] == 0x01
    # Pitch and roll must be preserved when None
    assert struct.unpack_from(">H", ping, 64)[0] == orig_pitch
    assert struct.unpack_from(">H", ping, 66)[0] == orig_roll
    assert ping[256:] == matched[256:2176]


def test_read_beam_profiles():
    """Extract range and intensity arrays from 83P ping data."""
    import numpy as np
    from cosma.p83_format import read_beam_profiles
    num_beams = 240
    ping_data = bytearray(256 + num_beams * 4)
    ping_data[0:3] = b'83P'
    struct.pack_into('>H', ping_data, 4, len(ping_data))
    struct.pack_into('>H', ping_data, 70, num_beams)
    struct.pack_into('>H', ping_data, 72, 500)
    ping_data[117] = 1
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


def test_read_header_lat_lon_from_real_file():
    """83P header contains NMEA-style lat/lon that matches IGX nav data."""
    real_83p = pathlib.Path("exemple IGX/20250908-144945-0002.83P")
    if not real_83p.exists():
        import pytest
        pytest.skip("Real 83P file not available")
    data = real_83p.read_bytes()
    hdr = read_ping_header(data)
    assert abs(hdr.lat - 55.4460232) < 1e-5
    assert abs(hdr.lon - 8.4085323) < 1e-5


def test_read_header_lat_lon_synthetic():
    """Parse NMEA-style lat/lon from a synthetic 83P header."""
    ping_data = bytearray(256 + 480 * 4)
    ping_data[0:3] = b'83P'
    ping_data[3] = 12
    struct.pack_into('>H', ping_data, 4, len(ping_data))
    struct.pack_into('>H', ping_data, 70, 480)
    lat_str = b'48.51.12345 N'
    lon_str = b'002.17.98765 W'
    ping_data[33:33 + len(lat_str)] = lat_str
    ping_data[48:48 + len(lon_str)] = lon_str
    hdr = read_ping_header(ping_data)
    expected_lat = 48 + 51.12345 / 60.0
    expected_lon = -(2 + 17.98765 / 60.0)
    assert abs(hdr.lat - expected_lat) < 1e-6
    assert abs(hdr.lon - expected_lon) < 1e-6


def test_read_header_lat_lon_empty():
    """When lat/lon fields are null bytes, lat and lon are 0.0."""
    ping_data = bytearray(256 + 240 * 4)
    ping_data[0:3] = b'83P'
    ping_data[3] = 12
    struct.pack_into('>H', ping_data, 4, len(ping_data))
    struct.pack_into('>H', ping_data, 70, 240)
    hdr = read_ping_header(ping_data)
    assert hdr.lat == 0.0
    assert hdr.lon == 0.0


def test_read_beam_profiles_no_intensity():
    """When intensity_included=0, intensities are all zeros."""
    import numpy as np
    from cosma.p83_format import read_beam_profiles
    num_beams = 240
    ping_data = bytearray(256 + num_beams * 2)
    ping_data[0:3] = b'83P'
    struct.pack_into('>H', ping_data, 4, len(ping_data))
    struct.pack_into('>H', ping_data, 70, num_beams)
    ping_data[117] = 0
    for b in range(num_beams):
        struct.pack_into('>H', ping_data, 256 + b * 2, 500)
    hdr = read_ping_header(ping_data, 0)
    ranges, intensities = read_beam_profiles(bytes(ping_data), hdr)
    assert len(ranges) == 240
    assert all(intensities == 0)
