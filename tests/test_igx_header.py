"""Tests for IGX header fields: month, speed, Status Byte 3, legacy PRH."""

import struct
import io
import datetime
from unittest.mock import patch

import pytest


def build_test_header(now=None, lat=0.0, lon=0.0, heading=0.0,
                       heading_valid=False, pitch=0.0, roll=0.0,
                       speed_ms=0.0, course=0.0, gps_age=0.0,
                       attitude_age=0.0, attitude_timestamp=None):
    """Build a 2048-byte IGX header by calling the real writer with injected data."""
    from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData

    if now is None:
        now = datetime.datetime(2025, 8, 11, 17, 40, 22, 123000)
    if attitude_timestamp is None:
        attitude_timestamp = 1000.0 if attitude_age > 0.0 else 0.0

    with patch('DeltaT_Xi_StoreData_pymavlink.MAVLINK_AVAILABLE', False):
        store = DeltaTXiStoreData.__new__(DeltaTXiStoreData)
        store.ip_addr = "192.168.0.2"
        store.port = 4040
        store.range = 100
        store.gain = 5
        store.pulse_length = 1000
        store.filter = 1
        store.enable_mavlink = True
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
        store.record_filename = "test.IGX"
        store.current_gps_data = {
            'lat': lat, 'lon': lon, 'alt': 0.0,
            'heading': heading, 'heading_valid': heading_valid,
            'roll': roll, 'pitch': pitch,
            'speed': speed_ms, 'course': course, 'yaw': 0.0,
            'gps_age': gps_age, 'attitude_age': attitude_age,
            'attitude_timestamp': attitude_timestamp,
            'gps_timestamp': 1000.0 if gps_age > 0.0 else 0.0,
        }

        buf = io.BytesIO()
        store.record_file = buf
        store.record_file_open = True

        with patch('DeltaT_Xi_StoreData_pymavlink.datetime') as mock_dt:
            mock_dt.datetime.now.return_value = now
            mock_dt.datetime.side_effect = lambda *a, **kw: datetime.datetime(*a, **kw)
            store.write_ping_to_file()

        buf.seek(0)
        return buf.read()[:2048]


class TestMonthEncoding:
    def test_month_encoded_correctly_for_august(self):
        header = build_test_header(now=datetime.datetime(2025, 8, 11, 17, 40, 22))
        month_chars = chr(header[12]) + chr(header[13])
        assert month_chars == "08"

    def test_month_encoded_correctly_for_december(self):
        header = build_test_header(now=datetime.datetime(2025, 12, 1, 0, 0, 0))
        month_chars = chr(header[12]) + chr(header[13])
        assert month_chars == "12"


class TestSpeedConversion:
    def test_speed_converted_to_knots(self):
        header = build_test_header(speed_ms=2.0)
        speed_knots = struct.unpack_from('<f', header, 410)[0]
        assert speed_knots == pytest.approx(2.0 * 1.94384, abs=0.001)


class TestStatusByte3:
    def test_sb3_all_valid(self):
        header = build_test_header(
            lat=45.0, lon=2.3, heading=142.0, heading_valid=True,
            pitch=-1.5, roll=0.8, gps_age=0.5, attitude_age=0.5
        )
        sb3 = header[65]
        assert sb3 & 0x01, "GPS bit set"
        assert sb3 & 0x02, "PRH bit set"
        assert sb3 & 0x08, "HDT bit set"

    def test_sb3_gps_cleared_when_stale(self):
        header = build_test_header(
            lat=45.0, lon=2.3, heading=142.0, heading_valid=True,
            gps_age=10.0, attitude_age=0.5
        )
        sb3 = header[65]
        assert not (sb3 & 0x01), "GPS bit NOT set when gps_age > 5s"

    def test_sb3_prh_cleared_when_attitude_stale(self):
        header = build_test_header(
            lat=45.0, lon=2.3, heading=142.0, heading_valid=True,
            pitch=-1.5, roll=0.8, gps_age=0.5, attitude_age=5.0
        )
        sb3 = header[65]
        assert sb3 & 0x01, "GPS bit still set"
        assert not (sb3 & 0x02), "PRH NOT set when attitude stale"
        assert not (sb3 & 0x08), "HDT NOT set when attitude stale"

    def test_sb3_hdt_not_set_for_cog_only(self):
        """heading_valid=False means COG, not true heading."""
        header = build_test_header(
            lat=45.0, lon=2.3, heading=0.0, heading_valid=False,
            pitch=-1.5, roll=0.8, gps_age=0.5, attitude_age=0.5
        )
        sb3 = header[65]
        assert sb3 & 0x01, "GPS bit set"
        assert sb3 & 0x02, "PRH bit set (pitch/roll are valid)"
        assert not (sb3 & 0x08), "HDT NOT set — no true heading"

    def test_sb3_gps_not_set_at_null_island(self):
        header = build_test_header(lat=0.0, lon=0.0)
        assert not (header[65] & 0x01)


