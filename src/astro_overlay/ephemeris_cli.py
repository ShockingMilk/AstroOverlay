"""Command-line entry point for explicit DE440s preparation and verification."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from astro_overlay.ephemeris import (
    EphemerisError,
    manifest_path,
    prepare_de440s,
    validate_prepared_ephemeris,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare or verify the local JPL DE440s astronomy ephemeris."
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        help="Override the per-user ephemeris cache directory.",
    )
    parser.add_argument(
        "--source-file",
        type=Path,
        help="Copy an existing local DE440s file instead of downloading it.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly replace an existing DE440s file and manifest.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify the existing local files without making network requests.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.verify_only:
            if args.overwrite or args.source_file is not None:
                raise EphemerisError(
                    "--verify-only cannot be combined with --overwrite or --source-file."
                )
            path, _ = validate_prepared_ephemeris(args.cache_dir)
            print(f"DE440s verified: {path}")
        else:
            result = prepare_de440s(
                args.cache_dir,
                overwrite=args.overwrite,
                source_file=args.source_file,
            )
            print(f"DE440s manifest: {result}")
            print(f"Cache directory: {manifest_path(args.cache_dir).parent}")
    except EphemerisError as exc:
        print(f"Ephemeris error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
