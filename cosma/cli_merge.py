import argparse
import logging
import pathlib
import sys

from cosma.nav_merge import merge_nav


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Merge Pixhawk navigation from IGX into 83P files"
    )
    parser.add_argument("p83_input", type=pathlib.Path, help="Input .83P file")
    parser.add_argument("igx_input", type=pathlib.Path, help="Input .IGX file")
    parser.add_argument(
        "-o", "--output", type=pathlib.Path, default=None,
        help="Output .83P file (default: <input>_merged.83P)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Enable debug logging",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    if not args.p83_input.exists():
        print(f"Error: 83P file not found: {args.p83_input}", file=sys.stderr)
        return 1
    if not args.igx_input.exists():
        print(f"Error: IGX file not found: {args.igx_input}", file=sys.stderr)
        return 1

    if args.output is None:
        args.output = args.p83_input.with_name(
            args.p83_input.stem + "_merged.83P"
        )

    try:
        result = merge_nav(args.igx_input, args.p83_input, args.output)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    print(f"Merged {result.total_pings} pings")
    print(f"  Nav injected: {result.nav_injected_count}")
    print(f"  No nav (skipped): {result.no_nav_count}")
    print(f"  Output: {result.output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
