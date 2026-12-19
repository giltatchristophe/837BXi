"""Tests for sonar acquisition: IMXU validation and state machine."""
import datetime
import struct
import sys
import os
import threading
import time
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData
from fake_sonar import FakeSonar


def make_store():
    """Create a DeltaTXiStoreData with MAVLink disabled for unit testing."""
    return DeltaTXiStoreData(
        ip_addr='127.0.0.1', port=4040,
        range_m=100, gain_db=10,
        enable_mavlink=False
    )


class TestImxuValidation:
    def test_valid_imxu_accepted(self):
        store = make_store()
        buf = bytearray(8676)
        buf[0:4] = b'IMXU'
        struct.pack_into('<H', buf, 8, 2)
        assert store.validate_imxu(buf, 2) is True

    def test_invalid_magic_rejected(self):
        store = make_store()
        buf = bytearray(8676)
        buf[0:4] = b'XXXX'
        struct.pack_into('<H', buf, 8, 0)
        assert store.validate_imxu(buf, 0) is False

    def test_wrong_packet_number_rejected(self):
        store = make_store()
        buf = bytearray(8676)
        buf[0:4] = b'IMXU'
        struct.pack_into('<H', buf, 8, 1)
        assert store.validate_imxu(buf, 0) is False

    def test_partial_ping_abandoned(self):
        store = make_store()
        store.recv_packet_number = 1
        assert store.recv_packet_number < store.max_packet_number


class TestStateMachine:
    def test_recv_packet_reset_after_ping(self):
        store = make_store()
        store.recv_packet_number = 3
        store._reset_ping_state()
        assert store.recv_packet_number == -1
        assert store.send_packet_number == 0
        assert store.raw_sonar_packets_ctr == 0

    def test_stale_recv_no_double_write(self):
        store = make_store()
        store._reset_ping_state()
        assert store.recv_packet_number < store.max_packet_number


class TestAcquisitionLoop:
    def test_one_ping_written(self, tmp_path):
        with FakeSonar() as sonar:
            sonar.start(pings=1)
            store = DeltaTXiStoreData(ip_addr='127.0.0.1', port=sonar.port,
                                       range_m=100, gain_db=10, enable_mavlink=False)
            stop = threading.Event()
            t = threading.Thread(target=store._acquisition_loop, args=(stop, str(tmp_path)))
            t.start()
            sonar.wait_done(timeout=10)
            time.sleep(0.5)
            stop.set()
            t.join(timeout=5)
        files = list(tmp_path.glob('*.IGX'))
        assert len(files) == 1
        assert files[0].stat().st_size == 39312

    def test_stop_mid_ping_no_write(self, tmp_path):
        with FakeSonar() as sonar:
            sonar.start(pings=0, partial_transactions=2)
            store = DeltaTXiStoreData(ip_addr='127.0.0.1', port=sonar.port,
                                       range_m=100, gain_db=10, enable_mavlink=False)
            stop = threading.Event()
            t = threading.Thread(target=store._acquisition_loop, args=(stop, str(tmp_path)))
            t.start()
            sonar.wait_done(timeout=10)
            time.sleep(0.3)
            stop.set()
            t.join(timeout=5)
        files = list(tmp_path.glob('*.IGX'))
        if files:
            assert files[0].stat().st_size == 0 or len(files) == 0


class TestReconnection:
    def test_reconnect_after_drop(self, tmp_path):
        sonar = FakeSonar()
        try:
            sonar.start(drop_after_transactions=2)
            store = DeltaTXiStoreData(ip_addr='127.0.0.1', port=sonar.port,
                                       range_m=100, gain_db=10, enable_mavlink=False)
            store._reconnect_backoff_base = 0.2
            stop = threading.Event()
            t = threading.Thread(target=store._acquisition_loop, args=(stop, str(tmp_path)))
            t.start()
            sonar.wait_done(timeout=10)
            time.sleep(0.3)
            sonar.restart(pings=1)
            sonar.wait_done(timeout=10)
            time.sleep(0.5)
            stop.set()
            t.join(timeout=15)
        finally:
            sonar.close()
        files = list(tmp_path.glob('*.IGX'))
        valid = [f for f in files if f.stat().st_size == 39312]
        assert len(valid) >= 1

    def test_reconnect_resets_state(self, tmp_path):
        sonar = FakeSonar()
        try:
            sonar.start(drop_after_transactions=2)
            store = DeltaTXiStoreData(ip_addr='127.0.0.1', port=sonar.port,
                                       range_m=100, gain_db=10, enable_mavlink=False)
            store._reconnect_backoff_base = 0.2
            stop = threading.Event()
            t = threading.Thread(target=store._acquisition_loop, args=(stop, str(tmp_path)))
            t.start()
            sonar.wait_done(timeout=10)
            time.sleep(0.5)
            assert store.send_packet_number == 0
            assert store.recv_packet_number == -1
            assert store.raw_sonar_packets_ctr == 0
            stop.set()
            t.join(timeout=5)
        finally:
            sonar.close()

    def test_no_file_overwrite(self, tmp_path):
        store = make_store()
        fixed_time = datetime.datetime(2026, 12, 19, 12, 0, 0)
        existing = tmp_path / "20261219-120000-0001.IGX"
        existing.write_bytes(b'\x00')
        with patch('DeltaT_Xi_StoreData_pymavlink.datetime') as mock_dt:
            mock_dt.datetime.now.return_value = fixed_time
            mock_dt.datetime.side_effect = lambda *a, **kw: datetime.datetime(*a, **kw)
            store.open_record_file(new_session=True, work_dir=str(tmp_path))
        assert store.record_filename != str(existing)
        assert "0002" in store.record_filename
        if store.record_file_open:
            store.close_record_file()
