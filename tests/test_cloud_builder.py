"""Tests for the point cloud builder."""
import struct
import numpy as np

IGX_PING_SIZE = 39312


def _make_test_files(tmp_path, num_pings=2, num_beams=3,
                     lat=48.0, lon=-3.0, heading=90.0):
    """Create minimal synthetic IGX + 83P file pair."""
    p83_ping_size = 256 + num_beams * 4

    igx_data = bytearray(IGX_PING_SIZE * num_pings)
    for i in range(num_pings):
        off = i * IGX_PING_SIZE
        igx_data[off:off + 3] = b'IGX'
        struct.pack_into('<I', igx_data, off + 4, IGX_PING_SIZE)
        igx_data[off + 10:off + 28] = b"08092025153020355" + b"0"
        struct.pack_into('<d', igx_data, off + 394, lat)
        struct.pack_into('<d', igx_data, off + 402, lon)
        struct.pack_into('<f', igx_data, off + 418, heading)
        struct.pack_into('<f', igx_data, off + 422, 1.0)
        struct.pack_into('<f', igx_data, off + 426, 1.0)

    p83_data = bytearray(p83_ping_size * num_pings)
    for i in range(num_pings):
        off = i * p83_ping_size
        p83_data[off:off + 3] = b'83P'
        struct.pack_into('>H', p83_data, off + 4, p83_ping_size)
        struct.pack_into('>H', p83_data, off + 70, num_beams)
        struct.pack_into('>H', p83_data, off + 72, 500)
        struct.pack_into('>H', p83_data, off + 85, 2)
        struct.pack_into('>H', p83_data, off + 76, 15000)
        p83_data[off + 78] = 100
        p83_data[off + 117] = 1
        for b in range(num_beams):
            struct.pack_into('>H', p83_data, off + 256 + b * 2, 5000)
            struct.pack_into('>H', p83_data, off + 256 + num_beams * 2 + b * 2, 128)

    igx_path = tmp_path / "test.IGX"
    igx_path.write_bytes(bytes(igx_data))
    p83_path = tmp_path / "test.83P"
    p83_path.write_bytes(bytes(p83_data))
    return igx_path, p83_path


def test_build_cloud_basic(tmp_path):
    from cosma.postproc.cloud_builder import build_cloud
    igx_path, p83_path = _make_test_files(tmp_path, num_pings=2, num_beams=3)
    cloud = build_cloud(igx_path, p83_path)
    assert cloud.east.dtype == np.float32
    assert cloud.num_pings == 2
    assert cloud.num_beams == 3
    assert len(cloud.east) <= 6
    assert len(cloud.east) == len(cloud.depth)
    assert len(cloud.ping_indices) == len(cloud.east)


def test_cloud_builder_decimation(tmp_path):
    """Large cloud is decimated to max_points."""
    from cosma.postproc.cloud_builder import build_cloud
    igx_path, p83_path = _make_test_files(tmp_path, num_pings=10, num_beams=100)
    cloud = build_cloud(igx_path, p83_path, max_points=200)
    assert len(cloud.east) <= 200
