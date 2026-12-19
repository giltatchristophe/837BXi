import logging
import pathlib
import struct
from dataclasses import dataclass

from cosma.igx_reader import iterate_pings as igx_iterate, IGX_PING_SIZE
from cosma.p83_format import (
    iterate_pings as p83_iterate,
    inject_nav_into_ping,
    HEADER_SIZE,
)

logger = logging.getLogger(__name__)


@dataclass
class MergeResult:
    total_pings: int
    nav_injected_count: int
    no_nav_count: int
    output_path: pathlib.Path


def merge_nav(
    igx_path: pathlib.Path,
    p83_path: pathlib.Path,
    output_path: pathlib.Path,
) -> MergeResult:
    igx_data = igx_path.read_bytes()
    p83_data = p83_path.read_bytes()

    igx_count = len(igx_data) // IGX_PING_SIZE
    if len(p83_data) < HEADER_SIZE:
        raise ValueError("83P file too small to contain a header")
    total_bytes = struct.unpack_from('>H', p83_data, 4)[0]
    if total_bytes == 0:
        raise ValueError("83P total_bytes is 0")
    p83_count = len(p83_data) // total_bytes

    if igx_count != p83_count:
        raise ValueError(
            f"Ping count mismatch: IGX has {igx_count} pings, "
            f"83P has {p83_count} pings"
        )

    output = bytearray(p83_data)
    nav_injected = 0
    no_nav = 0

    for idx, nav in igx_iterate(igx_path):
        off = idx * total_bytes
        ping = output[off:off + total_bytes]

        has_gps = nav.gps_valid
        has_prh = nav.prh_valid
        has_hdt = nav.hdt_valid
        has_heading = has_gps or has_hdt

        if not has_gps and not has_prh and not has_hdt:
            no_nav += 1
            continue

        ext_flags = 0
        if has_heading:
            ext_flags |= 0x01
        if has_prh:
            ext_flags |= 0x02
            ext_flags |= 0x04
        if nav.heave_m != 0.0:
            ext_flags |= 0x08

        inject_nav_into_ping(
            ping,
            heading_deg=nav.heading_deg,
            h_valid=has_heading,
            pitch_deg=nav.pitch_deg,
            p_valid=has_prh,
            roll_deg=nav.roll_deg,
            r_valid=has_prh,
            speed_kn=nav.speed_kn,
            course_deg=nav.course_deg,
            sv_mps=nav.sound_velocity_mps,
            sv_valid=True,
            heave_m=nav.heave_m,
            ext_flags=ext_flags,
            ext_heading=nav.heading_deg,
            ext_pitch=nav.pitch_deg,
            ext_roll=nav.roll_deg,
        )

        output[off:off + total_bytes] = ping
        nav_injected += 1

        logger.debug(
            "Ping %d: heading=%.1f° speed=%.1f kn course=%.1f° "
            "pitch=%.1f° roll=%.1f° heave=%.2f m",
            idx, nav.heading_deg, nav.speed_kn, nav.course_deg,
            nav.pitch_deg, nav.roll_deg, nav.heave_m,
        )

    output_path.write_bytes(bytes(output))

    return MergeResult(
        total_pings=p83_count,
        nav_injected_count=nav_injected,
        no_nav_count=no_nav,
        output_path=output_path,
    )
