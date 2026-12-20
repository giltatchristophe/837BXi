"""Convert IGX raw sonar files to 83P beamformed profile files.

This module replays IGX files through a DFT beamformer to produce
83P profile-point files, equivalent to DeltaT_Xi.exe's
"Convert .IGX Sonar File(s) To .83P Format" function.

The 83P output preserves navigation data from the IGX header and
adds beamformed range and intensity for each beam.
"""

import struct
import pathlib
import logging
from datetime import datetime
from typing import Optional, Callable

import numpy as np

from cosma.beamformer import Beamformer, BeamformerConfig
from cosma.igx_reader import read_ping_nav, IGXNavData
from cosma.p83_format import (
    HEADER_SIZE,
    encode_pitch_roll,
    encode_heading,
    encode_speed,
)

logger = logging.getLogger(__name__)

# 83P header constants
_83P_MAGIC = b'83P'
_83P_VERSION = 10
_SONAR_TYPE_837BXI = 20
_TERMINATION_BYTE = 0xFC


def _build_83p_header(
    nav: IGXNavData,
    ping_number: int,
    num_beams: int = 480,
    samples_per_beam: int = 500,
    sector_deg: float = 120.0,
    start_angle_deg: float = -60.0,
    range_m: float = 10.0,
    frequency_khz: int = 260,
    sound_velocity_mps: float = 1500.0,
    range_resolution_mm: int = 2,
    include_intensity: bool = True,
    serial_number: int = 0,
) -> bytearray:
    """Build a 256-byte 83P ping header from IGX nav data."""
    hdr = bytearray(HEADER_SIZE)

    # Magic + version
    hdr[0:3] = _83P_MAGIC
    hdr[3] = _83P_VERSION

    # Total bytes: header + ranges + optional intensities + 1 termination byte
    range_bytes = num_beams * 2
    intensity_bytes = num_beams * 2 if include_intensity else 0
    total_bytes = HEADER_SIZE + range_bytes + intensity_bytes
    struct.pack_into('>H', hdr, 4, total_bytes)

    # Date/time strings from nav timestamp
    ts = nav.timestamp
    date_str = ts.strftime("%d-%b-%Y").upper().encode('ascii')
    time_str = ts.strftime("%H:%M:%S").encode('ascii')
    hdr[8:8 + len(date_str)] = date_str
    hdr[20:20 + len(time_str)] = time_str

    # Hundredths of second
    hdr[28] = ts.microsecond // 10000

    # Nav: lat/lon as NMEA strings
    _encode_nmea_lat(hdr, 33, nav.lat)
    _encode_nmea_lon(hdr, 48, nav.lon)

    # Speed
    hdr[61] = encode_speed(nav.speed_kn)

    # Course
    struct.pack_into('>H', hdr, 62, int(round(nav.course_deg * 10)))

    # Pitch, Roll, Heading
    struct.pack_into('>H', hdr, 64, encode_pitch_roll(nav.pitch_deg, nav.prh_valid))
    struct.pack_into('>H', hdr, 66, encode_pitch_roll(nav.roll_deg, nav.prh_valid))
    struct.pack_into('>H', hdr, 68, encode_heading(nav.heading_deg, nav.hdt_valid))

    # Beam parameters
    struct.pack_into('>H', hdr, 70, num_beams)
    struct.pack_into('>H', hdr, 72, samples_per_beam)
    struct.pack_into('>H', hdr, 74, int(round(sector_deg)))

    # Start angle: (180 + angle) * 100
    start_angle_raw = int(round((180 + start_angle_deg) * 100))
    struct.pack_into('>H', hdr, 76, start_angle_raw)

    # Angle increment: degrees * 100
    angle_increment = sector_deg / num_beams
    hdr[78] = int(round(angle_increment * 100))

    # Acoustic range (tenths of meter)
    struct.pack_into('>H', hdr, 79, int(round(range_m * 10)))

    # Frequency
    struct.pack_into('>H', hdr, 81, frequency_khz)

    # Sound velocity with valid flag
    sv_raw = int(round(sound_velocity_mps * 10))
    sv_raw = min(sv_raw, 0x7FFF) | 0x8000
    struct.pack_into('>H', hdr, 83, sv_raw)

    # Range resolution (mm)
    struct.pack_into('>H', hdr, 85, range_resolution_mm)

    # Ping number
    struct.pack_into('>I', hdr, 93, ping_number)

    # Intensity flag
    hdr[117] = 1 if include_intensity else 0

    # Heave
    struct.pack_into('<f', hdr, 128, nav.heave_m)

    # External sensor flags and values (from PRH)
    if nav.prh_valid:
        hdr[137] = 0x07  # pitch + roll + heading valid
        struct.pack_into('<f', hdr, 138, nav.pitch_deg)
        struct.pack_into('<f', hdr, 142, nav.roll_deg)
        struct.pack_into('<f', hdr, 146, nav.heading_deg)

    # Sonar type + serial
    hdr[156] = _SONAR_TYPE_837BXI
    struct.pack_into('>H', hdr, 157, serial_number)

    return hdr


