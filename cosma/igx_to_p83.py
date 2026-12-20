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

_83P_MAGIC = b'83P'
_83P_VERSION = 12
_SONAR_TYPE_DT = 1
_DETECT_SNR_THRESHOLD = 3.0


def _build_83p_header(
    nav: IGXNavData,
    ping_number: int,
    num_beams: int = 480,
    samples_per_beam: int = 500,
    sector_deg: float = 120.0,
    start_angle_deg: float = -59.875,
    range_m: float = 10.0,
    frequency_khz: int = 260,
    sound_velocity_mps: float = 1500.0,
    range_resolution_mm: int = 2,
    include_intensity: bool = True,
    serial_number: int = 0,
) -> bytearray:
    """Build a 256-byte 83P ping header from IGX nav data."""
    hdr = bytearray(HEADER_SIZE)

    hdr[0:3] = _83P_MAGIC
    hdr[3] = _83P_VERSION

    range_bytes = num_beams * 2
    intensity_bytes = num_beams * 2 if include_intensity else 0
    total_bytes = HEADER_SIZE + range_bytes + intensity_bytes
    struct.pack_into('>H', hdr, 4, total_bytes)

    ts = nav.timestamp
    date_str = ts.strftime("%d-%b-%Y").upper().encode('ascii')
    time_str = ts.strftime("%H:%M:%S").encode('ascii')
    hdr[8:8 + len(date_str)] = date_str
    hdr[20:20 + len(time_str)] = time_str

    hsec = ts.microsecond // 10000
    hsec_str = f",{hsec:02d}".encode('ascii')
    hdr[28:28 + len(hsec_str)] = hsec_str

    _encode_nmea_lat(hdr, 33, nav.lat)
    _encode_nmea_lon(hdr, 47, nav.lon)

    hdr[61] = encode_speed(nav.speed_kn)
    struct.pack_into('>H', hdr, 62, int(round(nav.course_deg * 10)))

    struct.pack_into('>H', hdr, 64, encode_pitch_roll(
        nav.pitch_deg if nav.prh_valid else 0.0, nav.prh_valid))
    struct.pack_into('>H', hdr, 66, encode_pitch_roll(
        nav.roll_deg if nav.prh_valid else 0.0, True))
    struct.pack_into('>H', hdr, 68, encode_heading(
        nav.heading_deg if nav.hdt_valid else 0.0, nav.hdt_valid))

    struct.pack_into('>H', hdr, 70, num_beams)
    struct.pack_into('>H', hdr, 72, samples_per_beam)
    struct.pack_into('>H', hdr, 74, int(round(sector_deg)))

    start_angle_raw = int((180 + start_angle_deg) * 100 + 0.5)
    struct.pack_into('>H', hdr, 76, start_angle_raw)

    angle_increment = sector_deg / num_beams
    hdr[78] = int(round(angle_increment * 100))

    struct.pack_into('>H', hdr, 79, int(round(range_m)))

    struct.pack_into('>H', hdr, 81, frequency_khz)

    sv_raw = int(round(sound_velocity_mps * 10))
    sv_raw = min(sv_raw, 0x7FFF) | 0x8000
    struct.pack_into('>H', hdr, 83, sv_raw)

    struct.pack_into('>H', hdr, 85, range_resolution_mm)

    struct.pack_into('>I', hdr, 93, ping_number)

    hdr[117] = 1 if include_intensity else 0

    struct.pack_into('<f', hdr, 128, nav.heave_m)

    if nav.prh_valid:
        hdr[137] = 0x07
        struct.pack_into('<f', hdr, 138, nav.pitch_deg)
        struct.pack_into('<f', hdr, 142, nav.roll_deg)
        struct.pack_into('<f', hdr, 146, nav.heading_deg)

    hdr[156] = _SONAR_TYPE_DT
    struct.pack_into('>H', hdr, 157, serial_number)

    return hdr


