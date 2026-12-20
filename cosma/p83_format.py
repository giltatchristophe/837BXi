import struct
import pathlib
from datetime import datetime
import numpy as np
from dataclasses import dataclass
from typing import Iterator, Tuple

HEADER_SIZE = 256


@dataclass
class P83PingHeader:
    magic: bytes
    version: int
    total_bytes: int
    num_beams: int
    samples_per_beam: int
    sector_deg: int
    start_angle_raw: int
    angle_increment_raw: int
    acoustic_range_m: int
    frequency_khz: int
    sound_velocity_mps: float
    sv_valid: bool
    range_resolution_mm: int
    ping_number: int
    intensity_included: int
    sonar_type: int
    serial_number: int
    sample_rate: int
    speed_kn: float
    course_deg: float
    pitch_deg: float
    pitch_valid: bool
    roll_deg: float
    roll_valid: bool
    heading_deg: float
    heading_valid: bool
    heave_m: float
    ext_sensor_flags: int
    ext_pitch_deg: float
    ext_roll_deg: float
    ext_heading_deg: float
    lat: float
    lon: float
    timestamp: datetime


def _parse_nmea_coord(raw: bytes) -> float:
    text = raw.decode('ascii', errors='replace').strip('\x00').strip()
    if not text:
        return 0.0
    try:
        parts = text.split()
        if len(parts) < 2:
            return 0.0
        hemisphere = parts[-1]
        segs = parts[0].split('.')
        if len(segs) < 3:
            return 0.0
        deg = int(segs[0])
        minutes = float(segs[1] + '.' + segs[2])
        value = deg + minutes / 60.0
        if hemisphere in ('S', 'W'):
            value = -value
        return value
    except (ValueError, IndexError):
        return 0.0


def read_ping_header(data: bytes, offset: int = 0) -> P83PingHeader:
    magic = data[offset:offset + 3]
    version = data[offset + 3]
    total_bytes = struct.unpack_from('>H', data, offset + 4)[0]

    speed_raw = data[offset + 61]
    speed_kn = speed_raw / 10.0

    course_raw = struct.unpack_from('>H', data, offset + 62)[0]
    course_deg = course_raw / 10.0

    pitch_raw = struct.unpack_from('>H', data, offset + 64)[0]
    pitch_valid = bool(pitch_raw & 0x8000)
    pitch_deg = ((pitch_raw & 0x7FFF) / 10.0) - 90.0

    roll_raw = struct.unpack_from('>H', data, offset + 66)[0]
    roll_valid = bool(roll_raw & 0x8000)
    roll_deg = ((roll_raw & 0x7FFF) / 10.0) - 90.0

    heading_raw = struct.unpack_from('>H', data, offset + 68)[0]
    heading_valid = bool(heading_raw & 0x8000)
    heading_deg = (heading_raw & 0x7FFF) / 10.0

    num_beams = struct.unpack_from('>H', data, offset + 70)[0]
    samples_per_beam = struct.unpack_from('>H', data, offset + 72)[0]
    sector_deg = struct.unpack_from('>H', data, offset + 74)[0]
    start_angle_raw = struct.unpack_from('>H', data, offset + 76)[0]
    angle_increment_raw = data[offset + 78]
    acoustic_range_m = struct.unpack_from('>H', data, offset + 79)[0]
    frequency_khz = struct.unpack_from('>H', data, offset + 81)[0]

    sv_raw = struct.unpack_from('>H', data, offset + 83)[0]
    sv_valid = bool(sv_raw & 0x8000)
    sound_velocity_mps = (sv_raw & 0x7FFF) / 10.0

    range_resolution_mm = struct.unpack_from('>H', data, offset + 85)[0]

    ping_number = struct.unpack_from('>I', data, offset + 93)[0]

    intensity_included = data[offset + 117]
    sample_rate = data[offset + 122]

    heave_m = struct.unpack_from('<f', data, offset + 128)[0]
    ext_sensor_flags = data[offset + 137]
    ext_pitch_deg = struct.unpack_from('<f', data, offset + 138)[0]
    ext_roll_deg = struct.unpack_from('<f', data, offset + 142)[0]
    ext_heading_deg = struct.unpack_from('<f', data, offset + 146)[0]

    sonar_type = data[offset + 156]
    serial_number = struct.unpack_from('>H', data, offset + 157)[0]

    lat = _parse_nmea_coord(data[offset + 33:offset + 47])
    lon = _parse_nmea_coord(data[offset + 48:offset + 63])

    date_raw = data[offset + 8:offset + 19].decode('ascii', errors='replace').strip('\x00').strip()
    time_raw = data[offset + 20:offset + 28].decode('ascii', errors='replace').strip('\x00').strip()
    try:
        timestamp = datetime.strptime(f"{date_raw} {time_raw}", "%d-%b-%Y %H:%M:%S")
    except (ValueError, TypeError):
        timestamp = datetime(1970, 1, 1)

    return P83PingHeader(
        magic=magic,
        version=version,
        total_bytes=total_bytes,
        num_beams=num_beams,
        samples_per_beam=samples_per_beam,
        sector_deg=sector_deg,
        start_angle_raw=start_angle_raw,
        angle_increment_raw=angle_increment_raw,
        acoustic_range_m=acoustic_range_m,
        frequency_khz=frequency_khz,
        sound_velocity_mps=sound_velocity_mps,
        sv_valid=sv_valid,
        range_resolution_mm=range_resolution_mm,
        ping_number=ping_number,
        intensity_included=intensity_included,
        sonar_type=sonar_type,
        serial_number=serial_number,
        sample_rate=sample_rate,
        speed_kn=speed_kn,
        course_deg=course_deg,
        pitch_deg=pitch_deg,
        pitch_valid=pitch_valid,
        roll_deg=roll_deg,
        roll_valid=roll_valid,
        heading_deg=heading_deg,
        heading_valid=heading_valid,
        heave_m=heave_m,
        ext_sensor_flags=ext_sensor_flags,
        ext_pitch_deg=ext_pitch_deg,
        ext_roll_deg=ext_roll_deg,
        ext_heading_deg=ext_heading_deg,
        lat=lat,
        lon=lon,
        timestamp=timestamp,
    )


