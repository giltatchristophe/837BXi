"""Vectorized beam geometry engine for multibeam sonar georeferencing.

Pure functions — no I/O, no side effects. All trig uses numpy arrays.
"""
import numpy as np
from dataclasses import dataclass

EARTH_RADIUS_M = 6_371_000.0


@dataclass
class GeorefResult:
    lats: np.ndarray
    lons: np.ndarray
    depths: np.ndarray
    across_tracks: np.ndarray
    slant_ranges: np.ndarray
    beam_angles: np.ndarray
    intensities: np.ndarray
    heave_m: float


def georeference_ping(
    beam_ranges: np.ndarray,
    beam_intensities: np.ndarray,
    start_angle_raw: int,
    angle_increment_raw: int,
    range_resolution_mm: int,
    vessel_lat: float,
    vessel_lon: float,
    heading_deg: float,
    pitch_deg: float,
    roll_deg: float,
    heave_m: float,
) -> GeorefResult:
    num_beams = len(beam_ranges)

    # 83P angles: start_angle_raw/100 degrees, 180° = nadir
    beam_indices = np.arange(num_beams, dtype=np.float64)
    beam_angles_deg = start_angle_raw / 100.0 + beam_indices * (angle_increment_raw / 100.0)
    angle_from_nadir_deg = beam_angles_deg - 180.0

    # Roll correction: angle_from_nadir + roll
    corrected_deg = angle_from_nadir_deg + roll_deg
    corrected_rad = np.radians(corrected_deg)

    # Slant range in metres
    slant_ranges = beam_ranges.astype(np.float64) * (range_resolution_mm / 1000.0)

    # Mask zero-range beams
    zero_mask = beam_ranges == 0

    # Depth = slant_range * cos(corrected_angle)
    depths = slant_ranges * np.cos(corrected_rad)
    # Across-track = slant_range * sin(corrected_angle) — negative = port
    across_tracks = slant_ranges * np.sin(corrected_rad)

    # Apply NaN to zero-range beams
    depths[zero_mask] = np.nan
    across_tracks[zero_mask] = np.nan
    slant_ranges[zero_mask] = np.nan

    # Along-track from pitch: forward displacement = depth * tan(pitch)
    along_tracks = depths * np.tan(np.radians(pitch_deg))
    along_tracks[zero_mask] = np.nan

    # Rotate across-track and along-track by heading into (east, north)
    # Starboard direction at heading θ: (cos θ, -sin θ) in (east, north)
    # Forward direction at heading θ: (sin θ, cos θ) in (east, north)
    heading_rad = np.radians(heading_deg)
    dx_east = across_tracks * np.cos(heading_rad) + along_tracks * np.sin(heading_rad)
    dy_north = -across_tracks * np.sin(heading_rad) + along_tracks * np.cos(heading_rad)

    # Convert metre offsets to lat/lon
    lat_rad = np.radians(vessel_lat)
    dlat = dy_north / EARTH_RADIUS_M
    dlon = dx_east / (EARTH_RADIUS_M * np.cos(lat_rad))

    lats = vessel_lat + np.degrees(dlat)
    lons = vessel_lon + np.degrees(dlon)

    # NaN for zero-range
    lats[zero_mask] = np.nan
    lons[zero_mask] = np.nan

    return GeorefResult(
        lats=lats,
        lons=lons,
        depths=depths,
        across_tracks=across_tracks,
        slant_ranges=slant_ranges,
        beam_angles=corrected_deg,
        intensities=beam_intensities.astype(np.float64),
        heave_m=heave_m,
    )