def _encode_nmea_lat(hdr: bytearray, offset: int, lat: float):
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

    range_m, data_points, frequency_khz = _read_sonar_params(data, 0)
    range_resolution_mm = 2

    if config is None:
        config = BeamformerConfig()
    beamformer = Beamformer(config)

    angle_step = config.sector_deg / config.num_beams
    start_angle_deg = -config.sector_deg / 2 + angle_step / 2

    with open(output_path, 'wb') as out:
        for i in range(n_pings):
            offset = i * ping_size
            ping_data = data[offset:offset + ping_size]
            nav = read_ping_nav(data, offset)

            result = beamformer.beamform_ping(
                ping_data, range_m=range_m, data_points=data_points
            )

            ranges = result.beam_ranges.copy()
            intensities = result.beam_intensities.copy()

            intensities_u8 = intensities

            hdr = _build_83p_header(
                nav=nav,
                ping_number=i + 1,
                num_beams=config.num_beams,
                samples_per_beam=data_points,
                sector_deg=config.sector_deg,
                start_angle_deg=start_angle_deg,
                range_m=range_m,
                frequency_khz=frequency_khz,
                sound_velocity_mps=nav.sound_velocity_mps if nav.sound_velocity_mps > 0 else 1500.0,
                range_resolution_mm=range_resolution_mm,
                include_intensity=include_intensity,
                serial_number=0,
            )

            out.write(hdr)
            out.write(ranges.astype('>u2').tobytes())
            if include_intensity:
                out.write(intensities_u8.astype('>u2').tobytes())

            if progress_callback and (i % 100 == 0 or i == n_pings - 1):
                progress_callback(i + 1, n_pings)

    logger.info("Created %s: %d pings", output_path.name, n_pings)
    return output_path


def convert_igx_to_p83_with_display(
    igx_path: pathlib.Path,
    output_path: Optional[pathlib.Path] = None,
    config: Optional[BeamformerConfig] = None,
    include_intensity: bool = True,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    ping_callback: Optional[Callable] = None,
) -> pathlib.Path:
    """Like convert_igx_to_p83 but also calls ping_callback with beam data for display."""
    igx_path = pathlib.Path(igx_path)
    if output_path is None:
        output_path = igx_path.with_suffix('.83P')
    output_path = pathlib.Path(output_path)

    data = igx_path.read_bytes()
    if len(data) < 8 or data[:3] != b'IGX':
        raise ValueError(f"Not a valid IGX file: {igx_path}")

    ping_size = struct.unpack_from('<I', data, 4)[0]
    n_pings = len(data) // ping_size

    range_m, data_points, frequency_khz = _read_sonar_params(data, 0)
    range_resolution_mm = 2

    if config is None:
        config = BeamformerConfig()
    beamformer = Beamformer(config)

    angle_step = config.sector_deg / config.num_beams
    start_angle_deg = -config.sector_deg / 2 + angle_step / 2

    with open(output_path, 'wb') as out:
        for i in range(n_pings):
            offset = i * ping_size
            ping_data = data[offset:offset + ping_size]
            nav = read_ping_nav(data, offset)

            result = beamformer.beamform_ping(
                ping_data, range_m=range_m, data_points=data_points
            )

            ranges = result.beam_ranges.copy()
            intensities = result.beam_intensities.copy()

            hdr = _build_83p_header(
                nav=nav, ping_number=i + 1,
                num_beams=config.num_beams, samples_per_beam=data_points,
                sector_deg=config.sector_deg, start_angle_deg=start_angle_deg,
                range_m=range_m, frequency_khz=frequency_khz,
                sound_velocity_mps=nav.sound_velocity_mps if nav.sound_velocity_mps > 0 else 1500.0,
                range_resolution_mm=range_resolution_mm,
                include_intensity=include_intensity, serial_number=0,
            )

            out.write(hdr)
            out.write(ranges.astype('>u2').tobytes())
            if include_intensity:
                out.write(intensities.astype('>u2').tobytes())

            if progress_callback and (i % 100 == 0 or i == n_pings - 1):
                progress_callback(i + 1, n_pings)

            if ping_callback and i % 10 == 0:
                ping_callback(ranges, intensities, range_m, i + 1)

    return output_path


def _read_sonar_params(data: bytes, ping_offset: int):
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
