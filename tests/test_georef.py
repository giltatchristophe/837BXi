import math
import numpy as np
import pytest


def test_nadir_beam_zero_roll():
    """Nadir beam (180°) with zero roll should produce depth = slant_range, across_track = 0."""
    from cosma.georef import georeference_ping, GeorefResult
    ranges = np.array([5000], dtype=np.uint16)
    intensities = np.array([200], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=18000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    assert isinstance(result, GeorefResult)
    assert abs(result.depths[0] - 10.0) < 0.001
    assert abs(result.across_tracks[0]) < 0.001
    assert abs(result.lats[0] - 48.0) < 1e-6
    assert abs(result.lons[0] - (-3.0)) < 1e-6


def test_port_beam_60deg():
    """Port beam at -60° from nadir: depth = range * cos(60°), across_track = -range * sin(60°)."""
    from cosma.georef import georeference_ping
    ranges = np.array([5000], dtype=np.uint16)
    intensities = np.array([100], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=12000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    expected_depth = 10.0 * math.cos(math.radians(60.0))
    expected_across = 10.0 * math.sin(math.radians(-60.0))
    assert abs(result.depths[0] - expected_depth) < 0.01
    assert abs(result.across_tracks[0] - expected_across) < 0.01


def test_roll_correction_sign():
    """Positive roll (starboard down) should shift nadir beam toward starboard."""
    from cosma.georef import georeference_ping
    ranges = np.array([5000], dtype=np.uint16)
    intensities = np.array([100], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=18000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=10.0, heave_m=0.0,
    )
    assert result.across_tracks[0] > 0.0, "Positive roll must shift nadir beam starboard"
    result2 = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=12000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=5.0, heave_m=0.0,
    )
    expected_angle = math.radians(-60.0 + 5.0)
    expected_depth = 10.0 * math.cos(expected_angle)
    assert abs(result2.depths[0] - expected_depth) < 0.01


def test_zero_range_produces_nan():
    """Beam with range=0 must produce NaN depth, across_track, lat, lon."""
    from cosma.georef import georeference_ping
    ranges = np.array([0, 5000], dtype=np.uint16)
    intensities = np.array([0, 200], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=18000, angle_increment_raw=50, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    assert np.isnan(result.depths[0])
    assert np.isnan(result.across_tracks[0])
    assert np.isnan(result.lats[0])
    assert np.isnan(result.lons[0])
    assert not np.isnan(result.depths[1])


def test_heading_rotates_across_track():
    """With 90° heading (east), port beams should shift north."""
    from cosma.georef import georeference_ping
    ranges = np.array([5000], dtype=np.uint16)
    intensities = np.array([100], dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=15000, angle_increment_raw=0, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=90.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    assert result.lats[0] > 48.0, "Port beam with east heading should be north of vessel"


def test_multi_beam_480():
    """480 beams across 120° sector, vectorized computation."""
    from cosma.georef import georeference_ping
    num_beams = 480
    ranges = np.full(num_beams, 5000, dtype=np.uint16)
    intensities = np.full(num_beams, 128, dtype=np.uint16)
    result = georeference_ping(
        beam_ranges=ranges, beam_intensities=intensities,
        start_angle_raw=12013, angle_increment_raw=25, range_resolution_mm=2,
        vessel_lat=48.0, vessel_lon=-3.0,
        heading_deg=0.0, pitch_deg=0.0, roll_deg=0.0, heave_m=0.0,
    )
    assert len(result.depths) == 480
    assert len(result.lats) == 480
    nadir_idx = 240
    assert result.depths[nadir_idx] > result.depths[0]
    assert result.depths[nadir_idx] > result.depths[479]
    assert result.across_tracks[0] < 0
    assert result.across_tracks[479] > 0
