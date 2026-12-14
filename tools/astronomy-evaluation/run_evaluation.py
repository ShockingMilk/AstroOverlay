"""Compare astronomy libraries using shared fixed-star observing cases.

This is a development-only evaluation tool. It does not form part of the
AstroOverlay runtime package.

The independent reference:
- Interprets supplied fixed-star coordinates as J2000-equivalent coordinates.
- Applies IAU 1976 precession to the mean equator and equinox of date.
- Uses a conventional GMST approximation and spherical AltAz conversion.
- Disables atmospheric refraction.

It intentionally does not model stellar proper motion, nutation, aberration,
polar motion, or atmospheric refraction. The reference is a screening
calculation, not a precision astrometric standard.

Skyfield requires a local JPL planetary ephemeris file to calculate a
topocentric star position. The script never downloads this file implicitly.
Use --prepare-skyfield-data while online, then run the evaluation offline.

Performance methodology:
- Calculation timing is measured with tracemalloc disabled.
- Python allocation measurements run separately from timing.
- Memory figures report incremental traced peak allocation above the
  measurement baseline. They are not total process memory or RSS.
"""

from __future__ import annotations

import argparse
import gc
import importlib.metadata
import json
import math
import platform
import statistics
import sys
import time
import tracemalloc
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CASES = SCRIPT_DIR / "cases.json"
DEFAULT_CACHE_DIR = (
    Path.home() / ".cache" / "astrooverlay" / "astronomy-evaluation"
)
SKYFIELD_EPHEMERIS = "de440s.bsp"


@dataclass(frozen=True, slots=True)
class ObservationCase:
    case_id: str
    object_name: str
    right_ascension_degrees: float
    declination_degrees: float
    latitude_degrees: float
    longitude_degrees: float
    elevation_meters: float
    observed_at_utc: datetime


@dataclass(frozen=True, slots=True)
class HorizontalPosition:
    altitude_degrees: float
    azimuth_degrees: float


class AstronomyAdapter(Protocol):
    """Common interface implemented by each candidate engine."""

    name: str
    version: str

    def calculate(self, case: ObservationCase) -> HorizontalPosition:
        """Calculate geometric altitude and azimuth for a fixed star."""


class AdapterUnavailable(RuntimeError):
    """Raised when an adapter cannot be initialized."""


def load_cases(path: Path) -> tuple[list[ObservationCase], float]:
    """Load and validate the shared JSON evaluation cases."""
    payload = json.loads(path.read_text(encoding="utf-8"))

    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported evaluation case schema version.")

    cases: list[ObservationCase] = []

    for item in payload["cases"]:
        observed_at = datetime.fromisoformat(
            item["observed_at_utc"].replace("Z", "+00:00")
        )

        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            raise ValueError(
                f"Case {item['id']} has a timezone-naive timestamp."
            )

        observed_at = observed_at.astimezone(UTC)

        numeric_values = (
            item["right_ascension_degrees"],
            item["declination_degrees"],
            item["latitude_degrees"],
            item["longitude_degrees"],
            item["elevation_meters"],
        )

        if not all(math.isfinite(value) for value in numeric_values):
            raise ValueError(
                f"Case {item['id']} contains a non-finite value."
            )

        if not 0.0 <= item["right_ascension_degrees"] < 360.0:
            raise ValueError(
                f"Case {item['id']} has invalid right ascension."
            )

        if not -90.0 <= item["declination_degrees"] <= 90.0:
            raise ValueError(
                f"Case {item['id']} has invalid declination."
            )

        if not -90.0 <= item["latitude_degrees"] <= 90.0:
            raise ValueError(f"Case {item['id']} has invalid latitude.")

        if not -180.0 <= item["longitude_degrees"] <= 180.0:
            raise ValueError(f"Case {item['id']} has invalid longitude.")

        cases.append(
            ObservationCase(
                case_id=item["id"],
                object_name=item["object"],
                right_ascension_degrees=item["right_ascension_degrees"],
                declination_degrees=item["declination_degrees"],
                latitude_degrees=item["latitude_degrees"],
                longitude_degrees=item["longitude_degrees"],
                elevation_meters=item["elevation_meters"],
                observed_at_utc=observed_at,
            )
        )

    tolerance = float(payload["reference_tolerance_arcseconds"])

    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError(
            "Reference tolerance must be finite and positive."
        )

    if not cases:
        raise ValueError("At least one evaluation case is required.")

    return cases, tolerance


