"""CSV export pipeline — pairs IGX navigation with 83P beam profiles,
drives the georeferencing engine, and writes streaming CSV output."""
import csv
import logging
import pathlib
from dataclasses import dataclass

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
    total_beams: int = 0
    no_detection_beams: int = 0


def export_georeferenced_csv(
    igx_path: pathlib.Path,
    p83_path: pathlib.Path,
    output_path: pathlib.Path,
    skip_no_attitude: bool = False,
    verbose: bool = False,
) -> ExportStats:
    stats = ExportStats()

    igx_pings = list(igx_iterate(igx_path))
    p83_pings = list(p83_iterate(p83_path))

    num_pings = min(len(igx_pings), len(p83_pings))
    stats.total_pings = num_pings

    if num_pings == 0:
        output_path.write_text('')
        return stats

    if len(igx_pings) != len(p83_pings):
        logger.warning(
            "Ping count mismatch: IGX=%d, 83P=%d. Processing %d.",
            len(igx_pings), len(p83_pings), num_pings,
        )

    with open(output_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(CSV_COLUMNS)

        for i in range(num_pings):
            _, nav = igx_pings[i]
            _, hdr, ping_data = p83_pings[i]

            if nav.lat == 0.0 and nav.lon == 0.0:
                stats.skipped_no_gps += 1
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
                heading_deg=nav.heading_deg,
                pitch_deg=nav.pitch_deg,
                roll_deg=nav.roll_deg,
                heave_m=nav.heave_m,
            )

            ts_str = nav.timestamp.strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3]
            stats.processed_pings += 1
            num_beams = len(result.depths)
            stats.total_beams += num_beams

            import numpy as np
            no_det = int(np.isnan(result.depths).sum())
            stats.no_detection_beams += no_det

            for b in range(num_beams):
                writer.writerow([
                    ts_str,
                    i,
                    b,
                    f'{result.lats[b]:.8f}' if not np.isnan(result.lats[b]) else '',
                    f'{result.lons[b]:.8f}' if not np.isnan(result.lons[b]) else '',
                    f'{result.depths[b]:.4f}' if not np.isnan(result.depths[b]) else '',
                    f'{result.heave_m:.4f}',
                    f'{result.intensities[b]:.0f}',
                    f'{result.across_tracks[b]:.4f}' if not np.isnan(result.across_tracks[b]) else '',
                    f'{result.slant_ranges[b]:.4f}' if not np.isnan(result.slant_ranges[b]) else '',
                    f'{result.beam_angles[b]:.2f}',
                ])

    return stats
