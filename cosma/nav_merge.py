import logging
import pathlib
import struct
from dataclasses import dataclass

from cosma.igx_reader import iterate_pings as igx_iterate, IGX_PING_SIZE
from cosma.p83_format import (
    inject_nav_into_ping,
    read_ping_header,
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
    if output_path.resolve() == p83_path.resolve() or output_path.resolve() == igx_path.resolve():
        raise ValueError("Output path must not be the same as an input file")

    igx_data = igx_path.read_bytes()
    p83_data = p83_path.read_bytes()

    if len(p83_data) < HEADER_SIZE or p83_data[:3] != b"83P":
        raise ValueError(f"Not a valid 83P file: {p83_path}")
    if len(igx_data) < IGX_PING_SIZE or igx_data[:3] != b"IGX":
        raise ValueError(f"Not a valid IGX file: {igx_path}")

    total_bytes = struct.unpack_from('>H', p83_data, 4)[0]
    if total_bytes == 0:
        raise ValueError("83P total_bytes is 0")

    igx_count = len(igx_data) // IGX_PING_SIZE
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
            logger.debug("Ping %d: no nav (status=0x%02x), skipped", idx, nav.status_byte_3)
            continue

        old_hdr = read_ping_header(ping, 0)

        ext_flags = ping[137]
        if has_heading:
            ext_flags |= 0x01
        if has_prh:
            ext_flags |= 0x02
            ext_flags |= 0x04
        if nav.heave_m != 0.0:
            ext_flags |= 0x08

        inject_nav_into_ping(
            ping,
            heading_deg=nav.heading_deg if has_heading else None,
            pitch_deg=nav.pitch_deg if has_prh else None,
            roll_deg=nav.roll_deg if has_prh else None,
            speed_kn=nav.speed_kn,
            course_deg=nav.course_deg,
            sv_mps=nav.sound_velocity_mps,
            sv_valid=True,
            heave_m=nav.heave_m,
            ext_flags=ext_flags,
            ext_heading=nav.heading_deg if has_heading else None,
            ext_pitch=nav.pitch_deg if has_prh else None,
            ext_roll=nav.roll_deg if has_prh else None,
        )

        output[off:off + total_bytes] = ping
        nav_injected += 1

        logger.debug(
            "Ping %d: heading %.1f°→%.1f° pitch %.1f°→%.1f° roll %.1f°→%.1f° "
            "speed %.1f kn course %.1f° heave %.2f m",
            idx,
            old_hdr.heading_deg, nav.heading_deg if has_heading else old_hdr.heading_deg,
            old_hdr.pitch_deg, nav.pitch_deg if has_prh else old_hdr.pitch_deg,
            old_hdr.roll_deg, nav.roll_deg if has_prh else old_hdr.roll_deg,
            nav.speed_kn, nav.course_deg, nav.heave_m,
        )

    output_path.write_bytes(bytes(output))

    return MergeResult(
        total_pings=p83_count,
        nav_injected_count=nav_injected,
        no_nav_count=no_nav,
        output_path=output_path,
    )
