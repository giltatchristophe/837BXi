"""Tests for pymavlink_data.py single-pass message collection."""

import collections
import time
import math
import threading
from types import SimpleNamespace

import pytest

from pymavlink_data import PymavlinkDataCollector


# --- Mock MAVLink infrastructure ---

def _make_msg(msg_type, **fields):
    ns = SimpleNamespace(**fields)
    ns.get_type = lambda: msg_type
    return ns


def make_heartbeat():
    return _make_msg('HEARTBEAT', type=0, autopilot=0, base_mode=0,
                     custom_mode=0, system_status=0, mavlink_version=3)


def make_global_position_int(lat=450416740, lon=23274120, alt=0,
                              relative_alt=0, vx=0, vy=0, vz=0, hdg=14200):
    return _make_msg('GLOBAL_POSITION_INT',
                     lat=lat, lon=lon, alt=alt, relative_alt=relative_alt,
                     vx=vx, vy=vy, vz=vz, hdg=hdg)


def make_attitude(roll=0.1, pitch=-0.05, yaw=2.4, rollspeed=0, pitchspeed=0,
                  yawspeed=0, time_boot_ms=0):
    return _make_msg('ATTITUDE', roll=roll, pitch=pitch, yaw=yaw,
                     rollspeed=rollspeed, pitchspeed=pitchspeed,
                     yawspeed=yawspeed, time_boot_ms=time_boot_ms)


def make_gps_raw_int(lat=450416740, lon=23274120, alt=0, vel=200,
                     cog=18000, fix_type=3, satellites_visible=10,
                     eph=100, epv=100):
    return _make_msg('GPS_RAW_INT', lat=lat, lon=lon, alt=alt, vel=vel,
                     cog=cog, fix_type=fix_type,
                     satellites_visible=satellites_visible,
                     eph=eph, epv=epv)


class MockMavConnection:
    """Simulates mavutil.mavlink_connection for testing."""

    def __init__(self, messages):
        self._messages = list(messages)
        self._pos = 0

    def recv_match(self, type=None, blocking=False, timeout=None):
        if type is None:
            if self._pos < len(self._messages):
                msg = self._messages[self._pos]
                self._pos += 1
                return msg
            return None
        while self._pos < len(self._messages):
            msg = self._messages[self._pos]
            self._pos += 1
            if msg.get_type() == type:
                return msg
        return None

    def close(self):
        pass


def make_collector(messages):
    """Build a PymavlinkDataCollector with injected mock connection."""
    collector = PymavlinkDataCollector.__new__(PymavlinkDataCollector)
    collector.mav = MockMavConnection(messages)
    collector.connected = True
    collector._data_lock = threading.Lock()
    collector.last_gps_data = {
        'lat': 0.0, 'lon': 0.0, 'alt': 0.0,
        'heading': 0.0, 'heading_valid': False,
        'speed': 0.0, 'course': 0.0,
        'timestamp': 0.0,
    }
    collector.last_attitude_data = {
        'roll': 0.0, 'pitch': 0.0, 'yaw': 0.0,
        'timestamp': 0.0,
    }
    collector._last_heartbeat_time = time.time()
    collector._prefer_global_pos = False
    collector._last_cog = 0.0
    collector._nav_buffer = collections.deque(maxlen=50)
    collector.collection_rate_hz = 5.0
    collector._collection_running = False
    collector._collection_thread = None
    collector._stop_event = threading.Event()
    return collector


# --- Tests ---

class TestAttitudeCollection:
    def test_attitude_data_is_collected(self):
        """The old code starved ATTITUDE reads. After the fix, attitude must update."""
        msgs = []
        for _ in range(5):
            msgs.append(make_global_position_int(hdg=14200))
            msgs.append(make_attitude(roll=0.1, pitch=-0.05, yaw=2.4))
        collector = make_collector(msgs)
        collector._collect_all_data()
        attitude = collector.get_attitude_data()
        assert attitude['pitch'] != 0.0, "pitch must reflect ATTITUDE message"
        assert attitude['roll'] != 0.0, "roll must reflect ATTITUDE message"


