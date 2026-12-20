import pathlib
import struct
from cosma.igx_reader import read_ping_nav, iterate_pings, IGX_PING_SIZE

REF_IGX = pathlib.Path("exemple IGX/20250811-174022-0001.IGX")


def test_read_ping_nav_first_ping():
    data = REF_IGX.read_bytes()
    nav = read_ping_nav(data)
    assert abs(nav.lat - 45.0416745) < 1e-6
    assert abs(nav.lon - 2.3274119) < 1e-6
    assert abs(nav.heading_deg - 142.0) < 0.1
    assert abs(nav.course_deg - 142.0) < 0.1
    assert nav.status_byte_3 & 0x01
    assert nav.sound_velocity_mps == 1500.0


def test_iterate_pings_count():
    pings = list(iterate_pings(REF_IGX))
    assert len(pings) == 347
    _, last_nav = pings[-1]
    assert abs(last_nav.lat - 45.0416724) < 1e-5


def test_status_byte_flags():
    data = REF_IGX.read_bytes()
    nav = read_ping_nav(data)
    assert nav.gps_valid is True
    assert nav.prh_valid is False
    assert nav.hdt_valid is False


def test_read_ping_timestamp():
    """Bytes 10-27 contain ASCII DDMMYYYYHHMMSSmmm0."""
    data = bytearray(500)
    ts_str = b"08092025153020355" + b"0"
    data[10:28] = ts_str
    from cosma.igx_reader import read_ping_timestamp
    ts = read_ping_timestamp(data, 0)
    assert ts.year == 2025
    assert ts.month == 9
    assert ts.day == 8
    assert ts.hour == 15
    assert ts.minute == 30
    assert ts.second == 20
    assert ts.microsecond == 355000  # 355 ms


def test_igx_nav_data_has_timestamp(tmp_path):
    """iterate_pings yields IGXNavData with a timestamp field."""
    ping_size = 39312
    data = bytearray(ping_size)
    data[0:3] = b'IGX'
    struct.pack_into('<I', data, 4, ping_size)
    data[10:28] = b"08092025153020355" + b"0"
    struct.pack_into('<d', data, 394, 48.0)
    struct.pack_into('<d', data, 402, -3.0)
    tmp = tmp_path / "ts.IGX"
    tmp.write_bytes(bytes(data))
    pings = list(iterate_pings(tmp))
    assert pings[0][1].timestamp.month == 9


def test_iterate_pings_dynamic_size(tmp_path):
    """IGX files can have different ping sizes (39312 or 39348).
    iterate_pings must read total_bytes from the header, not use a constant."""
    ping_size = 39348
    data = bytearray(ping_size * 2)
    for i in range(2):
        off = i * ping_size
        data[off:off + 3] = b'IGX'
        struct.pack_into('<I', data, off + 4, ping_size)
        struct.pack_into('<d', data, off + 394, 48.0 + i * 0.001)
        struct.pack_into('<d', data, off + 402, -3.0)
    tmp = tmp_path / "dynamic.IGX"
    tmp.write_bytes(bytes(data))
    pings = list(iterate_pings(tmp))
    assert len(pings) == 2
    assert abs(pings[0][1].lat - 48.0) < 1e-6
    assert abs(pings[1][1].lat - 48.001) < 1e-6
