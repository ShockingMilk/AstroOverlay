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
    imp = commands.add_parser("import-gaia-dr4-csv", help="Import a Gaia DR4 CSV export.")
    imp.add_argument("source_file", type=Path)
    imp.add_argument("database", type=Path)
    imp.add_argument("--replace", action="store_true")
    imp.add_argument("--query-file", type=Path)
    verify = commands.add_parser("verify", help="Verify and summarize a local catalog.")
    verify.add_argument("database", type=Path)
    cone = commands.add_parser("cone", help="Query a catalog around an equatorial position.")
    cone.add_argument("database", type=Path)
    cone.add_argument("--ra-hours", type=float, required=True)
    cone.add_argument("--dec-degrees", type=float, required=True)
    cone.add_argument("--radius-degrees", type=float, required=True)
    cone.add_argument("--max-magnitude", type=float)
    cone.add_argument("--observed-at", help="Timezone-aware ISO-8601 timestamp.")
    cone.add_argument("--limit", type=int, default=100)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "import-gaia-dr4-csv":
            report = import_gaia_dr4_csv(
                args.source_file,
                args.database,
                replace=args.replace,
                query_description=args.query_file.read_text(encoding="utf-8")
                if args.query_file
                else None,
            )
            print(f"Imported stars: {report.imported_rows}")
            print(f"Catalog database: {report.database_path}")
            return 0
        catalog = SQLiteStarCatalog(args.database)
        if args.command == "verify":
            print(
                json.dumps(
                    {
                        "database": str(args.database),
                        "star_count": catalog.star_count,
                        "metadata": catalog.metadata,
                    },
                    indent=2,
                )
            )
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
            pos = star.coordinates_at(observed_at) if observed_at else star.catalog_coordinates
            print(
                f"{star.object_id}\tRA={pos.right_ascension_hours * 15:.8f}° "
                f"Dec={pos.declination_degrees:+.8f}° G={star.g_magnitude}"
            )
        print(f"Matches: {len(stars)}")
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"Catalog error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