class TestHeadingValid:
    def test_heading_valid_true_when_hdg_known(self):
        collector = make_collector([make_global_position_int(hdg=14200)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['heading'] == pytest.approx(142.0)
        assert gps['heading_valid'] is True

    def test_heading_valid_false_when_hdg_unknown(self):
        """hdg=65535 means unknown."""
        collector = make_collector([make_global_position_int(hdg=65535)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['heading'] == 0.0
        assert gps['heading_valid'] is False

    def test_gps_raw_int_heading_not_valid(self):
        """GPS_RAW_INT provides COG not heading."""
        collector = make_collector([make_gps_raw_int(cog=18000)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['course'] == pytest.approx(180.0)
        assert gps['heading_valid'] is False


class TestCourseSeparation:
    def test_course_independent_of_heading(self):
        """GLOBAL_POSITION_INT has no COG field. course defaults to 0.0."""
        collector = make_collector([make_global_position_int(hdg=14200)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['heading'] == pytest.approx(142.0)
        assert gps['course'] == 0.0

    def test_gps_raw_int_cog_used_for_course(self):
        """GPS_RAW_INT.cog -> course."""
        collector = make_collector([make_gps_raw_int(cog=18000)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['course'] == pytest.approx(180.0)


class TestGpsSourcePersistence:
    def test_global_pos_preferred_after_first_receipt(self):
        """I2: Once GLOBAL_POSITION_INT is seen, GPS_RAW_INT must not replace GPS data."""
        collector = make_collector([])
        collector.mav = MockMavConnection([make_global_position_int(lat=450000000, hdg=14200)])
        collector._collect_all_data()
        collector.mav = MockMavConnection([make_gps_raw_int(lat=460000000, cog=27000)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['lat'] == pytest.approx(45.0), "GPS_RAW_INT must NOT replace GLOBAL_POSITION_INT"
        assert gps['heading_valid'] is True, "heading_valid must persist"


class TestCogMerge:
    def test_cog_merged_when_global_pos_active(self):
        """I3: GPS_RAW_INT.cog populates course even when GLOBAL_POSITION_INT is the GPS source."""
        collector = make_collector([
            make_global_position_int(hdg=14200),
            make_gps_raw_int(cog=27000),
        ])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['heading'] == pytest.approx(142.0)
        assert gps['course'] == pytest.approx(270.0)

    def test_cog_works_alone(self):
        """RF4: GPS_RAW_INT.cog still works when no GLOBAL_POSITION_INT at all."""
        collector = make_collector([make_gps_raw_int(cog=9000)])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['course'] == pytest.approx(90.0)

    def test_cog_unknown_sentinel_ignored(self):
        """Review I1: cog=65535 (UINT16_MAX) means unknown — must not store 655.35."""
        collector = make_collector([
            make_global_position_int(hdg=14200),
            make_gps_raw_int(cog=65535),
        ])
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['course'] == pytest.approx(0.0), "Unknown COG must not write 655.35"


class TestTestConnection:
    def test_connection_does_not_consume_messages(self):
        """I4+RF5: test_connection must not call recv_match."""
        msgs = [make_heartbeat(), make_global_position_int(), make_attitude()]
        collector = make_collector(msgs)
        collector._last_heartbeat_time = time.time()
        result = collector.test_connection()
        assert result is True
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['lat'] != 0.0, "Messages must not have been consumed by test_connection"


class TestIsConnected:
    def test_is_connected_does_not_consume_messages(self):
        """M4: is_connected must not call recv_match."""
        msgs = [make_global_position_int(lat=450000000)]
        collector = make_collector(msgs)
        collector._last_heartbeat_time = time.time()
        assert collector.is_connected() is True
        collector._collect_all_data()
        gps = collector.get_gps_data()
        assert gps['lat'] == pytest.approx(45.0)


class TestNavBuffer:
    def test_buffer_populated_after_drain(self):
        collector = make_collector([make_global_position_int(), make_attitude()])
        collector._collect_all_data()
        assert len(collector._nav_buffer) >= 1

    def test_buffer_maxlen_enforced(self):
        collector = make_collector([])
        for _ in range(60):
            collector.mav = MockMavConnection([make_global_position_int(), make_attitude()])
            collector._collect_all_data()
        assert len(collector._nav_buffer) <= 50

    def test_nearest_timestamp_selection(self):
        """Nav sample closest in monotonic time is returned."""
        collector = make_collector([])
        import collections as _collections
        collector._nav_buffer = _collections.deque(maxlen=50)
        for i, mono in enumerate([10.0, 10.2, 10.4]):
            collector._nav_buffer.append({
                'gps': {'lat': float(i), 'lon': 0.0, 'alt': 0.0, 'heading': 0.0,
                        'heading_valid': False, 'speed': 0.0, 'course': 0.0, 'timestamp': mono},
                'attitude': {'roll': 0.0, 'pitch': 0.0, 'yaw': 0.0, 'timestamp': mono},
                'mono': mono, 'wall': mono + 1000.0,
            })
        result = collector.get_nav_for_ping(10.15)
        assert result['gps']['lat'] == pytest.approx(1.0), "Should pick sample at mono=10.2"

    def test_empty_buffer_returns_latest(self):
        """RF1: Empty buffer must return latest cached, not crash."""
        collector = make_collector([make_global_position_int(lat=450000000)])
        collector._collect_all_data()
        collector._nav_buffer.clear()
        result = collector.get_nav_for_ping(99.0)
        assert result['gps']['lat'] == pytest.approx(45.0)


class TestCombinedData:
    def test_combined_data_age_non_negative(self):
        msgs = [make_global_position_int(), make_attitude()]
        collector = make_collector(msgs)
        collector._collect_all_data()
        combined = collector.get_combined_data()
        assert combined['gps_age'] >= 0.0
        assert combined['attitude_age'] >= 0.0
