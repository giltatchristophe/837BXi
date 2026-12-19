import math
from collections import namedtuple

TrackPoint = namedtuple('TrackPoint', ['lat', 'lon', 'heading', 'timestamp'])
ViewTransform = namedtuple('ViewTransform', ['scale', 'offset_x', 'offset_y', 'center_lat', 'center_lon'])

_M_PER_DEG = 111320.0
_DEFAULT_EXTENT_M = 200.0


def equirect_project(lat, lon, center_lat, center_lon):
    center_lat_rad = math.radians(center_lat)
    x = (lon - center_lon) * _M_PER_DEG * math.cos(center_lat_rad)
    y = (lat - center_lat) * _M_PER_DEG
    return x, y


def compute_view_transform(points, widget_w, widget_h, margin=50):
    if not points:
        return ViewTransform(
            scale=1.0,
            offset_x=widget_w / 2,
            offset_y=widget_h / 2,
            center_lat=0.0,
            center_lon=0.0,
        )

    center_lat = sum(p.lat for p in points) / len(points)
    center_lon = sum(p.lon for p in points) / len(points)

    projected = [equirect_project(p.lat, p.lon, center_lat, center_lon) for p in points]
    xs = [p[0] for p in projected]
    ys = [p[1] for p in projected]

    extent_x = max(xs) - min(xs)
    extent_y = max(ys) - min(ys)

    if extent_x < _DEFAULT_EXTENT_M:
        extent_x = _DEFAULT_EXTENT_M
    if extent_y < _DEFAULT_EXTENT_M:
        extent_y = _DEFAULT_EXTENT_M

    avail_w = widget_w - 2 * margin
    avail_h = widget_h - 2 * margin

    scale = min(avail_w / extent_x, avail_h / extent_y)

    cx = (min(xs) + max(xs)) / 2
    cy = (min(ys) + max(ys)) / 2

    offset_x = widget_w / 2 - cx * scale
    offset_y = widget_h / 2 + cy * scale

    return ViewTransform(
        scale=scale,
        offset_x=offset_x,
        offset_y=offset_y,
        center_lat=center_lat,
        center_lon=center_lon,
    )


def swath_half_width(depth_m, sector_deg=120.0):
    return depth_m * math.tan(math.radians(sector_deg / 2))


def format_dms(deg):
    sign = -1 if deg < 0 else 1
    deg_abs = abs(deg)
    d = int(deg_abs)
    m_full = (deg_abs - d) * 60
    m = int(m_full)
    s = (m_full - m) * 60
    return f"{sign * d}\u00b0{m:02d}'{s:05.2f}\""


def format_coordinate(deg, is_lat=True):
    if deg == 0.0:
        return "No Fix"
    suffix = ("N" if deg >= 0 else "S") if is_lat else ("E" if deg >= 0 else "W")
    dms = format_dms(abs(deg))
    return f"{dms} {suffix}"


def mps_to_knots(mps):
    return mps * 1.9438444924574
