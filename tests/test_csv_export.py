import struct
import csv
from pathlib import Path


def _make_igx_ping(igx_data, ping_index, igx_ping_size, lat, lon, heading,
                   course=0.0, pitch=1.0, roll=1.0):
    off = ping_index * igx_ping_size
    igx_data[off:off + 3] = b'IGX'
    struct.pack_into('<I', igx_data, off + 4, igx_ping_size)
    igx_data[off + 10:off + 28] = b"08092025153020355" + b"0"
    struct.pack_into('<d', igx_data, off + 394, lat)
    struct.pack_into('<d', igx_data, off + 402, lon)
    struct.pack_into('<f', igx_data, off + 414, course)
    struct.pack_into('<f', igx_data, off + 418, heading)
    struct.pack_into('<f', igx_data, off + 422, pitch)
    struct.pack_into('<f', igx_data, off + 426, roll)


def _make_p83_ping(p83_data, ping_index, p83_ping_size, num_beams, range_val=5000, intensity_val=128):
    off = ping_index * p83_ping_size
    p83_data[off:off + 3] = b'83P'
    struct.pack_into('>H', p83_data, off + 4, p83_ping_size)
    struct.pack_into('>H', p83_data, off + 70, num_beams)
    struct.pack_into('>H', p83_data, off + 72, 500)
    struct.pack_into('>H', p83_data, off + 85, 2)  # 2mm resolution
    struct.pack_into('>H', p83_data, off + 76, 15000)  # start angle 150°
    p83_data[off + 78] = 100  # increment 1°
    p83_data[off + 117] = 1  # intensity included
    for b in range(num_beams):
        struct.pack_into('>H', p83_data, off + 256 + b * 2, range_val)
        struct.pack_into('>H', p83_data, off + 256 + num_beams * 2 + b * 2, intensity_val)


def test_export_csv_basic(tmp_path):
    """Export CSV from synthetic IGX + 83P pair."""
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    num_beams = 3
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(igx_ping_size * 2)
    for i in range(2):
        _make_igx_ping(igx_data, i, igx_ping_size, 48.0, -3.0, 90.0)

    p83_data = bytearray(p83_ping_size * 2)
    for i in range(2):
        _make_p83_ping(p83_data, i, p83_ping_size, num_beams)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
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


def test_export_skips_no_gps_but_keeps_equator(tmp_path):
    """Ping with lat=0 AND lon=0 is skipped. Ping with lat=0, lon!=0 is kept."""
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(igx_ping_size * 3)
    _make_igx_ping(igx_data, 0, igx_ping_size, 0.0, 0.0, 90.0)   # no GPS → skip
    _make_igx_ping(igx_data, 1, igx_ping_size, 0.0, 10.0, 90.0)  # equator → keep
    _make_igx_ping(igx_data, 2, igx_ping_size, 48.0, -3.0, 90.0) # normal → keep

    p83_data = bytearray(p83_ping_size * 3)
    for i in range(3):
        _make_p83_ping(p83_data, i, p83_ping_size, num_beams)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(igx_path, p83_path, out_path)
    assert stats.skipped_no_gps == 1
    assert stats.processed_pings == 2


def test_export_skips_no_heading(tmp_path):
    """Ping with heading=0 AND course=0 → skipped."""
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(igx_ping_size * 2)
    _make_igx_ping(igx_data, 0, igx_ping_size, 48.0, -3.0, 0.0)   # heading=0, course=0 → skip
    _make_igx_ping(igx_data, 1, igx_ping_size, 48.0, -3.0, 90.0)  # heading=90 → keep

    p83_data = bytearray(p83_ping_size * 2)
    for i in range(2):
        _make_p83_ping(p83_data, i, p83_ping_size, num_beams)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(igx_path, p83_path, out_path)
    assert stats.skipped_no_heading == 1
    assert stats.processed_pings == 1


def test_export_ping_count_mismatch(tmp_path):
    """IGX has 3 pings, 83P has 2. Process 2, no crash."""
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(igx_ping_size * 3)
    for i in range(3):
        _make_igx_ping(igx_data, i, igx_ping_size, 48.0, -3.0, 90.0)

    p83_data = bytearray(p83_ping_size * 2)
    for i in range(2):
        _make_p83_ping(p83_data, i, p83_ping_size, num_beams)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(igx_path, p83_path, out_path)
    assert stats.total_pings == 2  # min(3, 2)
    assert stats.processed_pings == 2
    assert stats.igx_total == 3
    assert stats.p83_total == 2


def test_export_course_fallback(tmp_path):
    """heading=0, course=90 → use course as heading fallback, ping processed not skipped."""
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(igx_ping_size * 2)
    _make_igx_ping(igx_data, 0, igx_ping_size, 48.0, -3.0, heading=0.0, course=90.0)
    _make_igx_ping(igx_data, 1, igx_ping_size, 48.0, -3.0, heading=0.0, course=0.0)

    p83_data = bytearray(p83_ping_size * 2)
    for i in range(2):
        _make_p83_ping(p83_data, i, p83_ping_size, num_beams)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(igx_path, p83_path, out_path)
    assert stats.heading_from_course == 1
    assert stats.processed_pings == 1
    assert stats.skipped_no_heading == 1


def test_export_mismatch_warning(tmp_path, caplog):
    """Ping count mismatch logs a warning."""
    import logging
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(igx_ping_size * 3)
    for i in range(3):
        _make_igx_ping(igx_data, i, igx_ping_size, 48.0, -3.0, 90.0)

    p83_data = bytearray(p83_ping_size * 2)
    for i in range(2):
        _make_p83_ping(p83_data, i, p83_ping_size, num_beams)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    with caplog.at_level(logging.WARNING, logger="cosma.csv_export"):
        stats = export_georeferenced_csv(igx_path, p83_path, out_path)

    assert stats.igx_total == 3
    assert stats.p83_total == 2
    assert "mismatch" in caplog.text.lower()


def test_export_skip_no_attitude(tmp_path):
    """skip_no_attitude=True skips pings with pitch=0 AND roll=0, counted in stats."""
    from cosma.csv_export import export_georeferenced_csv
    igx_ping_size = 39312
    num_beams = 1
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(igx_ping_size * 2)
    _make_igx_ping(igx_data, 0, igx_ping_size, 48.0, -3.0, 90.0, pitch=0.0, roll=0.0)
    _make_igx_ping(igx_data, 1, igx_ping_size, 48.0, -3.0, 90.0, pitch=5.0, roll=2.0)

    p83_data = bytearray(p83_ping_size * 2)
    for i in range(2):
        _make_p83_ping(p83_data, i, p83_ping_size, num_beams)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    out_path = tmp_path / "output.csv"

    stats = export_georeferenced_csv(igx_path, p83_path, out_path, skip_no_attitude=True)
    assert stats.skipped_no_attitude == 1
    assert stats.processed_pings == 1
