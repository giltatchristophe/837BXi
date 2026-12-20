"""Tests for the point cloud builder."""
import struct
import numpy as np


def _make_test_83p(tmp_path, num_pings=2, num_beams=3,
                   lat=48.0, lon=-3.0, heading=90.0):
    """Create a minimal synthetic 83P file with NMEA lat/lon in header."""
    p83_ping_size = 256 + num_beams * 4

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

    p83_data = bytearray(p83_ping_size * num_pings)
    for i in range(num_pings):
        off = i * p83_ping_size
        p83_data[off:off + 3] = b'83P'
        p83_data[off + 3] = 12
        struct.pack_into('>H', p83_data, off + 4, p83_ping_size)
        struct.pack_into('>H', p83_data, off + 70, num_beams)
        struct.pack_into('>H', p83_data, off + 72, 500)
        struct.pack_into('>H', p83_data, off + 85, 2)
        struct.pack_into('>H', p83_data, off + 76, 15000)
        p83_data[off + 78] = 100
        p83_data[off + 117] = 1

        # NMEA lat/lon
        lat_bytes = _to_nmea_lat(lat)
        lon_bytes = _to_nmea_lon(lon)
        p83_data[off + 33:off + 33 + len(lat_bytes)] = lat_bytes
        p83_data[off + 48:off + 48 + len(lon_bytes)] = lon_bytes

        # heading (valid flag + value)
        heading_raw = int(heading * 10) | 0x8000
        struct.pack_into('>H', p83_data, off + 68, heading_raw)
        # pitch/roll valid with 0 deg (= raw 900 | 0x8000)
        struct.pack_into('>H', p83_data, off + 64, 900 | 0x8000)
        struct.pack_into('>H', p83_data, off + 66, 900 | 0x8000)

        for b in range(num_beams):
            struct.pack_into('>H', p83_data, off + 256 + b * 2, 5000)
            struct.pack_into('>H', p83_data, off + 256 + num_beams * 2 + b * 2, 128)

    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    return p83_path


def test_build_cloud_basic(tmp_path):
    from cosma.postproc.cloud_builder import build_cloud
    p83_path = _make_test_83p(tmp_path, num_pings=2, num_beams=3)
    cloud = build_cloud(p83_path)
    assert cloud.east.dtype == np.float32
    assert cloud.num_pings == 2
    assert cloud.num_beams == 3
    assert len(cloud.east) <= 6
    assert len(cloud.east) == len(cloud.depth)
    assert len(cloud.ping_indices) == len(cloud.east)


def test_cloud_builder_decimation(tmp_path):
    """Large cloud is decimated to max_points."""
    from cosma.postproc.cloud_builder import build_cloud
    p83_path = _make_test_83p(tmp_path, num_pings=10, num_beams=100)
    cloud = build_cloud(p83_path, max_points=200)
    assert len(cloud.east) <= 200
