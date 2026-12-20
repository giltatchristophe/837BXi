"""CLI entry point for georeferenced CSV export."""
import argparse
import logging
import pathlib
import sys

from cosma.csv_export import export_georeferenced_csv


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Export georeferenced CSV from paired IGX + 83P files.",
    )
    parser.add_argument("--igx", required=True, type=pathlib.Path, help="Path to IGX file")
    parser.add_argument("--p83", required=True, type=pathlib.Path, help="Path to 83P file")
    parser.add_argument("--output", required=True, type=pathlib.Path, help="Output CSV path")
    parser.add_argument("--skip-no-attitude", action="store_true", help="Skip pings with no attitude data")
    parser.add_argument("--verbose", action="store_true", help="Verbose output")

    args = parser.parse_args(argv)

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG)

    if not args.igx.exists():
        print(f"Error: IGX file not found: {args.igx}", file=sys.stderr)
        return 2
    if not args.p83.exists():
        print(f"Error: 83P file not found: {args.p83}", file=sys.stderr)
        return 2

    try:
        stats = export_georeferenced_csv(
            args.igx, args.p83, args.output,
            skip_no_attitude=args.skip_no_attitude,
            verbose=args.verbose,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if stats.igx_total != stats.p83_total:
        print(f"Warning: ping count mismatch IGX={stats.igx_total}, 83P={stats.p83_total}")
    print(f"Processed {stats.processed_pings}/{stats.total_pings} pings, "
          f"{stats.total_beams} beams ({stats.no_detection_beams} no-detection)")
    if stats.skipped_no_gps:
        print(f"  Skipped {stats.skipped_no_gps} pings (no GPS)")
    if stats.skipped_no_heading:
        print(f"  Skipped {stats.skipped_no_heading} pings (no heading)")
    if stats.heading_from_course:
        print(f"  Used course as heading fallback: {stats.heading_from_course} pings")
    if stats.skipped_no_attitude:
        print(f"  Skipped {stats.skipped_no_attitude} pings (no attitude)")
    print(f"Output: {args.output}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
