import struct
import pathlib
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Iterator, Tuple

logger = logging.getLogger(__name__)

IGX_PING_SIZE = 39312


@dataclass
class IGXNavData:
    lat: float
    lon: float
    speed_kn: float
    course_deg: float
    heading_deg: float
    pitch_deg: float
    roll_deg: float
    heave_m: float
    sound_velocity_mps: float
    status_byte_3: int
    ping_number: int
    timestamp: datetime = datetime(1970, 1, 1)

    @property
    def gps_valid(self) -> bool:
        return bool(self.status_byte_3 & 0x01)

    @property
    def prh_valid(self) -> bool:
        return bool(self.status_byte_3 & 0x02)

    @property
    def hdt_valid(self) -> bool:
        return bool(self.status_byte_3 & 0x08)


def read_ping_timestamp(data: bytes, offset: int = 0) -> datetime:
    raw = data[offset + 10:offset + 28]
    try:
        s = raw.decode('ascii')
        day = int(s[0:2])
        month = int(s[2:4])
        year = int(s[4:8])
        hour = int(s[8:10])
        minute = int(s[10:12])
        second = int(s[12:14])
        ms = int(s[14:17])
        return datetime(year, month, day, hour, minute, second, ms * 1000)
    except (ValueError, UnicodeDecodeError):
        logger.warning("Malformed IGX timestamp at offset %d: %r", offset, raw)
        return datetime(1970, 1, 1)


def read_ping_nav(data: bytes, offset: int = 0) -> IGXNavData:
    status_byte_3 = data[offset + 65]
    ping_number = struct.unpack_from('<I', data, offset + 377)[0]
    sv = struct.unpack_from('<f', data, offset + 386)[0]
    lat = struct.unpack_from('<d', data, offset + 394)[0]
    lon = struct.unpack_from('<d', data, offset + 402)[0]
    speed = struct.unpack_from('<f', data, offset + 410)[0]
    course = struct.unpack_from('<f', data, offset + 414)[0]
    heading = struct.unpack_from('<f', data, offset + 418)[0]
    pitch = struct.unpack_from('<f', data, offset + 422)[0]
    roll = struct.unpack_from('<f', data, offset + 426)[0]
    heave = struct.unpack_from('<f', data, offset + 430)[0]

    ts = read_ping_timestamp(data, offset)

    return IGXNavData(
        lat=lat,
        lon=lon,
        speed_kn=speed,
        course_deg=course,
        heading_deg=heading,
        pitch_deg=pitch,
        roll_deg=roll,
        heave_m=heave,
        sound_velocity_mps=sv,
        status_byte_3=status_byte_3,
        ping_number=ping_number,
        timestamp=ts,
    )


def iterate_pings(filepath: pathlib.Path) -> Iterator[Tuple[int, IGXNavData]]:
    data = filepath.read_bytes()
    offset = 0
    ping_index = 0
    while offset + 8 <= len(data):
        if data[offset:offset + 3] != b'IGX':
            break
        ping_size = struct.unpack_from('<I', data, offset + 4)[0]
        if ping_size < 434 or offset + ping_size > len(data):
            break
        nav = read_ping_nav(data, offset)
        yield (ping_index, nav)
        offset += ping_size
        ping_index += 1
