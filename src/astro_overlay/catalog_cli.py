"""Command-line tools for preparing and inspecting offline star catalogs."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.gaia_dr4 import import_gaia_dr4_csv
from astro_overlay.stellar_catalog import SQLiteStarCatalog


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="astrooverlay-catalog")
    commands = parser.add_subparsers(dest="command", required=True)

    import_command = commands.add_parser(
        "import-gaia-dr4-csv",
        help="Import a Gaia DR4 CSV export.",
    )
    import_command.add_argument("source_file", type=Path)
    import_command.add_argument("database", type=Path)
    import_command.add_argument("--replace", action="store_true")
    import_command.add_argument("--reference-epoch", type=float, default=2017.5)
    import_command.add_argument(
        "--query-file",
        type=Path,
        help="Optional text file containing the ADQL query used to produce the CSV.",
    )

    verify_command = commands.add_parser("verify", help="Verify and summarize a local catalog.")
    verify_command.add_argument("database", type=Path)

    query_command = commands.add_parser(
        "cone",
        help="Query a catalog around an equatorial position.",
    )
    query_command.add_argument("database", type=Path)
    query_command.add_argument("--ra-hours", type=float, required=True)
    query_command.add_argument("--dec-degrees", type=float, required=True)
    query_command.add_argument("--radius-degrees", type=float, required=True)
    query_command.add_argument("--max-magnitude", type=float)
    query_command.add_argument(
        "--observed-at",
        help="Optional timezone-aware ISO-8601 timestamp for proper-motion propagation.",
    )
    query_command.add_argument("--limit", type=int, default=100)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "import-gaia-dr4-csv":
            report = import_gaia_dr4_csv(
                args.source_file,
                args.database,
                replace=args.replace,
                reference_epoch_jyear=args.reference_epoch,
                query_description=(
                    args.query_file.read_text(encoding="utf-8") if args.query_file else None
                ),
            )
            print(f"Imported stars: {report.imported_rows}")
            print(f"Catalog database: {report.database_path}")
            return 0
        catalog = SQLiteStarCatalog(args.database)
        if args.command == "verify":
            summary = {
                "database": str(args.database),
                "star_count": catalog.star_count,
                "metadata": catalog.metadata,
            }
            print(json.dumps(summary, indent=2))
            return 0
        center = EquatorialCoordinate(args.ra_hours, args.dec_degrees)
        observed_at = None
        if args.observed_at:
            observed_at = datetime.fromisoformat(args.observed_at.replace("Z", "+00:00"))
            if observed_at.tzinfo is None or observed_at.utcoffset() is None:
                raise ValueError("--observed-at must include a timezone offset.")
        stars = catalog.query_cone(
            center,
            args.radius_degrees,
            observed_at=observed_at,
            max_magnitude=args.max_magnitude,
            limit=args.limit,
        )
        for star in stars:
            coordinate = (
                star.coordinates_at(observed_at)
                if observed_at is not None
                else star.catalog_coordinates
            )
            print(
                f"{star.object_id}\tRA={coordinate.right_ascension_hours * 15.0:.8f}° "
                f"Dec={coordinate.declination_degrees:+.8f}° G={star.g_magnitude}"
            )
        print(f"Matches: {len(stars)}")
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"Catalog error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