def julian_date(moment: datetime) -> float:
    """Convert an aware datetime to Julian Date."""
    moment = moment.astimezone(UTC)

    year = moment.year
    month = moment.month

    fractional_day = (
        moment.hour
        + moment.minute / 60.0
        + (moment.second + moment.microsecond / 1_000_000.0) / 3600.0
    ) / 24.0

    day = moment.day + fractional_day

    if month <= 2:
        year -= 1
        month += 12

    century = year // 100
    correction = 2 - century + century // 4

    return (
        math.floor(365.25 * (year + 4716))
        + math.floor(30.6001 * (month + 1))
        + day
        + correction
        - 1524.5
    )


def precess_j2000_to_mean_of_date(
    right_ascension_degrees: float,
    declination_degrees: float,
    moment: datetime,
) -> tuple[float, float]:
    """Precess J2000-equivalent coordinates to the mean equator/equinox.

    Uses the IAU 1976 precession model and the conventional zeta, z, and
    theta angles. UTC is used as an approximation for the time argument;
    this is sufficient for this screening reference.

    Returns:
        Tuple of (right ascension degrees, declination degrees).
    """
    jd = julian_date(moment)
    centuries = (jd - 2451545.0) / 36525.0

    arcseconds_to_radians = math.radians(1.0 / 3600.0)

    zeta = (
        2306.2181 * centuries
        + 0.30188 * centuries**2
        + 0.017998 * centuries**3
    ) * arcseconds_to_radians

    z = (
        2306.2181 * centuries
        + 1.09468 * centuries**2
        + 0.018203 * centuries**3
    ) * arcseconds_to_radians

    theta = (
        2004.3109 * centuries
        - 0.42665 * centuries**2
        - 0.041833 * centuries**3
    ) * arcseconds_to_radians

    alpha = math.radians(right_ascension_degrees)
    delta = math.radians(declination_degrees)

    alpha_plus_zeta = alpha + zeta

    a = math.cos(delta) * math.sin(alpha_plus_zeta)

    b = (
        math.cos(theta)
        * math.cos(delta)
        * math.cos(alpha_plus_zeta)
        - math.sin(theta) * math.sin(delta)
    )

    c = (
        math.sin(theta)
        * math.cos(delta)
        * math.cos(alpha_plus_zeta)
        + math.cos(theta) * math.sin(delta)
    )

    precessed_alpha = math.atan2(a, b) + z
    precessed_delta = math.asin(max(-1.0, min(1.0, c)))

    return (
        math.degrees(precessed_alpha) % 360.0,
        math.degrees(precessed_delta),
    )


def reference_altaz(case: ObservationCase) -> HorizontalPosition:
    """Calculate approximate geometric AltAz using precessed coordinates."""
    jd = julian_date(case.observed_at_utc)
    centuries = (jd - 2451545.0) / 36525.0

    right_ascension, declination = precess_j2000_to_mean_of_date(
        case.right_ascension_degrees,
        case.declination_degrees,
        case.observed_at_utc,
    )

    gmst_degrees = (
        280.46061837
        + 360.98564736629 * (jd - 2451545.0)
        + 0.000387933 * centuries**2
        - centuries**3 / 38710000.0
    ) % 360.0

    local_sidereal_degrees = (
        gmst_degrees + case.longitude_degrees
    ) % 360.0

    hour_angle = math.radians(
        (local_sidereal_degrees - right_ascension) % 360.0
    )
    declination_radians = math.radians(declination)
    latitude = math.radians(case.latitude_degrees)

    sin_altitude = (
        math.sin(declination_radians) * math.sin(latitude)
        + math.cos(declination_radians)
        * math.cos(latitude)
        * math.cos(hour_angle)
    )

    altitude = math.asin(
        max(-1.0, min(1.0, sin_altitude))
    )

    azimuth = math.atan2(
        -math.sin(hour_angle) * math.cos(declination_radians),
        math.sin(declination_radians) * math.cos(latitude)
        - math.cos(declination_radians)
        * math.sin(latitude)
        * math.cos(hour_angle),
    )

    return HorizontalPosition(
        altitude_degrees=math.degrees(altitude),
        azimuth_degrees=math.degrees(azimuth) % 360.0,
    )


