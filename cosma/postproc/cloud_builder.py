"""Build local-coordinate point clouds from paired IGX + 83P files."""
import pathlib
from dataclasses import dataclass

import numpy as np

from cosma.igx_reader import iterate_pings as igx_iterate
from cosma.p83_format import iterate_pings as p83_iterate, read_beam_profiles
from cosma.georef import georeference_ping, EARTH_RADIUS_M


@dataclass
class CloudData:
    east: np.ndarray
    north: np.ndarray
    depth: np.ndarray
    intensity: np.ndarray
    ping_indices: np.ndarray
    beam_indices: np.ndarray
    num_pings: int
    num_beams: int


def build_cloud(
    igx_path: pathlib.Path,
    p83_path: pathlib.Path,
    max_points: int = 500_000,
    progress_callback=None,
) -> CloudData:
    east_list = []
    north_list = []
    depth_list = []
    intensity_list = []
    ping_idx_list = []
    beam_idx_list = []

    ref_lat = None
    ref_lon = None
    processed = 0
    num_beams = 0

    p83_size = pathlib.Path(p83_path).stat().st_size if pathlib.Path(p83_path).exists() else 0
    estimated_total = 0

    for (igx_idx, nav), (p83_idx, hdr, ping_data) in zip(
        igx_iterate(igx_path), p83_iterate(p83_path)
    ):
        if estimated_total == 0 and hdr.total_bytes > 0:
            estimated_total = max(1, p83_size // hdr.total_bytes)
        if nav.lat == 0.0 and nav.lon == 0.0:
            continue

        heading = nav.heading_deg
        if heading == 0.0:
            if nav.course_deg != 0.0:
                heading = nav.course_deg
            else:
                continue

        if ref_lat is None:
            ref_lat = nav.lat
            ref_lon = nav.lon

        ranges, intensities = read_beam_profiles(ping_data, hdr)
        num_beams = len(ranges)

        result = georeference_ping(
            beam_ranges=ranges,
            beam_intensities=intensities,
            start_angle_raw=hdr.start_angle_raw,
            angle_increment_raw=hdr.angle_increment_raw,
            range_resolution_mm=hdr.range_resolution_mm,
            vessel_lat=nav.lat,
            vessel_lon=nav.lon,
            heading_deg=heading,
            pitch_deg=nav.pitch_deg,
            roll_deg=nav.roll_deg,
            heave_m=nav.heave_m,
        )

        valid = ~np.isnan(result.depths)
        if not np.any(valid):
            processed += 1
            continue

        lat_rad = np.radians(ref_lat)
        east = ((result.lons[valid] - ref_lon) * np.cos(lat_rad)
                * EARTH_RADIUS_M * np.pi / 180.0)
        north = (result.lats[valid] - ref_lat) * EARTH_RADIUS_M * np.pi / 180.0

        east_list.append(east.astype(np.float32))
        north_list.append(north.astype(np.float32))
        depth_list.append(result.depths[valid].astype(np.float32))
        intensity_list.append(result.intensities[valid].astype(np.float32))

        beam_indices = np.arange(len(result.depths))[valid]
        ping_idx_list.append(np.full(int(valid.sum()), processed, dtype=np.int32))
        beam_idx_list.append(beam_indices.astype(np.int32))

        processed += 1
        if progress_callback is not None:
            progress_callback(processed, estimated_total if estimated_total > 0 else processed)

    if not east_list:
        empty = np.array([], dtype=np.float32)
        empty_i = np.array([], dtype=np.int32)
        return CloudData(
            east=empty, north=empty, depth=empty, intensity=empty,
            ping_indices=empty_i, beam_indices=empty_i,
            num_pings=0, num_beams=num_beams,
        )

    east = np.concatenate(east_list)
    north = np.concatenate(north_list)
    depth = np.concatenate(depth_list)
    intensity = np.concatenate(intensity_list)
    ping_indices = np.concatenate(ping_idx_list)
    beam_indices = np.concatenate(beam_idx_list)

    if max_points is not None and len(east) > max_points:
        rng = np.random.default_rng(42)
        idx = rng.choice(len(east), size=max_points, replace=False)
        idx.sort()
        east = east[idx]
        north = north[idx]
        depth = depth[idx]
        intensity = intensity[idx]
        ping_indices = ping_indices[idx]
        beam_indices = beam_indices[idx]

    if progress_callback is not None:
        progress_callback(processed, processed)

    return CloudData(
        east=east, north=north, depth=depth, intensity=intensity,
        ping_indices=ping_indices, beam_indices=beam_indices,
        num_pings=processed, num_beams=num_beams,
    )