class TestLegacyPRH:
    def test_legacy_prh_positive_heading(self):
        header = build_test_header(heading=142.0, heading_valid=True,
                                    pitch=0.0, roll=0.0, attitude_age=0.5)
        assert header[446] == 4  # TSS1
        heading_raw = struct.unpack_from('<H', header, 451)[0]
        expected = int(142.0 * 65536 / 360.0)
        assert heading_raw == expected

    def test_legacy_prh_negative_pitch(self):
        header = build_test_header(pitch=-5.0, roll=3.0, heading=90.0,
                                    heading_valid=True, attitude_age=0.5)
        pitch_raw = struct.unpack_from('<H', header, 447)[0]
        expected = int(-5.0 * 65536 / 360.0 + 65536)
        assert pitch_raw == expected

    def test_legacy_prh_zeros_when_no_attitude(self):
        header = build_test_header(attitude_age=0.0, attitude_timestamp=0.0)
        assert header[446] == 0, "sensor type must be 0 when no attitude"


    def test_legacy_prh_nan_does_not_crash(self):
        """NaN heading must not crash the writer (C1 fix)."""
        header = build_test_header(
            heading=float('nan'), heading_valid=True,
            pitch=float('nan'), roll=0.0, attitude_age=0.5
        )
        assert header[446] == 0, "sensor type must be 0 when PRH skipped due to NaN"

    def test_legacy_prh_small_negative_values(self):
        """M5: Near-zero negative pitch (-0.1) must encode correctly, not wrap."""
        header = build_test_header(pitch=-0.1, roll=-0.1, heading=0.1,
                                    heading_valid=True, attitude_age=0.5)
        assert header[446] == 4  # TSS1
        pitch_raw = struct.unpack_from('<H', header, 447)[0]
        expected = int(-0.1 * 65536 / 360.0 + 65536)
        assert pitch_raw == expected


class TestUpdateGpsImuData:
    def test_course_not_overwritten_by_heading(self):
        """I6: update_gps_imu_data must not copy heading into course."""
        from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData
        from unittest.mock import MagicMock

        with patch('DeltaT_Xi_StoreData_pymavlink.MAVLINK_AVAILABLE', False):
            store = DeltaTXiStoreData.__new__(DeltaTXiStoreData)
            store.enable_mavlink = True
            store.current_gps_data = {
                'lat': 0.0, 'lon': 0.0, 'alt': 0.0,
                'heading': 0.0, 'heading_valid': False,
                'roll': 0.0, 'pitch': 0.0,
                'speed': 0.0, 'course': 0.0, 'yaw': 0.0,
            }
            mock_collector = MagicMock()
            mock_collector.get_combined_data.return_value = {
                'gps': {
                    'lat': 45.0, 'lon': 2.3, 'heading': 142.0,
                    'heading_valid': True, 'speed': 1.5, 'course': 180.0,
                    'timestamp': 1000.0,
                },
                'attitude': {
                    'roll': 0.5, 'pitch': -1.0, 'yaw': 140.0,
                    'timestamp': 1000.0,
                },
                'gps_age': 0.5,
                'attitude_age': 0.3,
            }
            store.pymavlink_collector = mock_collector
            store._ping_mono = 0.0
            store.update_gps_imu_data()
            assert store.current_gps_data['heading'] == 142.0
            assert store.current_gps_data['course'] == 180.0
            assert store.current_gps_data['pitch'] == -1.0
            assert store.current_gps_data['roll'] == 0.5


class TestExternalSensors:
    def test_no_external_sensor_data(self):
        header = build_test_header(heading=142.0, heading_valid=True)
        ext_len = struct.unpack_from('<I', header, 107)[0]
        assert ext_len == 0