def angular_separation_arcseconds(
    first: HorizontalPosition,
    second: HorizontalPosition,
) -> float:
    """Return stable angular separation between horizontal coordinates.

    The haversine form avoids the loss of precision that can occur when
    using acos for very small angular separations.
    """
    altitude_1 = math.radians(first.altitude_degrees)
    altitude_2 = math.radians(second.altitude_degrees)

    azimuth_difference = math.radians(
        (
            first.azimuth_degrees
            - second.azimuth_degrees
            + 180.0
        ) % 360.0 - 180.0
    )

    haversine = (
        math.sin((altitude_2 - altitude_1) / 2.0) ** 2
        + math.cos(altitude_1)
        * math.cos(altitude_2)
        * math.sin(azimuth_difference / 2.0) ** 2
    )

    haversine = max(0.0, min(1.0, haversine))
    separation = 2.0 * math.asin(math.sqrt(haversine))

    return math.degrees(separation) * 3600.0


class SkyfieldAdapter:
    """Skyfield adapter using a local JPL ephemeris and built-in time tables."""

    name = "Skyfield"

    def __init__(self, cache_dir: Path) -> None:
        try:
            from skyfield.api import Star, load_file, wgs84
            from skyfield.api import load as skyfield_load
        except ImportError as exc:
            raise AdapterUnavailable(
                "Skyfield is not installed."
            ) from exc

        ephemeris_path = cache_dir / SKYFIELD_EPHEMERIS

        if not ephemeris_path.is_file():
            raise AdapterUnavailable(
                f"Local Skyfield ephemeris not found: {ephemeris_path}. "
                "Run --prepare-skyfield-data while online."
            )

        try:
            self._star_type = Star
            self._wgs84 = wgs84
            self._ephemeris = load_file(str(ephemeris_path))
            self._timescale = skyfield_load.timescale(builtin=True)
            self._earth = self._ephemeris["earth"]
            self.version = importlib.metadata.version("skyfield")
        except Exception as exc:
            raise AdapterUnavailable(
                f"Could not initialize Skyfield: {exc}"
            ) from exc

    def calculate(self, case: ObservationCase) -> HorizontalPosition:
        star = self._star_type(
            ra_hours=case.right_ascension_degrees / 15.0,
            dec_degrees=case.declination_degrees,
        )

        observer = self._wgs84.latlon(
            latitude_degrees=case.latitude_degrees,
            longitude_degrees=case.longitude_degrees,
            elevation_m=case.elevation_meters,
        )

        moment = self._timescale.from_datetime(case.observed_at_utc)

        apparent = (
            (self._earth + observer)
            .at(moment)
            .observe(star)
            .apparent()
        )

        altitude, azimuth, _ = apparent.altaz(pressure_mbar=0.0)

        return HorizontalPosition(
            altitude_degrees=float(altitude.degrees),
            azimuth_degrees=float(azimuth.degrees) % 360.0,
        )


class AstropyAdapter:
    """Astropy adapter with automatic IERS network downloads disabled."""

    name = "Astropy"

    def __init__(self) -> None:
        try:
            import astropy.units as units
            from astropy.coordinates import AltAz, EarthLocation, SkyCoord
            from astropy.time import Time
            from astropy.utils import iers
        except ImportError as exc:
            raise AdapterUnavailable(
                "Astropy is not installed."
            ) from exc

        try:
            iers.conf.auto_download = False
            self._units = units
            self._altaz = AltAz
            self._earth_location = EarthLocation
            self._sky_coord = SkyCoord
            self._time = Time
            self.version = importlib.metadata.version("astropy")
        except Exception as exc:
            raise AdapterUnavailable(
                f"Could not initialize Astropy: {exc}"
            ) from exc

    def calculate(self, case: ObservationCase) -> HorizontalPosition:
        units = self._units

        location = self._earth_location.from_geodetic(
            lon=case.longitude_degrees * units.deg,
            lat=case.latitude_degrees * units.deg,
            height=case.elevation_meters * units.m,
        )

        moment = self._time(case.observed_at_utc, scale="utc")

        coordinate = self._sky_coord(
            ra=case.right_ascension_degrees * units.deg,
            dec=case.declination_degrees * units.deg,
            frame="icrs",
        )

        horizontal = coordinate.transform_to(
            self._altaz(
                obstime=moment,
                location=location,
                pressure=0.0 * units.hPa,
            )
        )

        return HorizontalPosition(
            altitude_degrees=float(horizontal.alt.degree),
            azimuth_degrees=float(horizontal.az.degree) % 360.0,
        )


