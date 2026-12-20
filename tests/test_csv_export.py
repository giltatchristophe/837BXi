import struct
import csv
from pathlib import Path


def _to_nmea_lat(lat_val):
    hem = 'N' if lat_val >= 0 else 'S'
    lat_val = abs(lat_val)
    deg = int(lat_val)
    minutes = (lat_val - deg) * 60.0
    return f"{deg:02d}.{minutes:08.5f} {hem}".encode('ascii')


def _to_nmea_lon(lon_val):
    hem = 'E' if lon_val >= 0 else 'W'
    lon_val = abs(lon_val)
    deg = int(lon_val)
    minutes = (lon_val - deg) * 60.0
    return f"{deg:03d}.{minutes:08.5f} {hem}".encode('ascii')


def _make_p83_ping(p83_data, ping_index, p83_ping_size, num_beams,
                   lat=48.0, lon=-3.0, heading=90.0, course=0.0,
                   pitch=1.0, roll=1.0, range_val=5000, intensity_val=128):
    off = ping_index * p83_ping_size
    p83_data[off:off + 3] = b'83P'
    p83_data[off + 3] = 12
    struct.pack_into('>H', p83_data, off + 4, p83_ping_size)

    # Date/time
    date_bytes = b'08-SEP-2025'
    time_bytes = b'15:30:20'
    p83_data[off + 8:off + 8 + len(date_bytes)] = date_bytes
    p83_data[off + 20:off + 20 + len(time_bytes)] = time_bytes

    # NMEA lat/lon
    lat_bytes = _to_nmea_lat(lat)
    lon_bytes = _to_nmea_lon(lon)
    p83_data[off + 33:off + 33 + len(lat_bytes)] = lat_bytes
    p83_data[off + 48:off + 48 + len(lon_bytes)] = lon_bytes

    # Course
    struct.pack_into('>H', p83_data, off + 62, int(round(course * 10)) % 3600)

    # Pitch/roll with valid flags
    pitch_valid = pitch != 0.0
    roll_valid = roll != 0.0
    pitch_raw = int(round((pitch + 90.0) * 10))
    if pitch_valid:
        pitch_raw |= 0x8000
    roll_raw = int(round((roll + 90.0) * 10))
    if roll_valid:
        roll_raw |= 0x8000
    struct.pack_into('>H', p83_data, off + 64, pitch_raw)
    struct.pack_into('>H', p83_data, off + 66, roll_raw)

    # Heading with valid flag
    heading_valid = heading != 0.0
    heading_raw = int(round(heading * 10))
    if heading_valid:
        heading_raw |= 0x8000
    struct.pack_into('>H', p83_data, off + 68, heading_raw)

    struct.pack_into('>H', p83_data, off + 70, num_beams)
    struct.pack_into('>H', p83_data, off + 72, 500)
    struct.pack_into('>H', p83_data, off + 85, 2)
    struct.pack_into('>H', p83_data, off + 76, 15000)
    p83_data[off + 78] = 100
    p83_data[off + 117] = 1
    for b in range(num_beams):
        struct.pack_into('>H', p83_data, off + 256 + b * 2, range_val)
        struct.pack_into('>H', p83_data, off + 256 + num_beams * 2 + b * 2, intensity_val)


def test_export_csv_basic(tmp_path):
    """Export CSV from synthetic 83P file."""
    from cosma.csv_export import export_georeferenced_csv
    num_beams = 3
    p83_ping_size = 256 + num_beams * 4

    p83_data = bytearray(p83_ping_size * 2)
    for i in range(2):
        _make_p83_ping(p83_data, i, p83_ping_size, num_beams)

    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(p83_path, out_path)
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


def test_export_skips_no_gps_but_keeps_equator(tmp_path):
    """Ping with lat=0 AND lon=0 is skipped. Ping with lat=0, lon!=0 is kept."""
    from cosma.csv_export import export_georeferenced_csv
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    p83_data = bytearray(p83_ping_size * 3)
    _make_p83_ping(p83_data, 0, p83_ping_size, num_beams, lat=0.0, lon=0.0)
    _make_p83_ping(p83_data, 1, p83_ping_size, num_beams, lat=0.0, lon=10.0)
    _make_p83_ping(p83_data, 2, p83_ping_size, num_beams, lat=48.0, lon=-3.0)

    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(p83_path, out_path)
    assert stats.skipped_no_gps == 1
    assert stats.processed_pings == 2


def test_export_skips_no_heading(tmp_path):
    """Ping with heading=0 AND course=0 → skipped."""
    from cosma.csv_export import export_georeferenced_csv
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    p83_data = bytearray(p83_ping_size * 2)
    _make_p83_ping(p83_data, 0, p83_ping_size, num_beams, heading=0.0, course=0.0)
    _make_p83_ping(p83_data, 1, p83_ping_size, num_beams, heading=90.0)

    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(p83_path, out_path)
    assert stats.skipped_no_heading == 1
    assert stats.processed_pings == 1


def test_export_course_fallback(tmp_path):
    """heading=0, course=90 → use course as heading fallback, ping processed not skipped."""
    from cosma.csv_export import export_georeferenced_csv
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    p83_data = bytearray(p83_ping_size * 2)
    _make_p83_ping(p83_data, 0, p83_ping_size, num_beams, heading=0.0, course=90.0)
    _make_p83_ping(p83_data, 1, p83_ping_size, num_beams, heading=0.0, course=0.0)

    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(p83_path, out_path)
    assert stats.heading_from_course == 1
    assert stats.processed_pings == 1
    assert stats.skipped_no_heading == 1


def test_export_skip_no_attitude(tmp_path):
    """skip_no_attitude=True skips pings with pitch=0 AND roll=0, counted in stats."""
    from cosma.csv_export import export_georeferenced_csv
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    p83_data = bytearray(p83_ping_size * 2)
    _make_p83_ping(p83_data, 0, p83_ping_size, num_beams, pitch=0.0, roll=0.0)
    _make_p83_ping(p83_data, 1, p83_ping_size, num_beams, pitch=5.0, roll=2.0)

    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(p83_path, out_path, skip_no_attitude=True)
    assert stats.skipped_no_attitude == 1
    assert stats.processed_pings == 1