def _encode_nmea_lat(hdr: bytearray, offset: int, lat: float):
    """Encode latitude as NMEA _dd.mm.xxxxx_N into 83P header."""
    if lat == 0.0:
        return
    hemisphere = 'N' if lat >= 0 else 'S'
    lat = abs(lat)
    deg = int(lat)
    minutes = (lat - deg) * 60.0
    text = f" {deg:02d}.{minutes:08.5f} {hemisphere}"
    encoded = text.encode('ascii')[:14]
    hdr[offset:offset + len(encoded)] = encoded


def _encode_nmea_lon(hdr: bytearray, offset: int, lon: float):
    """Encode longitude as NMEA ddd.mm.xxxxx_E into 83P header."""
    if lon == 0.0:
        return
    hemisphere = 'E' if lon >= 0 else 'W'
    lon = abs(lon)
    deg = int(lon)
    minutes = (lon - deg) * 60.0
    text = f"{deg:03d}.{minutes:08.5f} {hemisphere}"
    encoded = text.encode('ascii')[:14]
    hdr[offset:offset + len(encoded)] = encoded


def convert_igx_to_p83(
    igx_path: pathlib.Path,
    output_path: Optional[pathlib.Path] = None,
    config: Optional[BeamformerConfig] = None,
    include_intensity: bool = True,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> pathlib.Path:
    """Convert an IGX file to 83P format.

    Args:
        igx_path: Path to input IGX file.
        output_path: Path for output 83P file. Defaults to same name with .83P extension.
        config: Beamformer configuration. Defaults to validated settings.
        include_intensity: Whether to include intensity data in 83P output.
        progress_callback: Called with (current_ping, total_pings).

    Returns:
        Path to the created 83P file.
    """
    igx_path = pathlib.Path(igx_path)
    if output_path is None:
        output_path = igx_path.with_suffix('.83P')
    output_path = pathlib.Path(output_path)

    data = igx_path.read_bytes()
    if len(data) < 8 or data[:3] != b'IGX':
        raise ValueError(f"Not a valid IGX file: {igx_path}")

    ping_size = struct.unpack_from('<I', data, 4)[0]
    n_pings = len(data) // ping_size
    logger.info("Converting %s: %d pings, %d bytes each", igx_path.name, n_pings, ping_size)

    # Read sonar parameters from first ping's raw section
    range_m, data_points, frequency_khz = _read_sonar_params(data, 0)
    range_resolution_mm = 2  # validated at 10m range

    beamformer = Beamformer(config)

    with open(output_path, 'wb') as out:
        for i in range(n_pings):
            offset = i * ping_size
            ping_data = data[offset:offset + ping_size]
            nav = read_ping_nav(data, offset)

            result = beamformer.beamform_ping(
                ping_data, range_m=range_m, data_points=data_points
            )

            hdr = _build_83p_header(
                nav=nav,
                ping_number=i + 1,
                num_beams=config.num_beams if config else 480,
                samples_per_beam=data_points,
                sector_deg=config.sector_deg if config else 120.0,
                range_m=range_m,
                frequency_khz=frequency_khz,
                sound_velocity_mps=nav.sound_velocity_mps if nav.sound_velocity_mps > 0 else 1500.0,
                range_resolution_mm=range_resolution_mm,
                include_intensity=include_intensity,
                serial_number=0,
            )

            out.write(hdr)
            out.write(result.beam_ranges.astype('>u2').tobytes())
            if include_intensity:
                out.write(result.beam_intensities.astype('>u2').tobytes())

            if progress_callback and (i % 100 == 0 or i == n_pings - 1):
                progress_callback(i + 1, n_pings)

    logger.info("Created %s: %d pings", output_path.name, n_pings)
    return output_path


def _read_sonar_params(data: bytes, ping_offset: int):
    """Read sonar parameters from the IGX ping's Ping Request block.

    The Ping Request is stored at raw_section + 128 (after the IMXD header).
    Layout (all little-endian):
      Offset  8: float32 — Range in meters
      Offset 16: float32 — Frequency in Hz
      Offset 20: float32 — Absorption in dB/m
      Offset 32: uint16  — Data points per channel
      Offset 40: float32 — Base sample resolution in meters

    Returns (range_m, data_points, frequency_khz).
    """
    from cosma.beamformer import _RAW_SECTION_OFFSET
    preq_offset = ping_offset + _RAW_SECTION_OFFSET + 128
    range_m = struct.unpack_from('<f', data, preq_offset + 8)[0]
    freq_hz = struct.unpack_from('<f', data, preq_offset + 16)[0]
    data_points = struct.unpack_from('<H', data, preq_offset + 32)[0]

    if range_m <= 0 or data_points == 0:
        logger.warning("Could not read sonar params, using defaults")
        return 10.0, 500, 260

    frequency_khz = int(round(freq_hz / 1000))
    return range_m, data_points, frequency_khz
