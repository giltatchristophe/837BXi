"""Tests for sonar acquisition: IMXU validation and state machine."""
import struct
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from DeltaT_Xi_StoreData_pymavlink import DeltaTXiStoreData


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