class PyEphemAdapter:
    """PyEphem adapter using its built-in astronomical routines."""

    name = "PyEphem"

    def __init__(self) -> None:
        try:
            import ephem
        except ImportError as exc:
            raise AdapterUnavailable(
                "PyEphem is not installed."
            ) from exc

        self._ephem = ephem
        self.version = importlib.metadata.version("ephem")

    def calculate(self, case: ObservationCase) -> HorizontalPosition:
        ephem = self._ephem

        observer = ephem.Observer()
        observer.lat = ephem.degrees(
            math.radians(case.latitude_degrees)
        )
        observer.lon = ephem.degrees(
            math.radians(case.longitude_degrees)
        )
        observer.elevation = case.elevation_meters
        observer.pressure = 0.0
        observer.date = case.observed_at_utc.replace(tzinfo=None)

        star = ephem.FixedBody()
        star._ra = ephem.hours(
            math.radians(case.right_ascension_degrees)
        )
        star._dec = ephem.degrees(
            math.radians(case.declination_degrees)
        )
        star._epoch = ephem.J2000
        star.compute(observer)

        return HorizontalPosition(
            altitude_degrees=math.degrees(float(star.alt)),
            azimuth_degrees=math.degrees(float(star.az)) % 360.0,
        )


def percentile(values: list[float], fraction: float) -> float:
    """Return a simple nearest-rank percentile."""
    if not values:
        raise ValueError("Cannot calculate a percentile from no values.")

    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def benchmark(
    adapter: AstronomyAdapter,
    case: ObservationCase,
    iterations: int,
) -> dict[str, float | int]:
    """Measure calculation timing and traced allocation independently.

    The timing pass runs only when tracemalloc is disabled. The memory pass
    starts tracing after timing has finished, measures incremental peak
    traced allocation above its baseline, and then stops tracing.

    This measures Python-tracked allocations, not process RSS or native
    allocations that Python's tracemalloc cannot observe.
    """
    if iterations < 1:
        raise ValueError("Benchmark iterations must be at least one.")

    if tracemalloc.is_tracing():
        raise RuntimeError(
            "tracemalloc is already active. The timing pass requires it "
            "to be disabled so allocation tracing cannot distort results."
        )

    # Warm up imports, caches, and lazy initialization before measuring.
    for _ in range(5):
        adapter.calculate(case)

    # Pass 1: timing only. tracemalloc is not active.
    timings: list[float] = []

    for _ in range(iterations):
        started = time.perf_counter()
        adapter.calculate(case)
        timings.append(time.perf_counter() - started)

    # Pass 2: allocation measurement only.
    # Garbage collection before the baseline reduces unrelated retained
    # garbage from affecting the incremental peak measurement.
    gc.collect()

    tracemalloc.start()

    try:
        baseline_current, _ = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()

        for _ in range(iterations):
            adapter.calculate(case)

        current_bytes, peak_bytes = tracemalloc.get_traced_memory()

        incremental_peak_bytes = max(
            0,
            peak_bytes - baseline_current,
        )
        retained_delta_bytes = current_bytes - baseline_current

    finally:
        tracemalloc.stop()

    return {
        "iterations": iterations,
        "mean_microseconds": statistics.mean(timings) * 1_000_000.0,
        "median_microseconds": statistics.median(timings) * 1_000_000.0,
        "p95_microseconds": percentile(timings, 0.95) * 1_000_000.0,
        "peak_traced_bytes": incremental_peak_bytes,
        "retained_traced_bytes_delta": retained_delta_bytes,
        "allocation_iterations": iterations,
    }


def build_adapters(
    selected: list[str],
    cache_dir: Path,
) -> tuple[dict[str, AstronomyAdapter], dict[str, str]]:
    """Initialize requested adapters without making network requests."""
    constructors = {
        "skyfield": lambda: SkyfieldAdapter(cache_dir),
        "astropy": AstropyAdapter,
        "pyephem": PyEphemAdapter,
    }

    adapters: dict[str, AstronomyAdapter] = {}
    unavailable: dict[str, str] = {}

    for key in selected:
        try:
            adapters[key] = constructors[key]()
        except AdapterUnavailable as exc:
            unavailable[key] = str(exc)
        except Exception as exc:
            unavailable[key] = (
                f"Unexpected initialization error: {exc}"
            )

    return adapters, unavailable