def iterate_pings(filepath: pathlib.Path) -> Iterator[Tuple[int, P83PingHeader, bytes]]:
    data = filepath.read_bytes()
    if len(data) < HEADER_SIZE:
        return
    first_hdr = read_ping_header(data, 0)
    total_bytes = first_hdr.total_bytes
    if total_bytes == 0:
        return
    num_pings = len(data) // total_bytes
    for i in range(num_pings):
        off = i * total_bytes
        ping_data = data[off:off + total_bytes]
        hdr = read_ping_header(ping_data, 0)
        yield (i, hdr, ping_data)


def encode_pitch_roll(angle_deg: float, valid: bool) -> int:
    value = int(round(angle_deg * 10 + 900))
    value = max(0, min(value, 0x7FFF))
    return value | (0x8000 if valid else 0)


def encode_heading(angle_deg: float, valid: bool) -> int:
    value = int(round(angle_deg * 10)) % 3600
    return value | (0x8000 if valid else 0)


def encode_speed(speed_kn: float) -> int:
    return max(0, min(255, int(round(speed_kn * 10))))


def inject_nav_into_ping(
    ping_data: bytearray,
    heading_deg=None,
    pitch_deg=None,
    roll_deg=None,
    speed_kn: float = 0.0, course_deg: float = 0.0,
    sv_mps: float = 1500.0, sv_valid: bool = True,
    heave_m: float = 0.0,
    ext_flags: int = 0,
    ext_heading=None, ext_pitch=None, ext_roll=None,
) -> None:
    ping_data[61] = encode_speed(speed_kn)
    struct.pack_into('>H', ping_data, 62, int(round(course_deg * 10)) % 3600)
    if pitch_deg is not None:
        struct.pack_into('>H', ping_data, 64, encode_pitch_roll(pitch_deg, True))
    if roll_deg is not None:
        struct.pack_into('>H', ping_data, 66, encode_pitch_roll(roll_deg, True))
    if heading_deg is not None:
        struct.pack_into('>H', ping_data, 68, encode_heading(heading_deg, True))

    sv_enc = int(round(sv_mps * 10))
    sv_enc = max(0, min(sv_enc, 0x7FFF))
    struct.pack_into('>H', ping_data, 83, sv_enc | (0x8000 if sv_valid else 0))

    struct.pack_into('<f', ping_data, 128, heave_m)
    ping_data[137] = ext_flags
    if ext_pitch is not None:
        struct.pack_into('<f', ping_data, 138, ext_pitch)
    if ext_roll is not None:
        struct.pack_into('<f', ping_data, 142, ext_roll)
    if ext_heading is not None:
        struct.pack_into('<f', ping_data, 146, ext_heading)


def read_beam_profiles(
    ping_data: bytes, header: P83PingHeader
) -> Tuple[np.ndarray, np.ndarray]:
    num_beams = header.num_beams
    range_start = HEADER_SIZE
    ranges = np.frombuffer(
        ping_data, dtype='>u2', count=num_beams, offset=range_start
    ).copy()
    if header.intensity_included:
        int_start = HEADER_SIZE + num_beams * 2
        intensities = np.frombuffer(
            ping_data, dtype='>u2', count=num_beams, offset=int_start
        ).copy()
    else:
        intensities = np.zeros(num_beams, dtype=np.uint16)
    return ranges, intensities
