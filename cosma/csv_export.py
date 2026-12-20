"""CSV export pipeline — pairs IGX navigation with 83P beam profiles,
drives the georeferencing engine, and writes streaming CSV output."""
import csv
import logging
import pathlib
from dataclasses import dataclass

import numpy as np

from cosma.igx_reader import iterate_pings as igx_iterate
from cosma.p83_format import iterate_pings as p83_iterate, read_beam_profiles
from cosma.georef import georeference_ping

logger = logging.getLogger(__name__)

CSV_COLUMNS = [
    'timestamp', 'ping_number', 'beam_number',
    'lat', 'lon', 'depth_m', 'heave_m',
    'intensity', 'across_track_m', 'slant_range_m', 'beam_angle_deg',
]


@dataclass
class ExportStats:
    total_pings: int = 0
    processed_pings: int = 0
    skipped_no_gps: int = 0
    skipped_no_heading: int = 0
    skipped_no_attitude: int = 0
    heading_from_course: int = 0
    total_beams: int = 0
    no_detection_beams: int = 0
    igx_total: int = 0
    p83_total: int = 0


class _CountingIter:
    """Wraps an iterator to count how many items were consumed, including
    the extra item zip() pulls from the longer iterator before stopping."""
    __slots__ = ('_it', 'count')

    def __init__(self, it):
        self._it = iter(it)
        self.count = 0

    def __iter__(self):
        return self

    def __next__(self):
        val = next(self._it)
        self.count += 1
        return val


def _format_ping_rows(result, ts_str, ping_index):
    """Vectorized formatting of one ping's beams into CSV row strings."""
    n = len(result.depths)

    nan_mask = np.isnan(result.depths)

    lats_s = np.where(nan_mask, '', [f'{v:.8f}' for v in result.lats])
    lons_s = np.where(nan_mask, '', [f'{v:.8f}' for v in result.lons])
    depths_s = np.where(nan_mask, '', [f'{v:.4f}' for v in result.depths])
    heave_s = f'{result.heave_m:.4f}'
    intensities_s = [f'{v:.0f}' for v in result.intensities]
    across_s = np.where(nan_mask, '', [f'{v:.4f}' for v in result.across_tracks])
    slant_s = np.where(nan_mask, '', [f'{v:.4f}' for v in result.slant_ranges])
    angles_s = [f'{v:.2f}' for v in result.beam_angles]

    rows = []
    for b in range(n):
        rows.append([
            ts_str, ping_index, b,
            lats_s[b], lons_s[b], depths_s[b], heave_s,
            intensities_s[b], across_s[b], slant_s[b], angles_s[b],
        ])
    return rows, int(nan_mask.sum())


def export_georeferenced_csv(
    igx_path: pathlib.Path,
    p83_path: pathlib.Path,
    output_path: pathlib.Path,
    skip_no_attitude: bool = False,
    verbose: bool = False,
    progress_callback=None,
) -> ExportStats:
    stats = ExportStats()

    out_resolved = pathlib.Path(output_path).resolve()
    if out_resolved == pathlib.Path(igx_path).resolve():
        raise ValueError("Output path must not be the IGX input file")
    if out_resolved == pathlib.Path(p83_path).resolve():
        raise ValueError("Output path must not be the 83P input file")

    igx_counted = _CountingIter(igx_iterate(igx_path))
    p83_counted = _CountingIter(p83_iterate(p83_path))

    p83_size = pathlib.Path(p83_path).stat().st_size if pathlib.Path(p83_path).exists() else 0
    estimated_total = 0

    with open(output_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(CSV_COLUMNS)

        for (igx_idx, nav), (p83_idx, hdr, ping_data) in zip(
            igx_counted, p83_counted
        ):
            stats.total_pings += 1
            if estimated_total == 0 and hdr.total_bytes > 0:
                estimated_total = max(1, p83_size // hdr.total_bytes)
            ping_number = stats.total_pings - 1

            if nav.lat == 0.0 and nav.lon == 0.0:
                stats.skipped_no_gps += 1
                if verbose:
                    logger.info("Ping %d: skipped (no GPS: lat=0, lon=0)", ping_number)
                continue

            heading = nav.heading_deg
            if heading == 0.0:
                if nav.course_deg != 0.0:
                    heading = nav.course_deg
                    stats.heading_from_course += 1
                    if verbose:
                        logger.info("Ping %d: using course %.1f as heading fallback", ping_number, heading)
                else:
                    stats.skipped_no_heading += 1
                    if verbose:
                        logger.info("Ping %d: skipped (no heading)", ping_number)
                    continue

            if skip_no_attitude and nav.pitch_deg == 0.0 and nav.roll_deg == 0.0:
                stats.skipped_no_attitude += 1
                if verbose:
                    logger.info("Ping %d: skipped (no attitude)", ping_number)
                continue

            ranges, intensities = read_beam_profiles(ping_data, hdr)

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

            ts_str = nav.timestamp.strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3]
            stats.processed_pings += 1
            num_beams = len(result.depths)
            stats.total_beams += num_beams

            rows, no_det = _format_ping_rows(result, ts_str, ping_number)
            stats.no_detection_beams += no_det
            writer.writerows(rows)

            if progress_callback is not None:
                progress_callback(stats.total_pings, estimated_total if estimated_total > 0 else stats.total_pings)

    # Drain remaining to get total counts for mismatch detection
    for _ in igx_counted:
        pass
    for _ in p83_counted:
        pass
    stats.igx_total = igx_counted.count
    stats.p83_total = p83_counted.count

    if progress_callback is not None:
        progress_callback(stats.total_pings, stats.total_pings)

    if stats.igx_total != stats.p83_total:
        logger.warning(
            "Ping count mismatch: IGX=%d, 83P=%d. Processed %d pairs.",
            stats.igx_total, stats.p83_total, stats.total_pings,
        )

    return stats