def prepare_skyfield_data(cache_dir: Path) -> None:
    """Explicitly download the Skyfield ephemeris while online."""
    try:
        from skyfield.api import Loader
    except ImportError as exc:
        raise SystemExit(
            "Skyfield is not installed. "
            "Install requirements-evaluation.txt first."
        ) from exc

    cache_dir.mkdir(parents=True, exist_ok=True)
    loader = Loader(str(cache_dir), verbose=True)
    loader(SKYFIELD_EPHEMERIS)

    print(
        "Skyfield ephemeris is ready: "
        f"{cache_dir / SKYFIELD_EPHEMERIS}"
    )


def build_report(
    cases: list[ObservationCase],
    tolerance: float,
    adapters: dict[str, AstronomyAdapter],
    unavailable: dict[str, str],
    iterations: int,
) -> dict[str, object]:
    """Run accuracy, engine-agreement, and performance comparisons."""
    report: dict[str, object] = {
        "evaluation": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "reference_tolerance_arcseconds": tolerance,
            "reference_method": (
                "IAU 1976 J2000-to-date precession, GMST approximation, "
                "and spherical AltAz conversion"
            ),
            "reference_coordinate_assumption": (
                "J2000-equivalent fixed-star coordinates"
            ),
            "reference_limitations": [
                "stellar proper motion not modeled",
                "nutation not modeled",
                "aberration not modeled",
                "polar motion not modeled",
                "UTC used as an approximation for UT1 and TT",
                "atmospheric refraction disabled",
            ],
            "refraction": "disabled",
            "network_access_requested_by_harness": False,
            "iterations_per_case": iterations,
            "performance_measurement": {
                "timing": (
                    "perf_counter; tracemalloc disabled; "
                    "five warm-up calculations per case"
                ),
                "allocation": (
                    "separate tracemalloc pass; incremental peak above "
                    "traced baseline; same iteration count as timing"
                ),
                "memory_scope": (
                    "Python-traced allocations only; excludes process RSS "
                    "and native allocations not tracked by tracemalloc"
                ),
            },
        },
        "engines": {},
        "unavailable_engines": unavailable,
        "cases": [],
    }

    engine_summary: dict[str, dict[str, object]] = {}

    case_results: list[dict[str, object]] = []

    for adapter in adapters.values():
        engine_summary[adapter.name] = {
            "version": adapter.version,
            "passed_reference": True,
            "maximum_reference_error_arcseconds": 0.0,
            # None means no pairwise comparison was possible.
            "maximum_engine_agreement_arcseconds": None,
            "mean_calculation_microseconds": 0.0,
            "p95_calculation_microseconds": 0.0,
            "maximum_peak_traced_bytes": 0,
            "maximum_retained_traced_bytes_delta": 0,
        }

    for case in cases:
        reference = reference_altaz(case)

        case_result: dict[str, object] = {
            "id": case.case_id,
            "object": case.object_name,
            "observed_at_utc": case.observed_at_utc.isoformat(),
            "reference": {
                "altitude_degrees": reference.altitude_degrees,
                "azimuth_degrees": reference.azimuth_degrees,
            },
            "engines": {},
            "engine_agreement": {},
        }

        engine_results: dict[str, object] = case_result["engines"]
        positions: dict[str, HorizontalPosition] = {}

        for adapter in adapters.values():
            summary = engine_summary[adapter.name]

            try:
                position = adapter.calculate(case)
                error = angular_separation_arcseconds(
                    position,
                    reference,
                )

                performance = benchmark(
                    adapter,
                    case,
                    iterations,
                )

                passed = error <= tolerance

                positions[adapter.name] = position

                engine_results[adapter.name] = {
                    "altitude_degrees": position.altitude_degrees,
                    "azimuth_degrees": position.azimuth_degrees,
                    "reference_error_arcseconds": error,
                    "passed_reference": passed,
                    "performance": performance,
                }

                summary["passed_reference"] = (
                    summary["passed_reference"] and passed
                )

                summary["maximum_reference_error_arcseconds"] = max(
                    summary["maximum_reference_error_arcseconds"],
                    error,
                )

                summary["mean_calculation_microseconds"] += (
                    performance["mean_microseconds"] / len(cases)
                )

                summary["p95_calculation_microseconds"] = max(
                    summary["p95_calculation_microseconds"],
                    performance["p95_microseconds"],
                )

                summary["maximum_peak_traced_bytes"] = max(
                    summary["maximum_peak_traced_bytes"],
                    performance["peak_traced_bytes"],
                )

                summary["maximum_retained_traced_bytes_delta"] = max(
                    summary["maximum_retained_traced_bytes_delta"],
                    performance["retained_traced_bytes_delta"],
                )

            except Exception as exc:
                engine_results[adapter.name] = {
                    "error": f"{type(exc).__name__}: {exc}",
                    "passed_reference": False,
                }

                summary["passed_reference"] = False

        # Calculate pairwise engine agreement for this case. Each pair's
        # separation contributes to the maximum for both engines involved.
        maximum_pairwise_separation = 0.0
        engine_names = list(positions)

        for first_index, first_name in enumerate(engine_names):
            for second_name in engine_names[first_index + 1:]:
                separation = angular_separation_arcseconds(
                    positions[first_name],
                    positions[second_name],
                )

                maximum_pairwise_separation = max(
                    maximum_pairwise_separation,
                    separation,
                )

                for engine_name in (first_name, second_name):
                    summary = engine_summary[engine_name]
                    current_maximum = summary[
                        "maximum_engine_agreement_arcseconds"
                    ]

                    if (
                        current_maximum is None
                        or separation > current_maximum
                    ):
                        summary[
                            "maximum_engine_agreement_arcseconds"
                        ] = separation

        case_result["engine_agreement"] = {
            "engines_compared": engine_names,
            "maximum_pairwise_separation_arcseconds": (
                maximum_pairwise_separation
                if len(engine_names) >= 2
                else None
            ),
        }

        case_results.append(case_result)

    report["engines"] = engine_summary
    report["cases"] = case_results

    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate astronomy libraries using common observing cases."
        )
    )

    parser.add_argument(
        "--cases",
        type=Path,
        default=DEFAULT_CASES,
        help="Path to the shared JSON test cases.",
    )

    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=DEFAULT_CACHE_DIR,
        help="Local directory for Skyfield ephemeris data.",
    )

    parser.add_argument(
        "--engine",
        choices=("all", "skyfield", "astropy", "pyephem"),
        default="all",
        help="Run one engine or all available engines.",
    )

    parser.add_argument(
        "--iterations",
        type=int,
        default=200,
        help="Number of timed and allocation calculations per case.",
    )

    parser.add_argument(
        "--output",
        type=Path,
        help="Optional path to write the JSON report.",
    )

    parser.add_argument(
        "--prepare-skyfield-data",
        action="store_true",
        help=(
            "Explicitly download the Skyfield ephemeris. "
            "Requires internet."
        ),
    )

    args = parser.parse_args()

    if args.prepare_skyfield_data:
        prepare_skyfield_data(args.cache_dir)
        return 0

    if args.iterations < 1:
        parser.error("--iterations must be at least 1.")

    cases, tolerance = load_cases(args.cases)

    selected = (
        ["skyfield", "astropy", "pyephem"]
        if args.engine == "all"
        else [args.engine]
    )

    adapters, unavailable = build_adapters(
        selected,
        args.cache_dir,
    )

    if not adapters:
        print("No requested astronomy engine could be initialized.")

        for name, reason in unavailable.items():
            print(f"- {name}: {reason}")

        return 2

    report = build_report(
        cases=cases,
        tolerance=tolerance,
        adapters=adapters,
        unavailable=unavailable,
        iterations=args.iterations,
    )

    rendered = json.dumps(
        report,
        indent=2,
        sort_keys=True,
    )

    if args.output:
        args.output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        args.output.write_text(
            rendered + "\n",
            encoding="utf-8",
        )

        print(f"Report written to: {args.output}")

    print(rendered)

    engines = report["engines"]

    failures = [
        name
        for name, result in engines.items()
        if not result["passed_reference"]
    ]

    if failures:
        print(
            "\nReference failures: "
            + ", ".join(failures)
        )
        return 1

    print(
        "\nAll initialized engines passed the reference tolerance."
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
