import pytest
import math


def test_equirect_project_origin():
    from cosma.gui.geo import equirect_project
    x, y = equirect_project(48.0, -3.0, 48.0, -3.0)
    assert x == pytest.approx(0.0)
    assert y == pytest.approx(0.0)


def test_equirect_project_offset():
    from cosma.gui.geo import equirect_project
    x, y = equirect_project(48.001, -3.001, 48.0, -3.0)
    assert y == pytest.approx(111.32, rel=0.01)
    assert x == pytest.approx(-74.4, rel=0.05)


def test_swath_half_width():
    from cosma.gui.geo import swath_half_width
    hw = swath_half_width(50.0, 120.0)
    assert hw == pytest.approx(50.0 * math.tan(math.radians(60.0)), rel=0.001)


def test_compute_view_transform_single_point():
    """Single point must not cause division by zero."""
    from cosma.gui.geo import compute_view_transform, TrackPoint
    pts = [TrackPoint(48.0, -3.0, 0.0, 0.0)]
    vt = compute_view_transform(pts, 800, 600, margin=50)
    assert vt.scale > 0
    assert vt.offset_x is not None


def test_compute_view_transform_empty():
    from cosma.gui.geo import compute_view_transform
    vt = compute_view_transform([], 800, 600, margin=50)
    assert vt.scale > 0


def test_format_dms_north():
    from cosma.gui.geo import format_dms
    result = format_dms(48.8583)
    assert "48°" in result
    assert "51'" in result


def test_format_coordinate_no_fix():
    """Zero lat and zero lon should indicate no GPS fix."""
    from cosma.gui.geo import format_coordinate
    result = format_coordinate(0.0, is_lat=True)
    assert result == "No Fix"


def test_format_coordinate_valid():
    from cosma.gui.geo import format_coordinate
    result = format_coordinate(48.8583, is_lat=True)
    assert "N" in result or "48°" in result


def test_format_speed_knots():
    from cosma.gui.geo import mps_to_knots
    assert mps_to_knots(1.0) == pytest.approx(1.9438, rel=0.01)
