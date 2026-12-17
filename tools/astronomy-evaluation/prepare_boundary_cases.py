"""Prepare targeted boundary-condition cases for the AstroOverlay engine evaluation.

This development-only helper uses the existing Skyfield evaluation adapter to
locate deterministic solar boundary conditions, then writes a normal
solar-system-cases.json file. JPL Horizons reference preparation and engine
evaluation remain separate explicit commands in solar_system.py.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
EVALUATOR_PATH = ROOT / "tools" / "astronomy-evaluation" / "solar_system.py"
DEFAULT_CACHE = Path.home() / ".cache" / "astrooverlay" / "astronomy-evaluation"
DEFAULT_OUTPUT = ROOT / "tools" / "astronomy-evaluation" / "solar-system-boundary-cases.json"

BODIES = [
    {"name": "sun", "horizons_id": "10"},
    {"name": "moon", "horizons_id": "301"},
    {"name": "mercury", "horizons_id": "199"},
    {"name": "venus", "horizons_id": "299"},
    {"name": "mars", "horizons_id": "499"},
    {"name": "jupiter", "horizons_id": "599"},
    {"name": "saturn", "horizons_id": "699"},
]

ASHBURN = {
    "latitude_degrees": 39.0438,
    "longitude_degrees": -77.4874,
    "elevation_meters": 90.0,
}
TROPIC = {
    "latitude_degrees": 23.4393,
    "longitude_degrees": 0.0,
    "elevation_meters": 0.0,
}
TROMSO = {
    "latitude_degrees": 69.6492,
    "longitude_degrees": 18.9553,
    "elevation_meters": 10.0,
}
LONGYEARBYEN = {
    "latitude_degrees": 78.2232,
    "longitude_degrees": 15.6469,
    "elevation_meters": 20.0,
}


def load_evaluator(path: Path) -> Any:
    """Load the existing evaluation module without requiring it to be a package."""
    spec = importlib.util.spec_from_file_location("astrooverlay_solar_system_eval", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load evaluation module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def circular_distance_degrees(first: float, second: float) -> float:
    """Return the shortest unsigned angular distance on a circle."""
    return abs((first - second + 180.0) % 360.0 - 180.0)


def _sun_case(module: Any, observer: dict[str, float], moment: datetime) -> Any:
    return module.SolarCase(
        case_id="candidate-sun",
        body="sun",
        horizons_id="10",
        observer_id="candidate",
        latitude_degrees=observer["latitude_degrees"],
        longitude_degrees=observer["longitude_degrees"],
        elevation_meters=observer["elevation_meters"],
        observed_at_utc=moment.astimezone(UTC),
    )


def _sun_position(adapter: Any, module: Any, observer: dict[str, float], moment: datetime) -> Any:
    return adapter.calculate(_sun_case(module, observer, moment))


def find_altitude_crossing(
    adapter: Any,
    module: Any,
    observer: dict[str, float],
    start: datetime,
    end: datetime,
    *,
    target_altitude: float,
    sample_minutes: int = 10,
) -> datetime:
    """Find a crossing of a target solar altitude with bracketed bisection."""
    if end <= start or sample_minutes < 1:
        raise ValueError("A positive search interval and sample step are required.")

    step = timedelta(minutes=sample_minutes)
    left = start
    left_value = _sun_position(adapter, module, observer, left).altitude_degrees - target_altitude

    while left < end:
        right = min(left + step, end)
        right_value = (
            _sun_position(adapter, module, observer, right).altitude_degrees - target_altitude
        )

        if left_value == 0.0:
            return left
        if right_value == 0.0:
            return right
        if (left_value < 0.0 and right_value > 0.0) or (left_value > 0.0 and right_value < 0.0):
            low, high = left, right
            low_value = left_value
            for _ in range(48):
                middle = low + (high - low) / 2
                middle_value = (
                    _sun_position(adapter, module, observer, middle).altitude_degrees
                    - target_altitude
                )
                if abs((high - low).total_seconds()) <= 0.25:
                    break
                if (low_value <= 0.0 <= middle_value) or (low_value >= 0.0 >= middle_value):
                    high = middle
                else:
                    low = middle
                    low_value = middle_value
            return low + (high - low) / 2

        left, left_value = right, right_value

    raise RuntimeError(f"No solar altitude crossing of {target_altitude}° in the search interval.")


def find_maximum_altitude(
    adapter: Any,
    module: Any,
    observer: dict[str, float],
    start: datetime,
    end: datetime,
    *,
    sample_minutes: int = 1,
) -> tuple[datetime, float]:
    """Find the sampled maximum solar altitude within a bounded interval."""
    best_time = start
    best_altitude = -90.0
    moment = start
    step = timedelta(minutes=sample_minutes)
    while moment <= end:
        altitude = _sun_position(adapter, module, observer, moment).altitude_degrees
        if altitude > best_altitude:
            best_time, best_altitude = moment, altitude
        moment += step
    return best_time, best_altitude


def find_nearest_azimuth(
    adapter: Any,
    module: Any,
    observer: dict[str, float],
    start: datetime,
    end: datetime,
    *,
    target_azimuth: float = 0.0,
    sample_minutes: int = 2,
) -> tuple[datetime, float, float]:
    """Find the sampled time closest to a requested azimuth, including wraparound."""
    best_time = start
    best_azimuth = 0.0
    best_distance = math.inf
    moment = start
    step = timedelta(minutes=sample_minutes)
    while moment <= end:
        position = _sun_position(adapter, module, observer, moment)
        distance = circular_distance_degrees(position.azimuth_degrees, target_azimuth)
        if distance < best_distance:
            best_time = moment
            best_azimuth = position.azimuth_degrees
            best_distance = distance
        moment += step
    return best_time, best_azimuth, best_distance


def read_kernel_coverage(cache_dir: Path) -> tuple[datetime, datetime]:
    manifest_path = cache_dir / "skyfield-kernels.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    coverage = payload.get("date_coverage", {})
    try:
        start = datetime.fromisoformat(coverage["start"]).replace(tzinfo=UTC)
        end = datetime.fromisoformat(coverage["end"]).replace(tzinfo=UTC) + timedelta(days=1)
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("Skyfield manifest has invalid date_coverage.") from exc
    if end <= start:
        raise RuntimeError("Skyfield manifest coverage end must follow its start.")
    # Stay one full day plus one hour inside the nominal excerpt boundaries.
    # The existing kernel-preparation workflow reserves a one-day margin around
    # configured observation dates, so these samples remain within that contract.
    return start + timedelta(days=1, hours=1), end - timedelta(days=1, hours=1)


def observer_record(
    observer_id: str,
    coordinates: dict[str, float],
    moment: datetime,
) -> dict[str, Any]:
    return {
        "id": observer_id,
        **coordinates,
        "observed_at_utc": moment.astimezone(UTC).isoformat().replace("+00:00", "Z"),
    }


def build_boundary_payload(
    adapter: Any,
    module: Any,
    cache_dir: Path,
) -> dict[str, Any]:
    """Discover horizon, zenith, azimuth, latitude, and coverage cases."""
    observers: list[dict[str, Any]] = []

    horizon_start = datetime(2026, 6, 21, 0, 0, tzinfo=UTC)
    horizon_end = datetime(2026, 6, 22, 0, 0, tzinfo=UTC)
    horizon_below = find_altitude_crossing(
        adapter, module, ASHBURN, horizon_start, horizon_end, target_altitude=-0.05
    )
    horizon_above = find_altitude_crossing(
        adapter, module, ASHBURN, horizon_start, horizon_end, target_altitude=0.05
    )
    # Keep the two samples ordered chronologically; either sunrise or sunset
    # may be the first crossing found on the selected date.
    horizon_samples = sorted(
        [(horizon_below, "horizon-below"), (horizon_above, "horizon-above")],
        key=lambda item: item[0],
    )
    for moment, observer_id in horizon_samples:
        observers.append(observer_record(observer_id, ASHBURN, moment))

    zenith_start = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    zenith_end = datetime(2026, 6, 21, 14, 0, tzinfo=UTC)
    zenith_time, zenith_altitude = find_maximum_altitude(
        adapter, module, TROPIC, zenith_start, zenith_end
    )
    if zenith_altitude < 89.0:
        raise RuntimeError(
            f"Zenith candidate was only {zenith_altitude:.6f}°; expected at least 89°."
        )
    observers.append(observer_record("zenith-nearby", TROPIC, zenith_time))

    wrap_start = datetime(2026, 6, 21, 0, 0, tzinfo=UTC)
    wrap_end = datetime(2026, 6, 22, 0, 0, tzinfo=UTC)
    wrap_time, wrap_azimuth, wrap_distance = find_nearest_azimuth(
        adapter, module, TROMSO, wrap_start, wrap_end
    )
    if wrap_distance > 2.0:
        raise RuntimeError(
            f"Could not find a useful azimuth-wrap candidate; closest was "
            f"{wrap_azimuth:.6f}° ({wrap_distance:.6f}° from north)."
        )
    observers.append(observer_record("azimuth-wrap-north", TROMSO, wrap_time))

    high_latitude_time = datetime(2026, 6, 21, 12, 0, tzinfo=UTC)
    observers.append(observer_record("high-latitude-tromso", TROMSO, high_latitude_time))
    observers.append(
        observer_record("high-latitude-longyearbyen", LONGYEARBYEN, high_latitude_time)
    )

    coverage_start, coverage_end = read_kernel_coverage(cache_dir)
    observers.append(observer_record("coverage-start-near", ASHBURN, coverage_start))
    observers.append(observer_record("coverage-end-near", ASHBURN, coverage_end))

    return {
        "schema_version": 1,
        "description": (
            "Boundary-condition cases discovered with the local Skyfield adapter. "
            "Each observer timestamp is crossed with all seven solar-system targets."
        ),
        "reference_tolerance_arcseconds": 180.0,
        "sidereal_time_tolerance_seconds": 10.0,
        "horizon_threshold_degrees": 0.0,
        "bodies": BODIES,
        "observers": observers,
        "discovery": {
            "method": (
                "Skyfield candidate search; JPL Horizons references must be prepared separately."
            ),
            "horizon_target_altitudes_degrees": [-0.05, 0.05],
            "zenith_candidate_altitude_degrees": zenith_altitude,
            "azimuth_wrap_candidate_degrees": wrap_azimuth,
            "azimuth_wrap_distance_from_north_degrees": wrap_distance,
            "kernel_coverage_start_sample_utc": coverage_start.isoformat(),
            "kernel_coverage_end_sample_utc": coverage_end.isoformat(),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Discover and write AstroOverlay solar-system boundary test cases."
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--evaluator", type=Path, default=EVALUATOR_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if args.output.exists() and not args.overwrite:
        parser.error(f"{args.output} already exists; pass --overwrite to replace it.")

    module = load_evaluator(args.evaluator)
    adapter = module.SkyfieldAdapter(args.cache_dir)
    payload = build_boundary_payload(adapter, module, args.cache_dir)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(args.output)

    print(f"Boundary cases written to: {args.output}")
    print(f"Observers: {len(payload['observers'])}")
    print(f"Total target cases: {len(payload['observers']) * len(payload['bodies'])}")
    print(f"Zenith candidate: {payload['discovery']['zenith_candidate_altitude_degrees']:.6f}°")
    print(
        "Azimuth-wrap candidate: "
        f"{payload['discovery']['azimuth_wrap_candidate_degrees']:.6f}° "
        f"({payload['discovery']['azimuth_wrap_distance_from_north_degrees']:.6f}° from north)"
    )
    print("No network requests were made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
