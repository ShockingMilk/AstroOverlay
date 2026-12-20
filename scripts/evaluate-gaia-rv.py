#!/usr/bin/env python3
"""Evaluate Gaia DR4 radial-velocity propagation and catalog query performance.

This is an offline, read-only evaluation tool. It reads existing SQLite catalogs
and writes JSON/CSV reports; it does not alter catalogs or production code.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sqlite3
import statistics
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from skyfield.api import SSB, load
from skyfield.api import Star as SkyfieldStar

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import (
    J2000_JD,
    JULIAN_YEAR_DAYS,
    TCB_LB,
    TCB_T0_JD,
    TDB0_SECONDS,
    SQLiteStarCatalog,
    StellarObject,
    _row_to_star,
)

REGIONS = {
    "galactic-center": (266.4051, -28.9362),
    "galactic-anticenter": (86.4040, 28.9362),
    "north-pole": (192.8595, 27.1283),
    "south-pole": (12.8595, -27.1283),
}
MAGNITUDES = ("g14", "g16", "g18")


def parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("Timestamp must include a timezone offset.")
    return parsed


def angular_separation_arcseconds(
    first: EquatorialCoordinate, second: EquatorialCoordinate
) -> float:
    def vector(value: EquatorialCoordinate) -> tuple[float, float, float]:
        ra = math.radians(value.right_ascension_hours * 15.0)
        dec = math.radians(value.declination_degrees)
        return (
            math.cos(dec) * math.cos(ra),
            math.cos(dec) * math.sin(ra),
            math.sin(dec),
        )

    a = vector(first)
    b = vector(second)
    dot = sum(a[i] * b[i] for i in range(3))
    cross = math.sqrt(
        (a[1] * b[2] - a[2] * b[1]) ** 2
        + (a[2] * b[0] - a[0] * b[2]) ** 2
        + (a[0] * b[1] - a[1] * b[0]) ** 2
    )
    return math.degrees(math.atan2(cross, max(-1.0, min(1.0, dot)))) * 3600.0


def tcb_jyear_to_tdb_jd(epoch_jyear: float) -> float:
    jd_tcb = J2000_JD + (epoch_jyear - 2000.0) * JULIAN_YEAR_DAYS
    return jd_tcb - TCB_LB * (jd_tcb - TCB_T0_JD) + TDB0_SECONDS / 86_400.0


def skyfield_reference(star: StellarObject, observed_at: datetime) -> EquatorialCoordinate:
    """Independent Skyfield Star/SSB reference at the requested observation epoch."""
    if not star.has_full_proper_motion or star.parallax_mas is None or star.parallax_mas <= 0:
        raise ValueError("Skyfield reference requires full proper motion and positive parallax.")
    timescale = load.timescale(builtin=True)
    target_time = timescale.from_datetime(observed_at.astimezone(UTC))
    reference = SkyfieldStar(
        ra_hours=star.right_ascension_degrees / 15.0,
        dec_degrees=star.declination_degrees,
        ra_mas_per_year=star.proper_motion_ra_mas_per_year,
        dec_mas_per_year=star.proper_motion_dec_mas_per_year,
        parallax_mas=star.parallax_mas,
        radial_km_per_s=star.effective_radial_velocity_km_per_s,
        epoch=tcb_jyear_to_tdb_jd(star.reference_epoch_jyear),
    )
    position = SSB.at(target_time).observe(reference)
    ra, dec, _ = position.radec()
    return EquatorialCoordinate(ra.hours, dec.degrees)


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def summarize(values: list[float]) -> dict[str, float | None]:
    return {
        "count": len(values),
        "median": statistics.median(values) if values else None,
        "p95": percentile(values, 0.95),
        "maximum": max(values) if values else None,
    }


def locate_baseline(root: Path, magnitude: str, region: str) -> Path:
    """Find exactly one schema-v2 baseline using its recorded Gaia query."""
    root = root.expanduser().resolve()
    expected_limit = int(magnitude.removeprefix("g"))
    candidates: list[Path] = []

    for path in root.rglob("*.sqlite"):
        lowered = str(path).lower()
        if "regional-rv-v3" in lowered or "regional-rv" in lowered:
            continue
        stem = path.stem.lower()
        if stem != region and not stem.startswith(f"{region}-g"):
            continue

        try:
            metadata = SQLiteStarCatalog(path).metadata
        except (OSError, sqlite3.Error, ValueError, RuntimeError):
            continue

        if str(metadata.get("schema_version")) != "2":
            continue

        query_description = str(metadata.get("query_description", ""))
        magnitude_match = re.search(
            r"phot_g_mean_mag\s*<=\s*(\d+(?:\.\d+)?)",
            query_description,
            flags=re.IGNORECASE,
        )
        if magnitude_match is None:
            continue

        if float(magnitude_match.group(1)) != expected_limit:
            continue

        candidates.append(path)

    if len(candidates) != 1:
        details = "\n".join(f"  - {item}" for item in candidates) or "  (none found)"
        raise FileNotFoundError(
            f"Expected exactly one schema-v2 baseline for {magnitude}/{region} "
            f"under {root}; found {len(candidates)}:\n{details}\n"
            "Baseline discovery uses the database metadata query magnitude and "
            "region filename. Check the original regional databases and their "
            "metadata if a match is missing or ambiguous."
        )
    return candidates[0]


def load_sample(database: Path, limit: int) -> list[tuple[str, StellarObject]]:
    """Select deterministic high-PM samples for both Gaia RV provenance paths."""
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        columns = {row[1] for row in connection.execute("PRAGMA table_info(stars)")}
        if not {"radial_velocity_km_per_s", "astrometric_radial_velocity_km_per_s"} <= columns:
            raise ValueError(f"{database} is not a schema-v3 radial-velocity catalog.")
        queries = (
            (
                "astrometric-rv",
                """
                SELECT * FROM stars
                WHERE pmra IS NOT NULL AND pmdec IS NOT NULL
                  AND parallax > 0
                  AND astrometric_radial_velocity_km_per_s IS NOT NULL
                ORDER BY ABS(pmra) + ABS(pmdec) DESC, source_id
                LIMIT ?
                """,
            ),
            (
                "spectroscopic-fallback",
                """
                SELECT * FROM stars
                WHERE pmra IS NOT NULL AND pmdec IS NOT NULL
                  AND parallax > 0
                  AND astrometric_radial_velocity_km_per_s IS NULL
                  AND radial_velocity_km_per_s IS NOT NULL
                ORDER BY ABS(pmra) + ABS(pmdec) DESC, source_id
                LIMIT ?
                """,
            ),
        )
        found: dict[int, tuple[str, StellarObject]] = {}
        for label, query in queries:
            for row in connection.execute(query, (limit,)):
                item = _row_to_star(row)
                found[item.source_id] = (label, item)
    return list(found.values())


def evaluate_propagation(
    database: Path,
    magnitude: str,
    region: str,
    observed_at: datetime,
    sample_limit: int,
) -> list[dict[str, Any]]:
    samples = load_sample(database, sample_limit)
    rows: list[dict[str, Any]] = []
    for provenance, item in samples:
        actual = item.coordinates_at(observed_at)
        reference = skyfield_reference(item, observed_at)
        no_rv = replace(
            item,
            radial_velocity_km_per_s=None,
            astrometric_radial_velocity_km_per_s=None,
        ).coordinates_at(observed_at)
        rows.append(
            {
                "magnitude": magnitude,
                "region": region,
                "database": str(database),
                "source_id": item.source_id,
                "rv_path": provenance,
                "reference_epoch_jyear": item.reference_epoch_jyear,
                "pmra_mas_per_year": item.proper_motion_ra_mas_per_year,
                "pmdec_mas_per_year": item.proper_motion_dec_mas_per_year,
                "parallax_mas": item.parallax_mas,
                "radial_velocity_km_per_s": item.radial_velocity_km_per_s,
                "rv_used_in_astrometry_km_per_s": item.astrometric_radial_velocity_km_per_s,
                "effective_radial_velocity_km_per_s": item.effective_radial_velocity_km_per_s,
                "skyfield_separation_arcsec": angular_separation_arcseconds(actual, reference),
                "rv_contribution_arcsec": angular_separation_arcseconds(actual, no_rv),
            }
        )
    return rows


def benchmark_catalog(
    catalog: SQLiteStarCatalog,
    center: EquatorialCoordinate,
    observed_at: datetime,
    *,
    warmups: int,
    runs: int,
) -> list[dict[str, Any]]:
    results = []
    for mode, epoch in (("catalog-epoch", None), ("propagated-epoch", observed_at)):
        for radius in (0.05, 0.25, 0.50):
            durations_ms: list[float] = []
            match_count = 0
            for iteration in range(warmups + runs):
                started = time.perf_counter_ns()
                matches = catalog.query_cone(
                    center,
                    radius,
                    observed_at=epoch,
                    max_magnitude=None,
                )
                elapsed = (time.perf_counter_ns() - started) / 1_000_000.0
                match_count = len(matches)
                if iteration >= warmups:
                    durations_ms.append(elapsed)
            results.append(
                {
                    "mode": mode,
                    "radius_degrees": radius,
                    "match_count": match_count,
                    **summarize(durations_ms),
                }
            )
    return results


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rv-root",
        type=Path,
        default=Path.home() / ".cache/astrooverlay/catalogs/regional-rv-v3",
    )
    parser.add_argument(
        "--baseline-root",
        type=Path,
        default=Path.home() / ".cache/astrooverlay/catalogs",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("gaia-dr4-rv-evaluation"))
    parser.add_argument(
        "--observed-at",
        type=parse_datetime,
        default=parse_datetime("2026-12-17T00:00:00Z"),
        help=(
            "Fixed, timezone-aware epoch used for reproducible propagation "
            "(default: 2026-12-17T00:00:00Z)."
        ),
    )
    parser.add_argument("--samples-per-rv-path", type=int, default=100)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--runs", type=int, default=15)
    args = parser.parse_args()

    if args.samples_per_rv_path <= 0 or args.warmups < 0 or args.runs <= 0:
        parser.error("Sample count and runs must be positive; warmups cannot be negative.")

    output_dir = args.output_dir.expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)
    propagation_rows: list[dict[str, Any]] = []
    benchmark_rows: list[dict[str, Any]] = []
    dataset_summaries: list[dict[str, Any]] = []

    for magnitude in MAGNITUDES:
        for region, (ra_degrees, dec_degrees) in REGIONS.items():
            rv_database = args.rv_root.expanduser() / magnitude / f"{region}.sqlite"
            baseline_database = locate_baseline(args.baseline_root, magnitude, region)
            if not rv_database.is_file():
                raise FileNotFoundError(f"Missing RV catalog: {rv_database}")

            rv_catalog = SQLiteStarCatalog(rv_database)
            baseline_catalog = SQLiteStarCatalog(baseline_database)
            if rv_catalog.star_count != baseline_catalog.star_count:
                raise ValueError(
                    f"Source-count mismatch for {magnitude}/{region}: "
                    f"baseline={baseline_catalog.star_count}, RV={rv_catalog.star_count}"
                )

            dataset_summaries.append(
                {
                    "magnitude": magnitude,
                    "region": region,
                    "baseline_database": str(baseline_database),
                    "rv_database": str(rv_database),
                    "baseline_star_count": baseline_catalog.star_count,
                    "rv_star_count": rv_catalog.star_count,
                    "baseline_schema_version": baseline_catalog.metadata.get("schema_version"),
                    "rv_schema_version": rv_catalog.metadata.get("schema_version"),
                    "rv_source_sha256": rv_catalog.metadata.get("source_sha256"),
                }
            )

            propagation_rows.extend(
                evaluate_propagation(
                    rv_database,
                    magnitude,
                    region,
                    args.observed_at,
                    args.samples_per_rv_path,
                )
            )

            center = EquatorialCoordinate(ra_degrees / 15.0, dec_degrees)
            for catalog_label, catalog in (
                ("baseline", baseline_catalog),
                ("radial-velocity", rv_catalog),
            ):
                for result in benchmark_catalog(
                    catalog,
                    center,
                    args.observed_at,
                    warmups=args.warmups,
                    runs=args.runs,
                ):
                    benchmark_rows.append(
                        {
                            "magnitude": magnitude,
                            "region": region,
                            "catalog": catalog_label,
                            "database": str(
                                baseline_database if catalog_label == "baseline" else rv_database
                            ),
                            **result,
                        }
                    )
            sample_count = sum(
                row["magnitude"] == magnitude and row["region"] == region
                for row in propagation_rows
            )
            print(
                f"Evaluated {magnitude}/{region}: {rv_catalog.star_count:,} sources; "
                f"{sample_count} propagation samples."
            )

    write_csv(output_dir / "propagation-samples.csv", propagation_rows)
    write_csv(output_dir / "query-benchmarks.csv", benchmark_rows)

    errors = [float(row["skyfield_separation_arcsec"]) for row in propagation_rows]
    contributions = [float(row["rv_contribution_arcsec"]) for row in propagation_rows]
    summary = {
        "evaluation": "Gaia DR4 radial-velocity propagation and catalog performance",
        "observed_at_utc": args.observed_at.astimezone(UTC).isoformat(),
        "sample_limit_per_rv_provenance_path_per_catalog": args.samples_per_rv_path,
        "warmups": args.warmups,
        "timed_runs": args.runs,
        "dataset_pairs": dataset_summaries,
        "propagation": {
            "sample_count": len(propagation_rows),
            "skyfield_reference_separation_arcsec": summarize(errors),
            "rv_vs_no_rv_angular_contribution_arcsec": summarize(contributions),
            "astrometric_rv_samples": sum(
                row["rv_path"] == "astrometric-rv" for row in propagation_rows
            ),
            "spectroscopic_fallback_samples": sum(
                row["rv_path"] == "spectroscopic-fallback" for row in propagation_rows
            ),
        },
        "query_benchmark_rows": len(benchmark_rows),
        "notes": [
            "Skyfield Star/SSB is used as an independent propagation reference.",
            (
                "The reference comparison is barycentric astrometric direction, "
                "not topocentric apparent place."
            ),
            (
                "RV contribution is the angular separation between the same source "
                "propagated with its effective RV and with both RV fields removed."
            ),
            (
                "Query timings are local warm-cache measurements; they are not "
                "Raspberry Pi performance claims."
            ),
            (
                "The script requires one matching original baseline database per "
                "magnitude/region pair."
            ),
        ],
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"\nPropagation samples: {len(propagation_rows):,}")
    print(
        "Skyfield separation (arcsec): "
        f"median={summary['propagation']['skyfield_reference_separation_arcsec']['median']}, "
        f"p95={summary['propagation']['skyfield_reference_separation_arcsec']['p95']}, "
        f"max={summary['propagation']['skyfield_reference_separation_arcsec']['maximum']}"
    )
    print(
        "RV contribution (arcsec): "
        f"median={summary['propagation']['rv_vs_no_rv_angular_contribution_arcsec']['median']}, "
        f"p95={summary['propagation']['rv_vs_no_rv_angular_contribution_arcsec']['p95']}, "
        f"max={summary['propagation']['rv_vs_no_rv_angular_contribution_arcsec']['maximum']}"
    )
    print(f"Reports: {output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        print(f"Evaluation failed: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
