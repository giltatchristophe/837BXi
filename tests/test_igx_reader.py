import pathlib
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
