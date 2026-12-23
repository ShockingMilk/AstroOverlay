"""Benchmark adaptive visible-star updates against fresh SQLite catalog queries.

This is a standalone evaluation tool. It does not modify production catalogs
or production cache settings.

Example:
    catalog_dir="$HOME/.cache/astrooverlay/catalogs/regional-g18"

    python benchmarks/visible_star_cache_benchmark.py \\
        --catalog "galactic-center=$catalog_dir/galactic-center-g18.sqlite" \\
        --catalog "galactic-anticenter=$catalog_dir/galactic-anticenter-g18.sqlite" \\
        --catalog "north-pole=$catalog_dir/north-pole-g18.sqlite" \\
        --catalog "south-pole=$catalog_dir/south-pole-g18.sqlite" \\
        --output benchmark-results/visible-star-cache-adaptive.json
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
import tracemalloc
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import SQLiteStarCatalog
from astro_overlay.visible_stars import VisibleStarCache

REGIONS = {
    "galactic-center": EquatorialCoordinate(266.4051 / 15.0, -28.9362),
    "galactic-anticenter": EquatorialCoordinate(86.4040 / 15.0, 28.9362),
    "north-pole": EquatorialCoordinate(192.8595 / 15.0, 27.1283),
    "south-pole": EquatorialCoordinate(12.8595 / 15.0, -27.1283),
}

FIELD_RADII_DEGREES = (0.05, 0.10, 0.20)
MAGNITUDE_LIMITS = (12.0, 14.0, 16.0, 18.0)

CACHE_MARGIN_DEGREES = 0.25
CACHE_MAX_AGE_SECONDS = 3600.0
POINTING_SHIFT_FRACTION = 0.5
MAX_CACHED_CANDIDATES = 1500

DEFAULT_REPEATS = 50
DEFAULT_WARMUPS = 5


@dataclass(frozen=True)
class TimingSummary:
    count: int
    mean_ms: float
    median_ms: float
    p95_ms: float
    minimum_ms: float
    maximum_ms: float


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0

    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)

    if lower == upper:
        return ordered[lower]

    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def summarize(values: list[float]) -> TimingSummary:
    if not values:
        return TimingSummary(0, 0.0, 0.0, 0.0, 0.0, 0.0)

    return TimingSummary(
        count=len(values),
        mean_ms=statistics.fmean(values),
        median_ms=statistics.median(values),
        p95_ms=percentile(values, 0.95),
        minimum_ms=min(values),
        maximum_ms=max(values),
    )


def elapsed_ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000.0


def parse_catalog_argument(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("Catalog must use NAME=PATH syntax.")

    name, raw_path = value.split("=", 1)
    name = name.strip()
    path = Path(raw_path).expanduser()

    if not name:
        raise argparse.ArgumentTypeError("Catalog name cannot be empty.")

    if not path.is_file():
        raise argparse.ArgumentTypeError(f"Catalog database does not exist: {path}")

    return name, path


def coordinate_offset(
    center: EquatorialCoordinate,
    east_degrees: float,
    north_degrees: float = 0.0,
) -> EquatorialCoordinate:
    """Apply a small local angular offset to a field center."""
    dec = center.declination_degrees
    ra_scale = max(1e-8, abs(math.cos(math.radians(dec))))

    ra_degrees = center.right_ascension_hours * 15.0 + east_degrees / ra_scale
    dec_degrees = dec + north_degrees

    return EquatorialCoordinate(
        (ra_degrees % 360.0) / 15.0,
        max(-90.0, min(90.0, dec_degrees)),
    )


def visible_ids(snapshot: Any) -> tuple[int, ...]:
    return tuple(item.star.source_id for item in snapshot.stars)


def run_case(
    *,
    name: str,
    catalog: SQLiteStarCatalog,
    center: EquatorialCoordinate,
    radius_degrees: float,
    max_magnitude: float,
    repeats: int,
    warmups: int,
    max_cached_candidates: int,
) -> dict[str, Any]:
    cache = VisibleStarCache(
        catalog,
        margin_degrees=CACHE_MARGIN_DEGREES,
        max_cache_age_seconds=CACHE_MAX_AGE_SECONDS,
        pointing_shift_fraction=POINTING_SHIFT_FRACTION,
        max_cached_candidates=max_cached_candidates,
    )

    start_time = datetime(2026, 12, 19, 20, 0, tzinfo=UTC)

    started = time.perf_counter()
    initial_snapshot = cache.update(
        center,
        radius_degrees,
        start_time,
        max_magnitude=max_magnitude,
    )
    initial_cache_ms = elapsed_ms(started)

    started = time.perf_counter()
    initial_fresh = catalog.query_cone(
        center,
        radius_degrees,
        observed_at=start_time,
        max_magnitude=max_magnitude,
    )
    initial_fresh_ms = elapsed_ms(started)

    if visible_ids(initial_snapshot) != tuple(star.source_id for star in initial_fresh):
        raise RuntimeError(f"{name}: initial adaptive and fresh results differ.")

    cached_times: list[float] = []
    fresh_times: list[float] = []
    candidate_counts: list[int] = []
    visible_counts: list[int] = []
    strategy_counts = {
        VisibleStarCache.CACHED_STRATEGY: 0,
        VisibleStarCache.DIRECT_STRATEGY: 0,
    }
    refreshes = 0
    result_checks = 0

    total_iterations = warmups + repeats

    for iteration in range(total_iterations):
        observed_at = start_time + timedelta(seconds=iteration + 1)
        current_center = (
            coordinate_offset(center, east_degrees=0.01, north_degrees=-0.005)
            if iteration % 2
            else center
        )

        started = time.perf_counter()
        snapshot = cache.update(
            current_center,
            radius_degrees,
            observed_at,
            max_magnitude=max_magnitude,
        )
        adaptive_duration = elapsed_ms(started)

        started = time.perf_counter()
        fresh = catalog.query_cone(
            current_center,
            radius_degrees,
            observed_at=observed_at,
            max_magnitude=max_magnitude,
        )
        fresh_duration = elapsed_ms(started)

        adaptive_result = visible_ids(snapshot)
        fresh_result = tuple(star.source_id for star in fresh)
        if adaptive_result != fresh_result:
            raise RuntimeError(
                f"{name}: adaptive and fresh results differ at iteration "
                f"{iteration}. Adaptive={len(adaptive_result)}, "
                f"fresh={len(fresh_result)}."
            )

        result_checks += 1

        if iteration >= warmups:
            strategy_counts[snapshot.strategy] += 1
            cached_times.append(adaptive_duration)
            fresh_times.append(fresh_duration)
            candidate_counts.append(snapshot.candidate_count)
            visible_counts.append(len(snapshot.stars))
            refreshes += int(snapshot.refreshed)

    moved_center = coordinate_offset(center, east_degrees=CACHE_MARGIN_DEGREES)
    refresh_time = start_time + timedelta(seconds=total_iterations + 1)
    before_refresh_count = cache.refresh_count

    started = time.perf_counter()
    moved_snapshot = cache.update(
        moved_center,
        radius_degrees,
        refresh_time,
        max_magnitude=max_magnitude,
    )
    forced_refresh_ms = elapsed_ms(started)
    refresh_occurred = cache.refresh_count > before_refresh_count

    moved_fresh = catalog.query_cone(
        moved_center,
        radius_degrees,
        observed_at=refresh_time,
        max_magnitude=max_magnitude,
    )
    if visible_ids(moved_snapshot) != tuple(star.source_id for star in moved_fresh):
        raise RuntimeError(f"{name}: results differ after pointing-triggered refresh.")

    tracemalloc.start()
    cache_for_memory = VisibleStarCache(
        catalog,
        margin_degrees=CACHE_MARGIN_DEGREES,
        max_cache_age_seconds=CACHE_MAX_AGE_SECONDS,
        max_cached_candidates=max_cached_candidates,
    )
    memory_time = start_time + timedelta(seconds=total_iterations + 2)
    memory_snapshot = cache_for_memory.update(
        center,
        radius_degrees,
        memory_time,
        max_magnitude=max_magnitude,
    )
    current_bytes, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    mean_adaptive = statistics.fmean(cached_times)
    mean_fresh = statistics.fmean(fresh_times)

    return {
        "catalog": name,
        "catalog_star_count": catalog.star_count,
        "field_radius_degrees": radius_degrees,
        "max_magnitude": max_magnitude,
        "warmups": warmups,
        "repeats": repeats,
        "initial_adaptive_update_ms": initial_cache_ms,
        "initial_fresh_query_ms": initial_fresh_ms,
        "adaptive_update_timing": asdict(summarize(cached_times)),
        "fresh_query_timing": asdict(summarize(fresh_times)),
        "mean_speedup": mean_fresh / mean_adaptive if mean_adaptive > 0 else None,
        "strategy": initial_snapshot.strategy,
        "strategy_counts_during_repeats": strategy_counts,
        "candidate_count_mean": statistics.fmean(candidate_counts),
        "visible_count_mean": statistics.fmean(visible_counts),
        "candidate_count_max": max(candidate_counts, default=0),
        "visible_count_max": max(visible_counts, default=0),
        "successful_strategy_refreshes_during_repeats": refreshes,
        "total_strategy_refresh_count_before_forced_refresh": (
            cache.refresh_count - int(refresh_occurred)
        ),
        "forced_refresh_ms": forced_refresh_ms,
        "pointing_refresh_verified": refresh_occurred,
        "result_comparisons_passed": result_checks + 2,
        "memory_current_bytes": current_bytes,
        "memory_peak_bytes": peak_bytes,
        "memory_candidate_count": memory_snapshot.candidate_count,
        "memory_strategy": memory_snapshot.strategy,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark adaptive visible-star updates against fresh SQLite Gaia DR4 cone queries."
        )
    )
    parser.add_argument(
        "--catalog",
        action="append",
        type=parse_catalog_argument,
        required=True,
        metavar="NAME=PATH",
        help="Catalog database; may be supplied multiple times.",
    )
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
    parser.add_argument("--warmups", type=int, default=DEFAULT_WARMUPS)
    parser.add_argument(
        "--max-cached-candidates",
        type=int,
        default=MAX_CACHED_CANDIDATES,
        help=(
            "Maximum margin-query candidate count retained in memory; larger "
            "populations use direct catalog queries (default: %(default)s)."
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmark-results/visible-star-cache-adaptive.json"),
    )

    args = parser.parse_args()

    if args.repeats <= 0:
        parser.error("--repeats must be positive.")
    if args.warmups < 0:
        parser.error("--warmups cannot be negative.")
    if args.max_cached_candidates < 0:
        parser.error("--max-cached-candidates cannot be negative.")

    results: list[dict[str, Any]] = []
    catalog_summaries: list[dict[str, Any]] = []

    for name, path in args.catalog:
        print(f"\n===== {name} =====")
        print(f"Database: {path}")

        catalog = SQLiteStarCatalog(path)
        catalog_summaries.append(
            {
                "name": name,
                "database": str(path.resolve()),
                "star_count": catalog.star_count,
                "metadata": catalog.metadata,
            }
        )

        if name not in REGIONS:
            expected = ", ".join(REGIONS)
            raise ValueError(f"Unknown region '{name}'. Expected one of: {expected}")

        for radius in FIELD_RADII_DEGREES:
            for magnitude in MAGNITUDE_LIMITS:
                print(
                    f"  radius={radius:.2f}° G<={magnitude:.0f} ...",
                    end=" ",
                    flush=True,
                )
                result = run_case(
                    name=name,
                    catalog=catalog,
                    center=REGIONS[name],
                    radius_degrees=radius,
                    max_magnitude=magnitude,
                    repeats=args.repeats,
                    warmups=args.warmups,
                    max_cached_candidates=args.max_cached_candidates,
                )
                results.append(result)
                print(
                    f"strategy={result['strategy']}, "
                    f"adaptive={result['adaptive_update_timing']['median_ms']:.3f} ms, "
                    f"fresh={result['fresh_query_timing']['median_ms']:.3f} ms, "
                    f"speedup={result['mean_speedup']:.2f}x, "
                    f"candidates={result['candidate_count_mean']:.1f}, "
                    f"visible={result['visible_count_mean']:.1f}"
                )

    report = {
        "benchmark": "AstroOverlay adaptive visible-star cache",
        "format_version": "2.0.0",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "python_version": sys.version,
        "platform": sys.platform,
        "configuration": {
            "cache_margin_degrees": CACHE_MARGIN_DEGREES,
            "cache_max_age_seconds": CACHE_MAX_AGE_SECONDS,
            "pointing_shift_fraction": POINTING_SHIFT_FRACTION,
            "max_cached_candidates": args.max_cached_candidates,
            "field_radii_degrees": FIELD_RADII_DEGREES,
            "magnitude_limits": MAGNITUDE_LIMITS,
            "repeats": args.repeats,
            "warmups": args.warmups,
        },
        "catalogs": catalog_summaries,
        "results": results,
    }

    output_path = args.output.expanduser()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    strategy_totals = {
        VisibleStarCache.CACHED_STRATEGY: sum(
            item["strategy"] == VisibleStarCache.CACHED_STRATEGY for item in results
        ),
        VisibleStarCache.DIRECT_STRATEGY: sum(
            item["strategy"] == VisibleStarCache.DIRECT_STRATEGY for item in results
        ),
    }

    print("\n===== ADAPTIVE BENCHMARK SUMMARY =====")
    print(f"Cases: {len(results)}")
    print(
        f"Result comparisons: {sum(item['result_comparisons_passed'] for item in results)} passed"
    )
    print(
        "Pointing refresh checks: "
        f"{sum(bool(item['pointing_refresh_verified']) for item in results)} "
        f"/ {len(results)} passed"
    )
    print(f"Strategy selections: {strategy_totals}")
    print(f"JSON report: {output_path.resolve()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
