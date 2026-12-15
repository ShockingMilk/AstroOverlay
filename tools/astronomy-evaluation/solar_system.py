"""Development-only solar-system astronomy engine evaluation.

Reference preparation is an explicit online operation. Evaluation reads
only a previously prepared local reference file and never accesses a network.

Coordinates:
- Topocentric apparent azimuth and elevation.
- Azimuth clockwise from geographic north.
- Elevation above/below the local geometric horizon.
- Atmospheric refraction disabled.
- Local apparent sidereal time, reported in decimal hours.

The JPL Horizons observer table is the independent reference.
"""

from __future__ import annotations

import argparse
import csv
import gc
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CASES = SCRIPT_DIR / "solar-system-cases.json"
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "astrooverlay" / "astronomy-evaluation"
DEFAULT_REFERENCE_FILE = DEFAULT_CACHE_DIR / "solar-system-references.json"
HORIZONS_API = "https://ssd.jpl.nasa.gov/api/horizons.api"
SKYFIELD_EPHEMERIS = "de440s.bsp"
SKYFIELD_MANIFEST = "skyfield-kernels.json"
SKYFIELD_BASE_URL = "https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de440s.bsp"
SKYFIELD_KERNEL_SPECS = (
    {
        "filename": "mars-2026.bsp",
        "source_filename": "mar099.bsp",
        "source_url": "https://ssd.jpl.nasa.gov/ftp/eph/satellites/bsp/mar099.bsp",
        "target_id": "499",
    },
    {
        "filename": "jupiter-2026.bsp",
        "source_filename": "jup365.bsp",
        "source_url": "https://ssd.jpl.nasa.gov/ftp/eph/satellites/bsp/jup365.bsp",
        "target_id": "599",
    },
    {
        "filename": "saturn-2026.bsp",
        "source_filename": "sat441l.bsp",
        "source_url": "https://ssd.jpl.nasa.gov/ftp/eph/satellites/bsp/sat441l.bsp",
        "target_id": "699",
    },
)
BODY_IDS = {
    "sun": "10",
    "moon": "301",
    "mercury": "199",
    "venus": "299",
    "mars": "499",
    "jupiter": "599",
    "saturn": "699",
}
SKYFIELD_REQUIRED_TARGET_IDS = tuple(int(value) for value in BODY_IDS.values())

ASTROPY_EARTH_KERNEL_CHAIN = (
    (SKYFIELD_EPHEMERIS, ((0, 3), (3, 399))),
)

# Each chain is a sequence of (kernel filename, SPK segment pairs).  Keeping
# the planet-center segments separate avoids substituting system barycenters.
ASTROPY_BODY_KERNEL_CHAINS = {
    "sun": ((SKYFIELD_EPHEMERIS, ((0, 10),)),),
    "moon": ((SKYFIELD_EPHEMERIS, ((0, 3), (3, 301))),),
    "mercury": ((SKYFIELD_EPHEMERIS, ((0, 1), (1, 199))),),
    "venus": ((SKYFIELD_EPHEMERIS, ((0, 2), (2, 299))),),
    "mars": (
        (SKYFIELD_EPHEMERIS, ((0, 4),)),
        ("mars-2026.bsp", ((4, 499),)),
    ),
    "jupiter": (
        (SKYFIELD_EPHEMERIS, ((0, 5),)),
        ("jupiter-2026.bsp", ((5, 599),)),
    ),
    "saturn": (
        (SKYFIELD_EPHEMERIS, ((0, 6),)),
        ("saturn-2026.bsp", ((6, 699),)),
    ),
}

ASTROPY_REQUIRED_KERNEL_SEGMENTS = {
    SKYFIELD_EPHEMERIS: (
        (0, 10),
        (0, 3),
        (3, 399),
        (3, 301),
        (0, 1),
        (1, 199),
        (0, 2),
        (2, 299),
        (0, 4),
        (0, 5),
        (0, 6),
    ),
    "mars-2026.bsp": ((4, 499),),
    "jupiter-2026.bsp": ((5, 599),),
    "saturn-2026.bsp": ((6, 699),),
}


class EvaluationError(RuntimeError):
    """Raised when evaluation inputs or reference data are invalid."""


class AdapterUnavailable(RuntimeError):
    """Raised when an astronomy adapter cannot be initialized."""


@dataclass(frozen=True, slots=True)
class SolarCase:
    case_id: str
    body: str
    horizons_id: str
    observer_id: str
    latitude_degrees: float
    longitude_degrees: float
    elevation_meters: float
    observed_at_utc: datetime


@dataclass(frozen=True, slots=True)
class SolarPosition:
    altitude_degrees: float
    azimuth_degrees: float
    local_apparent_sidereal_hours: float


@dataclass(frozen=True, slots=True)
class HorizonsReference:
    altitude_degrees: float
    azimuth_degrees: float
    local_apparent_sidereal_hours: float
    source: str
    raw_result: str


def normalize_hours(value: float) -> float:
    """Normalize decimal hours to [0, 24)."""
    return value % 24.0


def sidereal_difference_seconds(first: float, second: float) -> float:
    """Return the shortest sidereal-time difference in seconds."""
    difference = (first - second + 12.0) % 24.0 - 12.0
    return abs(difference) * 3600.0


def classify_horizon(
    altitude_degrees: float,
    threshold_degrees: float = 0.0,
) -> str:
    """Classify geometric altitude relative to an explicit threshold."""
    if not math.isfinite(altitude_degrees):
        raise ValueError("Altitude must be finite.")

    if not math.isfinite(threshold_degrees):
        raise ValueError("Horizon threshold must be finite.")

    difference = altitude_degrees - threshold_degrees

    if math.isclose(difference, 0.0, abs_tol=1e-9):
        return "at_threshold"

    return "above" if difference > 0.0 else "below"


def angular_separation_arcseconds(
    first: SolarPosition,
    second: SolarPosition,
) -> float:
    """Calculate spherical separation between two horizontal positions."""
    alt1 = math.radians(first.altitude_degrees)
    alt2 = math.radians(second.altitude_degrees)

    az_difference = math.radians(
        (first.azimuth_degrees - second.azimuth_degrees + 180.0) % 360.0 - 180.0
    )

    haversine = (
        math.sin((alt2 - alt1) / 2.0) ** 2
        + math.cos(alt1) * math.cos(alt2) * math.sin(az_difference / 2.0) ** 2
    )

    haversine = min(1.0, max(0.0, haversine))
    angle = 2.0 * math.asin(math.sqrt(haversine))

    return math.degrees(angle) * 3600.0


def _finite_number(value: Any, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise EvaluationError(f"{field} must be numeric.") from exc

    if not math.isfinite(number):
        raise EvaluationError(f"{field} must be finite.")

    return number


def load_cases(path: Path = DEFAULT_CASES) -> tuple[list[SolarCase], float, float, float]:
    """Load and validate solar-system cases."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvaluationError(f"Could not read cases: {exc}") from exc

    if payload.get("schema_version") != 1:
        raise EvaluationError("Unsupported solar-case schema version.")

    tolerance = _finite_number(
        payload.get("reference_tolerance_arcseconds"),
        "reference_tolerance_arcseconds",
    )
    sidereal_tolerance = _finite_number(
        payload.get("sidereal_time_tolerance_seconds"),
        "sidereal_time_tolerance_seconds",
    )
    horizon_threshold = _finite_number(
        payload.get("horizon_threshold_degrees"),
        "horizon_threshold_degrees",
    )

    if tolerance <= 0 or sidereal_tolerance <= 0:
        raise EvaluationError("Comparison tolerances must be positive.")

    bodies = payload.get("bodies")
    observers = payload.get("observers")

    if not isinstance(bodies, list) or not bodies:
        raise EvaluationError("At least one body is required.")

    if not isinstance(observers, list) or not observers:
        raise EvaluationError("At least one observer is required.")

    normalized_bodies: dict[str, str] = {}

    for item in bodies:
        name = str(item.get("name", "")).lower()
        horizons_id = str(item.get("horizons_id", ""))

        if name not in BODY_IDS:
            raise EvaluationError(f"Unsupported body: {name}")

        if horizons_id != BODY_IDS[name]:
            raise EvaluationError(f"Unexpected Horizons ID for {name}: {horizons_id}")

        if name in normalized_bodies:
            raise EvaluationError(f"Duplicate body: {name}")

        normalized_bodies[name] = horizons_id

    cases: list[SolarCase] = []
    seen_ids: set[str] = set()

    for observer in observers:
        observer_id = str(observer.get("id", "")).strip()

        if not observer_id:
            raise EvaluationError("Observer ID cannot be empty.")

        latitude = _finite_number(
            observer.get("latitude_degrees"),
            "latitude_degrees",
        )
        longitude = _finite_number(
            observer.get("longitude_degrees"),
            "longitude_degrees",
        )
        elevation = _finite_number(
            observer.get("elevation_meters"),
            "elevation_meters",
        )

        if not -90.0 <= latitude <= 90.0:
            raise EvaluationError("Observer latitude is out of range.")

        if not -180.0 <= longitude <= 180.0:
            raise EvaluationError("Observer longitude is out of range.")

        try:
            moment = datetime.fromisoformat(str(observer["observed_at_utc"]).replace("Z", "+00:00"))
        except (KeyError, ValueError) as exc:
            raise EvaluationError(f"Invalid timestamp for observer {observer_id}.") from exc

        if moment.tzinfo is None or moment.utcoffset() is None:
            raise EvaluationError(f"Observer {observer_id} has a naive timestamp.")

        moment = moment.astimezone(UTC)

        for body, horizons_id in normalized_bodies.items():
            case_id = f"{body}-{observer_id}"

            if case_id in seen_ids:
                raise EvaluationError(f"Duplicate case ID: {case_id}")

            seen_ids.add(case_id)

            cases.append(
                SolarCase(
                    case_id=case_id,
                    body=body,
                    horizons_id=horizons_id,
                    observer_id=observer_id,
                    latitude_degrees=latitude,
                    longitude_degrees=longitude,
                    elevation_meters=elevation,
                    observed_at_utc=moment,
                )
            )

    return cases, tolerance, sidereal_tolerance, horizon_threshold


def _horizons_time(moment: datetime) -> str:
    """Format an aware UTC datetime for a Horizons calendar TLIST."""
    moment = moment.astimezone(UTC)
    return moment.strftime("%Y-%b-%d %H:%M:%S.%f")[:-3]


def build_horizons_parameters(case: SolarCase) -> dict[str, str]:
    """Build explicit JPL Horizons observer-table parameters."""
    return {
        "format": "json",
        "COMMAND": f"'{case.horizons_id}'",
        "OBJ_DATA": "NO",
        "MAKE_EPHEM": "YES",
        "EPHEM_TYPE": "OBSERVER",
        "CENTER": "coord",
        "COORD_TYPE": "GEODETIC",
        "SITE_COORD": (f"{case.longitude_degrees},{case.latitude_degrees},{case.elevation_meters}"),
        "TLIST_TYPE": "CAL",
        "TLIST": f"'{_horizons_time(case.observed_at_utc)}'",
        "TIME_TYPE": "UT",
        "TIME_DIGITS": "FRACSEC",
        "QUANTITIES": "'4,7'",
        "ANG_FORMAT": "DEG",
        "APPARENT": "AIRLESS",
        "CSV_FORMAT": "YES",
        "CAL_FORMAT": "CAL",
        "REF_SYSTEM": "ICRF",
        "ELEV_CUT": "-90",
        "AIRMASS": "38.0",
    }


def _parse_sidereal_hours(value: str) -> float:
    """Parse Horizons decimal or sexagesimal sidereal time."""
    value = value.strip()

    if not value:
        raise EvaluationError("Horizons returned empty sidereal time.")

    if ":" in value:
        parts = value.split(":")
    else:
        parts = value.split()

    if len(parts) == 1:
        return normalize_hours(float(parts[0]))

    if len(parts) != 3:
        raise EvaluationError(f"Unrecognized sidereal-time value: {value!r}")

    hours, minutes, seconds = (float(part) for part in parts)

    sign = -1.0 if hours < 0 else 1.0
    result = abs(hours) + minutes / 60.0 + seconds / 3600.0

    return normalize_hours(sign * result)


def parse_horizons_result(
    result_text: str,
    case: SolarCase,
) -> HorizonsReference:
    """Parse a Horizons CSV observer-table result.

    Supports both compact rows and rows containing optional blank fields.
    The final three nonblank fields are azimuth, elevation, and local
    apparent sidereal time for the requested quantities 4 and 7.
    """
    start = result_text.find("$$SOE")
    end = result_text.find("$$EOE")

    if start < 0 or end < 0 or end <= start:
        raise EvaluationError(f"Horizons returned no data block for {case.case_id}.")

    data_block = result_text[start + len("$$SOE") : end].strip()
    rows = [
        row
        for row in csv.reader(data_block.splitlines())
        if row and any(field.strip() for field in row)
    ]

    if len(rows) != 1:
        raise EvaluationError(
            f"Expected one Horizons row for {case.case_id}; received {len(rows)}."
        )

    row = [field.strip() for field in rows[0]]

    # Remove trailing empty CSV fields without disturbing optional
    # empty fields between the timestamp and requested quantities.
    while row and not row[-1]:
        row.pop()

    if len(row) < 4:
        raise EvaluationError(f"Unexpected Horizons CSV row for {case.case_id}: {row!r}")

    azimuth_text, altitude_text, sidereal_text = row[-3:]

    try:
        azimuth = float(azimuth_text)
        altitude = float(altitude_text)

        if ":" in sidereal_text or " " in sidereal_text:
            sidereal = _parse_sidereal_hours(sidereal_text)
        else:
            sidereal = float(sidereal_text)

    except ValueError as exc:
        raise EvaluationError(
            f"Could not parse Horizons values for {case.case_id}: {row!r}"
        ) from exc

    if not all(math.isfinite(value) for value in (azimuth, altitude, sidereal)):
        raise EvaluationError(f"Horizons returned non-finite values for {case.case_id}: {row!r}")

    if not -90.0 <= altitude <= 90.0:
        raise EvaluationError("Horizons elevation is out of range.")

    if not 0.0 <= sidereal < 24.0:
        raise EvaluationError("Horizons sidereal time is out of range.")

    return HorizonsReference(
        altitude_degrees=altitude,
        azimuth_degrees=azimuth % 360.0,
        local_apparent_sidereal_hours=sidereal,
        source="JPL Horizons observer table",
        raw_result=result_text,
    )


class HorizonsClient:
    """Small explicit network client used only during reference preparation."""

    def __init__(self, timeout_seconds: float = 45.0) -> None:
        self.timeout_seconds = timeout_seconds

    def query(self, case: SolarCase) -> HorizonsReference:
        parameters = build_horizons_parameters(case)
        query = urllib.parse.urlencode(parameters)
        url = f"{HORIZONS_API}?{query}"

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "AstroOverlay-Evaluation/1.0"},
        )

        try:
            with urllib.request.urlopen(
                request,
                timeout=self.timeout_seconds,
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise EvaluationError(f"Horizons request failed for {case.case_id}: {exc}") from exc

        result_text = payload.get("result")

        if not isinstance(result_text, str):
            raise EvaluationError(
                f"Horizons response has no result for {case.case_id}: {payload!r}"
            )

        if "No ephemeris for target" in result_text:
            raise EvaluationError(result_text)

        try:
            return parse_horizons_result(result_text, case)
        except EvaluationError as exc:
            start = result_text.find("$$SOE")
            end = result_text.find("$$EOE")

            table = (
                result_text[start : end + len("$$EOE")] if start >= 0 and end >= 0 else result_text
            )

            raise EvaluationError(f"{exc}\nHorizons table for {case.case_id}:\n{table}") from exc


def prepare_references(
    cases: list[SolarCase],
    output_path: Path,
    *,
    overwrite: bool = False,
    request_interval_seconds: float = 1.0,
) -> None:
    """Prepare and save independent reference data.

    This function intentionally performs network requests. It must never
    be called by the offline evaluation command.
    """
    if output_path.exists() and not overwrite:
        raise EvaluationError(
            f"Reference file already exists: {output_path}. "
            "Use --overwrite only if replacing it is intentional."
        )

    client = HorizonsClient()
    references: dict[str, dict[str, Any]] = {}
    provenance: list[dict[str, Any]] = []

    for index, case in enumerate(cases):
        if index:
            time.sleep(request_interval_seconds)

        reference = client.query(case)

        references[case.case_id] = {
            "altitude_degrees": reference.altitude_degrees,
            "azimuth_degrees": reference.azimuth_degrees,
            "local_apparent_sidereal_hours": (reference.local_apparent_sidereal_hours),
            "raw_result": reference.raw_result,
        }

        case_data = asdict(case)
        case_data["observed_at_utc"] = case.observed_at_utc.isoformat()

        provenance.append(
            {
                "case": case_data,
                "query_parameters": build_horizons_parameters(case),
            }
        )

        print(f"Prepared reference: {case.case_id}")

    payload = {
        "schema_version": 1,
        "source": "NASA/JPL Horizons",
        "source_api": HORIZONS_API,
        "prepared_at_utc": datetime.now(UTC).isoformat(),
        "coordinate_convention": {
            "position": "topocentric apparent AZ/EL",
            "refraction": "airless; disabled",
            "azimuth": "clockwise from geographic north",
            "altitude": "degrees relative to local geometric horizon",
            "sidereal_time": "local apparent sidereal time",
            "input_time": "UTC",
            "observer_coordinates": "geodetic longitude, latitude, elevation",
        },
        "case_count": len(cases),
        "provenance": provenance,
        "references": references,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")

    temporary_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(output_path)

    print(f"Reference dataset written to: {output_path}")


def load_references(
    path: Path,
    cases: list[SolarCase],
) -> dict[str, HorizonsReference]:
    """Load frozen references without network access."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvaluationError(f"Could not read reference dataset: {exc}") from exc

    if payload.get("schema_version") != 1:
        raise EvaluationError("Unsupported reference dataset schema.")

    if payload.get("source") != "NASA/JPL Horizons":
        raise EvaluationError("Unexpected reference source.")

    raw_references = payload.get("references", {})
    expected_ids = {case.case_id for case in cases}

    if set(raw_references) != expected_ids:
        missing = sorted(expected_ids - set(raw_references))
        extra = sorted(set(raw_references) - expected_ids)
        raise EvaluationError(f"Reference cases do not match. Missing={missing}; extra={extra}")

    references: dict[str, HorizonsReference] = {}

    for case_id, item in raw_references.items():
        references[case_id] = HorizonsReference(
            altitude_degrees=float(item["altitude_degrees"]),
            azimuth_degrees=float(item["azimuth_degrees"]) % 360.0,
            local_apparent_sidereal_hours=normalize_hours(
                float(item["local_apparent_sidereal_hours"])
            ),
            source="JPL Horizons observer table",
            raw_result=str(item["raw_result"]),
        )

    return references


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest of a file without loading it all into memory."""
    digest = hashlib.sha256()

    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def _skyfield_kernel_paths(cache_dir: Path) -> list[Path]:
    return [
        cache_dir / SKYFIELD_EPHEMERIS,
        *(cache_dir / spec["filename"] for spec in SKYFIELD_KERNEL_SPECS),
    ]


def load_skyfield_ephemeris(cache_dir: Path, load_file: Any) -> tuple[Any, list[Any]]:
    """Load and combine verified local kernels, then validate Horizons targets."""
    manifest_path = cache_dir / SKYFIELD_MANIFEST

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AdapterUnavailable(
            f"Missing or unreadable Skyfield kernel manifest: {manifest_path}. "
            "Run `solar_system.py prepare-skyfield-data` first."
        ) from exc

    if manifest.get("schema_version") != 1:
        raise AdapterUnavailable("Unsupported Skyfield kernel manifest schema.")

    expected_paths = _skyfield_kernel_paths(cache_dir)
    manifest_files = manifest.get("files", {})

    for path in expected_paths:
        record = manifest_files.get(path.name)

        if not isinstance(record, dict):
            raise AdapterUnavailable(f"Kernel manifest has no entry for {path.name}.")

        if not path.is_file():
            raise AdapterUnavailable(f"Missing local Skyfield kernel: {path}.")

        expected_digest = record.get("sha256")
        actual_digest = sha256_file(path)

        if not isinstance(expected_digest, str) or actual_digest != expected_digest:
            raise AdapterUnavailable(
                f"SHA-256 mismatch for {path.name}; run `solar_system.py "
                "prepare-skyfield-data --overwrite` to refresh the kernel set."
            )

    kernels = [load_file(str(path)) for path in expected_paths]
    ephemeris = kernels[0]

    for supplemental in kernels[1:]:
        ephemeris.segments.extend(supplemental.segments)

    missing_targets: list[int] = []

    for target_id in SKYFIELD_REQUIRED_TARGET_IDS:
        try:
            ephemeris[target_id]
        except KeyError:
            missing_targets.append(target_id)

    if missing_targets:
        missing = ", ".join(str(value) for value in missing_targets)
        raise AdapterUnavailable(
            "Combined Skyfield kernels do not contain required Horizons target "
            f"IDs: {missing}. The planetary-center kernels may be incomplete."
        )

    return ephemeris, kernels


def _download_kernel(url: str, destination: Path) -> None:
    """Download one official JPL kernel to a temporary destination."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "AstroOverlay-Evaluation/1.0"},
    )

    try:
        with urllib.request.urlopen(request, timeout=120.0) as response:
            with destination.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise EvaluationError(f"Could not download JPL kernel {url}: {exc}") from exc

    if not destination.is_file() or destination.stat().st_size == 0:
        raise EvaluationError(f"JPL kernel download was empty: {url}")


def _excerpt_planetary_center_kernel(
    spec: dict[str, str],
    start_date: str,
    end_date: str,
    destination: Path,
) -> None:
    """Use jplephem's excerpt command to retain one planet center and date span."""
    command = [
        sys.executable,
        "-m",
        "jplephem",
        "excerpt",
        "--targets",
        spec["target_id"],
        start_date,
        end_date,
        spec["source_url"],
        str(destination),
    ]

    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        details = getattr(exc, "stderr", None) or str(exc)
        raise EvaluationError(
            f"Could not prepare {spec['filename']} with jplephem: {details}"
        ) from exc

    if not destination.is_file() or destination.stat().st_size == 0:
        raise EvaluationError(f"jplephem did not create {destination}.")


def prepare_skyfield_data(
    cases: list[SolarCase],
    cache_dir: Path,
    *,
    overwrite: bool = False,
) -> Path:
    """Prepare local JPL kernels and a checksum manifest for offline evaluation.

    Existing kernel files are adopted when present and validated. Missing files
    are downloaded/extracted. ``overwrite`` explicitly refreshes the full set.
    """
    try:
        from skyfield.api import load_file
    except ImportError as exc:
        raise EvaluationError("Skyfield is required to validate prepared kernels.") from exc

    try:
        import jplephem  # noqa: F401
    except ImportError as exc:
        raise EvaluationError("jplephem is required to excerpt planetary-center kernels.") from exc

    if not cases:
        raise EvaluationError("At least one solar-system case is required for kernel preparation.")

    cache_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = cache_dir / SKYFIELD_MANIFEST
    required_paths = _skyfield_kernel_paths(cache_dir)
    start = min(case.observed_at_utc for case in cases).date() - timedelta(days=1)
    end = max(case.observed_at_utc for case in cases).date() + timedelta(days=1)
    start_date = start.strftime("%Y/%m/%d")
    end_date = end.strftime("%Y/%m/%d")

    if not overwrite and manifest_path.is_file() and not all(
        path.is_file() for path in required_paths
    ):
        raise EvaluationError(
            "The prepared Skyfield kernel set is incomplete. "
            "Use --overwrite to rebuild the complete, verified set."
        )

    if not overwrite and all(path.is_file() for path in required_paths):
        if manifest_path.is_file():
            load_skyfield_ephemeris(cache_dir, load_file)
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
            coverage = existing.get("date_coverage", {})
            covered_start = coverage.get("start")
            covered_end = coverage.get("end")

            if not isinstance(covered_start, str) or not isinstance(covered_end, str):
                raise EvaluationError(
                    "Existing Skyfield manifest has no valid date coverage. "
                    "Use --overwrite to rebuild the kernel set."
                )

            if covered_start <= start.isoformat() and covered_end >= end.isoformat():
                print(f"Skyfield kernel set already prepared: {cache_dir}")
                return manifest_path

            raise EvaluationError(
                "Existing planetary-center kernels do not cover the requested cases "
                f"({start.isoformat()} through {end.isoformat()}). "
                "Use --overwrite to refresh the kernel set."
            )

    import tempfile

    with tempfile.TemporaryDirectory(
        prefix="astrooverlay-kernels-", dir=cache_dir
    ) as temporary:
        staging = Path(temporary)
        staged_files: list[tuple[Path, Path]] = []

        for path in required_paths:
            if path.is_file() and not overwrite:
                continue

            staged_path = staging / path.name

            if path.name == SKYFIELD_EPHEMERIS:
                _download_kernel(SKYFIELD_BASE_URL, staged_path)
            else:
                spec = next(item for item in SKYFIELD_KERNEL_SPECS if item["filename"] == path.name)
                _excerpt_planetary_center_kernel(
                    spec,
                    start_date,
                    end_date,
                    staged_path,
                )

            staged_files.append((staged_path, path))

        # Do not replace any existing cache files until every download and
        # excerpt has completed successfully.
        for staged_path, final_path in staged_files:
            os.replace(staged_path, final_path)
            print(f"Prepared kernel: {final_path.name}")

    files: dict[str, dict[str, str]] = {
        SKYFIELD_EPHEMERIS: {
            "source_url": SKYFIELD_BASE_URL,
            "sha256": sha256_file(cache_dir / SKYFIELD_EPHEMERIS),
            "role": "planetary ephemeris; Sun, Moon, Mercury, Venus, and planet-system barycenters",
        }
    }

    for spec in SKYFIELD_KERNEL_SPECS:
        files[spec["filename"]] = {
            "source_url": spec["source_url"],
            "source_filename": spec["source_filename"],
            "target_id": spec["target_id"],
            "sha256": sha256_file(cache_dir / spec["filename"]),
            "role": "planet-center excerpt",
        }

    manifest = {
        "schema_version": 1,
        "prepared_at_utc": datetime.now(UTC).isoformat(),
        "date_coverage": {"start": start.isoformat(), "end": end.isoformat()},
        "required_horizons_target_ids": list(SKYFIELD_REQUIRED_TARGET_IDS),
        "files": files,
        "integrity_note": (
            "SHA-256 records detect local file changes; they are not digital signatures."
        ),
    }

    temporary_manifest = manifest_path.with_suffix(".json.tmp")
    temporary_manifest.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary_manifest.replace(manifest_path)

    try:
        load_skyfield_ephemeris(cache_dir, load_file)
    except AdapterUnavailable as exc:
        manifest_path.unlink(missing_ok=True)
        raise EvaluationError(f"Prepared Skyfield kernels failed validation: {exc}") from exc

    print(f"Skyfield kernel manifest written to: {manifest_path}")
    return manifest_path


class SkyfieldAdapter:
    """Skyfield using DE440s plus local planetary-center kernel excerpts."""

    name = "Skyfield"

    def __init__(self, cache_dir: Path) -> None:
        try:
            from skyfield.api import load, load_file, wgs84
        except ImportError as exc:
            raise AdapterUnavailable("Skyfield is not installed.") from exc

        self._ephemeris, self._kernels = load_skyfield_ephemeris(cache_dir, load_file)
        self._timescale = load.timescale(builtin=True)
        self._wgs84 = wgs84
        self._earth = self._ephemeris["earth"]
        self.version = importlib.metadata.version("skyfield")

    def calculate(self, case: SolarCase) -> SolarPosition:
        observer = self._wgs84.latlon(
            latitude_degrees=case.latitude_degrees,
            longitude_degrees=case.longitude_degrees,
            elevation_m=case.elevation_meters,
        )
        moment = self._timescale.from_datetime(case.observed_at_utc)
        target = self._ephemeris[int(case.horizons_id)]

        apparent = (self._earth + observer).at(moment).observe(target).apparent()

        altitude, azimuth, _ = apparent.altaz(pressure_mbar=0.0)

        local_apparent_sidereal = normalize_hours(moment.gast + case.longitude_degrees / 15.0)

        return SolarPosition(
            altitude_degrees=float(altitude.degrees),
            azimuth_degrees=float(azimuth.degrees) % 360.0,
            local_apparent_sidereal_hours=local_apparent_sidereal,
        )


def load_astropy_kernel_paths(
    cache_dir: Path,
) -> tuple[dict[str, Path], str, str]:
    """Validate the manifest and explicit SPK segments needed by Astropy."""
    manifest_path = cache_dir / SKYFIELD_MANIFEST

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AdapterUnavailable(
            f"Missing or unreadable astronomy kernel manifest: {manifest_path}. "
            "Run `solar_system.py prepare-skyfield-data` first."
        ) from exc

    if manifest.get("schema_version") != 1:
        raise AdapterUnavailable("Unsupported astronomy kernel manifest schema.")

    coverage = manifest.get("date_coverage", {})
    coverage_start = coverage.get("start")
    coverage_end = coverage.get("end")
    if not isinstance(coverage_start, str) or not isinstance(coverage_end, str):
        raise AdapterUnavailable("Astronomy kernel manifest has no valid date coverage.")

    try:
        if datetime.fromisoformat(coverage_start).date() > datetime.fromisoformat(
            coverage_end
        ).date():
            raise ValueError("start date is after end date")
    except ValueError as exc:
        raise AdapterUnavailable("Astronomy kernel manifest has invalid date coverage.") from exc

    try:
        from jplephem.spk import SPK
    except ImportError as exc:
        raise AdapterUnavailable("Astropy's JPL ephemeris support requires jplephem.") from exc

    manifest_files = manifest.get("files", {})
    paths: dict[str, Path] = {}

    for filename, required_segments in ASTROPY_REQUIRED_KERNEL_SEGMENTS.items():
        path = cache_dir / filename
        record = manifest_files.get(filename)

        if not isinstance(record, dict):
            raise AdapterUnavailable(
                f"Kernel manifest has no entry for {filename}."
            )

        if not path.is_file():
            raise AdapterUnavailable(f"Missing local Astropy kernel: {path}.")

        expected_digest = record.get("sha256")
        if not isinstance(expected_digest, str) or sha256_file(path) != expected_digest:
            raise AdapterUnavailable(
                f"SHA-256 mismatch for {filename}; run "
                "`solar_system.py prepare-skyfield-data --overwrite`."
            )

        try:
            kernel = SPK.open(str(path))
        except Exception as exc:
            raise AdapterUnavailable(
                f"Could not open Astropy SPK kernel {filename}: {exc}"
            ) from exc

        try:
            available_segments = {
                (segment.center, segment.target) for segment in kernel.segments
            }
        finally:
            kernel.close()

        missing_segments = sorted(set(required_segments) - available_segments)
        if missing_segments:
            formatted = ", ".join(
                f"{center}->{target}" for center, target in missing_segments
            )
            raise AdapterUnavailable(
                f"Kernel {filename} is missing required SPK segment(s): {formatted}."
            )

        paths[filename] = path

    return paths, coverage_start, coverage_end


class AstropyAdapter:
    """Astropy using explicit JPL SPK chains and actual planetary centers."""

    name = "Astropy"

    def __init__(self, cache_dir: Path) -> None:
        try:
            import astropy.units as units
            from astropy.constants import c
            from astropy.coordinates import (
                GCRS,
                ICRS,
                AltAz,
                EarthLocation,
                get_body_barycentric,
            )
            from astropy.time import Time
            from astropy.utils import iers
        except ImportError as exc:
            raise AdapterUnavailable("Astropy is not installed.") from exc

        self._kernel_paths, self._coverage_start, self._coverage_end = (
            load_astropy_kernel_paths(cache_dir)
        )

        iers.conf.auto_download = False

        self._units = units
        self._speed_of_light = c
        self._altaz = AltAz
        self._earth_location = EarthLocation
        self._gcrs = GCRS
        self._icrs = ICRS
        self._get_body_barycentric = get_body_barycentric
        self._time = Time
        self.version = importlib.metadata.version("astropy")

    def _barycentric_position(self, body: str, moment: Any) -> Any:
        """Return a body's barycentric position from explicit SPK segment chains."""
        try:
            chains = ASTROPY_BODY_KERNEL_CHAINS[body]
        except KeyError as exc:
            raise EvaluationError(f"Astropy has no explicit kernel chain for {body}.") from exc

        position = None

        for filename, segment_pairs in chains:
            component = self._get_body_barycentric(
                list(segment_pairs),
                moment,
                ephemeris=str(self._kernel_paths[filename]),
            )
            position = component if position is None else position + component

        if position is None:
            raise EvaluationError(f"Astropy kernel chain for {body} is empty.")

        return position

    def _apparent_body_position(
        self,
        body: str,
        moment: Any,
        observer_geocentric_position: Any,
    ) -> Any:
        """Apply Astropy's iterative light-time correction to an explicit SPK chain."""
        units = self._units
        earth_position = self._get_body_barycentric(
            list(ASTROPY_EARTH_KERNEL_CHAIN[0][1]),
            moment,
            ephemeris=str(self._kernel_paths[SKYFIELD_EPHEMERIS]),
        )
        observer_barycentric_position = earth_position + observer_geocentric_position

        delta_light_travel_time = 20.0 * units.s
        light_travel_time = 0.0 * units.s
        emitted_time = moment

        while abs(delta_light_travel_time) > 1.0e-8 * units.s:
            body_position = self._barycentric_position(body, emitted_time)
            distance = (body_position - observer_barycentric_position).norm()
            delta_light_travel_time = light_travel_time - distance / self._speed_of_light
            light_travel_time = distance / self._speed_of_light
            emitted_time = moment - light_travel_time

        return self._barycentric_position(body, emitted_time)

    def calculate(self, case: SolarCase) -> SolarPosition:
        observed_date = case.observed_at_utc.date().isoformat()
        if not self._coverage_start <= observed_date <= self._coverage_end:
            raise EvaluationError(
                f"Astropy kernels cover {self._coverage_start} through "
                f"{self._coverage_end}; {case.case_id} is outside that range."
            )

        units = self._units
        location = self._earth_location.from_geodetic(
            lon=case.longitude_degrees * units.deg,
            lat=case.latitude_degrees * units.deg,
            height=case.elevation_meters * units.m,
        )
        moment = self._time(case.observed_at_utc, scale="utc")
        observer_geocentric_position, observer_geocentric_velocity = (
            location.get_gcrs_posvel(moment)
        )

        apparent_barycentric_position = self._apparent_body_position(
            case.body,
            moment,
            observer_geocentric_position,
        )

        body = self._icrs(apparent_barycentric_position).transform_to(
            self._gcrs(
                obstime=moment,
                obsgeoloc=observer_geocentric_position,
                obsgeovel=observer_geocentric_velocity,
            )
        )

        horizontal = body.transform_to(
            self._altaz(
                obstime=moment,
                location=location,
                pressure=0.0 * units.hPa,
            )
        )

        sidereal = moment.sidereal_time(
            "apparent",
            longitude=location.lon,
        ).hour

        return SolarPosition(
            altitude_degrees=float(horizontal.alt.degree),
            azimuth_degrees=float(horizontal.az.degree) % 360.0,
            local_apparent_sidereal_hours=normalize_hours(float(sidereal)),
        )


class PyEphemAdapter:
    """PyEphem using its built-in planetary routines."""

    name = "PyEphem"

    def __init__(self) -> None:
        try:
            import ephem
        except ImportError as exc:
            raise AdapterUnavailable("PyEphem is not installed.") from exc

        self._ephem = ephem
        self.version = importlib.metadata.version("ephem")

    def calculate(self, case: SolarCase) -> SolarPosition:
        ephem = self._ephem

        observer = ephem.Observer()
        observer.lat = str(case.latitude_degrees)
        observer.lon = str(case.longitude_degrees)
        observer.elevation = case.elevation_meters
        observer.pressure = 0.0
        observer.date = case.observed_at_utc.replace(tzinfo=None)

        body_type = getattr(ephem, case.body.title())
        body = body_type()
        body.compute(observer)

        sidereal = math.degrees(float(observer.sidereal_time())) / 15.0

        return SolarPosition(
            altitude_degrees=math.degrees(float(body.alt)),
            azimuth_degrees=math.degrees(float(body.az)) % 360.0,
            local_apparent_sidereal_hours=normalize_hours(sidereal),
        )


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        raise ValueError("Cannot calculate percentile from empty values.")

    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def benchmark(
    adapter: Any,
    case: SolarCase,
    iterations: int,
) -> dict[str, float | int]:
    """Measure calculation time and Python-traced allocation separately."""
    if iterations < 1:
        raise ValueError("Iterations must be at least one.")

    if tracemalloc.is_tracing():
        raise RuntimeError("tracemalloc must be disabled before benchmarking.")

    for _ in range(5):
        adapter.calculate(case)

    timings: list[float] = []

    for _ in range(iterations):
        started = time.perf_counter()
        adapter.calculate(case)
        timings.append(time.perf_counter() - started)

    gc.collect()
    tracemalloc.start()

    try:
        baseline, _ = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()

        for _ in range(iterations):
            adapter.calculate(case)

        current, peak = tracemalloc.get_traced_memory()
        incremental_peak = max(0, peak - baseline)
        retained_delta = current - baseline
    finally:
        tracemalloc.stop()

    return {
        "iterations": iterations,
        "mean_microseconds": statistics.mean(timings) * 1_000_000,
        "median_microseconds": statistics.median(timings) * 1_000_000,
        "p95_microseconds": percentile(timings, 0.95) * 1_000_000,
        "peak_traced_bytes": incremental_peak,
        "retained_traced_bytes_delta": retained_delta,
    }


def build_adapters(
    selected: list[str],
    cache_dir: Path,
) -> tuple[dict[str, Any], dict[str, str]]:
    constructors = {
        "skyfield": lambda: SkyfieldAdapter(cache_dir),
        "astropy": lambda: AstropyAdapter(cache_dir),
        "pyephem": PyEphemAdapter,
    }

    adapters: dict[str, Any] = {}
    unavailable: dict[str, str] = {}

    for name in selected:
        try:
            adapters[name] = constructors[name]()
        except Exception as exc:
            unavailable[name] = f"{type(exc).__name__}: {exc}"

    return adapters, unavailable


def build_report(
    cases: list[SolarCase],
    references: dict[str, HorizonsReference],
    adapters: dict[str, Any],
    unavailable: dict[str, str],
    tolerance_arcseconds: float,
    sidereal_tolerance_seconds: float,
    horizon_threshold_degrees: float,
    iterations: int,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "evaluation": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "reference_source": "NASA/JPL Horizons",
            "reference_position": "topocentric apparent airless AZ/EL",
            "sidereal_time": "local apparent sidereal time",
            "horizon_threshold_degrees": horizon_threshold_degrees,
            "reference_tolerance_arcseconds": tolerance_arcseconds,
            "sidereal_time_tolerance_seconds": sidereal_tolerance_seconds,
            "refraction": "disabled",
            "network_access_requested_by_evaluation": False,
            "iterations_per_case": iterations,
            "memory_scope": ("Python-traced allocations only; not total process RSS"),
            "astropy_planetary_center_validation": (
                "Astropy uses explicit JPL SPK chains ending at planetary-center "
                "target IDs 499, 599, and 699 for Mars, Jupiter, and Saturn; "
                "per-case apparent positions are independently checked against "
                "the frozen Horizons references."
            ),
        },
        "unavailable_engines": unavailable,
        "engines": {},
        "cases": [],
    }

    summaries: dict[str, dict[str, Any]] = {}

    for adapter in adapters.values():
        summaries[adapter.name] = {
            "version": adapter.version,
            "passed_reference": True,
            "maximum_position_error_arcseconds": 0.0,
            "maximum_sidereal_error_seconds": 0.0,
            "mean_calculation_microseconds": 0.0,
            "maximum_p95_microseconds": 0.0,
            "maximum_peak_traced_bytes": 0,
            "maximum_retained_traced_bytes_delta": 0,
        }

    for case in cases:
        reference = references[case.case_id]
        reference_position = SolarPosition(
            altitude_degrees=reference.altitude_degrees,
            azimuth_degrees=reference.azimuth_degrees,
            local_apparent_sidereal_hours=(reference.local_apparent_sidereal_hours),
        )

        case_result: dict[str, Any] = {
            "id": case.case_id,
            "body": case.body,
            "observer": case.observer_id,
            "observed_at_utc": case.observed_at_utc.isoformat(),
            "reference": asdict(reference),
            "engines": {},
        }

        for adapter in adapters.values():
            summary = summaries[adapter.name]

            try:
                position = adapter.calculate(case)
                position_error = angular_separation_arcseconds(
                    position,
                    reference_position,
                )
                sidereal_error = sidereal_difference_seconds(
                    position.local_apparent_sidereal_hours,
                    reference.local_apparent_sidereal_hours,
                )
                performance = benchmark(adapter, case, iterations)

                passed = (
                    position_error <= tolerance_arcseconds
                    and sidereal_error <= sidereal_tolerance_seconds
                )

                case_result["engines"][adapter.name] = {
                    "altitude_degrees": position.altitude_degrees,
                    "azimuth_degrees": position.azimuth_degrees,
                    "local_apparent_sidereal_hours": (position.local_apparent_sidereal_hours),
                    "position_error_arcseconds": position_error,
                    "sidereal_error_seconds": sidereal_error,
                    "horizon_classification": classify_horizon(
                        position.altitude_degrees,
                        horizon_threshold_degrees,
                    ),
                    "passed_reference": passed,
                    "performance": performance,
                }

                summary["passed_reference"] &= passed
                summary["maximum_position_error_arcseconds"] = max(
                    summary["maximum_position_error_arcseconds"],
                    position_error,
                )
                summary["maximum_sidereal_error_seconds"] = max(
                    summary["maximum_sidereal_error_seconds"],
                    sidereal_error,
                )
                summary["mean_calculation_microseconds"] += performance["mean_microseconds"] / len(
                    cases
                )
                summary["maximum_p95_microseconds"] = max(
                    summary["maximum_p95_microseconds"],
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
                case_result["engines"][adapter.name] = {
                    "error": f"{type(exc).__name__}: {exc}",
                    "passed_reference": False,
                }
                summary["passed_reference"] = False

        report["cases"].append(case_result)

    report["engines"] = summaries
    return report


def normalize_json_value(value: Any) -> Any:
    """Convert common third-party scalar values into JSON-native values."""
    if isinstance(value, dict):
        return {str(key): normalize_json_value(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [normalize_json_value(item) for item in value]

    if isinstance(value, bool) or value is None or isinstance(value, (str, int, float)):
        return value

    # NumPy scalar types expose item(), which returns the corresponding
    # native Python scalar. Avoid importing NumPy into production code.
    item_method = getattr(value, "item", None)
    if callable(item_method):
        normalized = item_method()
        if normalized is not value:
            return normalize_json_value(normalized)

    raise TypeError(f"Unsupported JSON value: {type(value).__module__}.{type(value).__name__}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Expanded solar-system astronomy evaluation.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare = subparsers.add_parser(
        "prepare",
        help="Explicitly retrieve JPL Horizons reference data.",
    )
    prepare.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    prepare.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REFERENCE_FILE,
    )
    prepare.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing reference file intentionally.",
    )

    prepare_skyfield = subparsers.add_parser(
        "prepare-skyfield-data",
        help="Prepare local JPL kernels for offline Skyfield evaluation.",
    )
    prepare_skyfield.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    prepare_skyfield.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    prepare_skyfield.add_argument(
        "--overwrite",
        action="store_true",
        help="Refresh all JPL kernels instead of adopting existing local files.",
    )

    run = subparsers.add_parser(
        "run",
        help="Run offline evaluation against prepared reference data.",
    )
    run.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    run.add_argument(
        "--references",
        type=Path,
        default=DEFAULT_REFERENCE_FILE,
    )
    run.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    run.add_argument(
        "--engine",
        choices=("all", "skyfield", "astropy", "pyephem"),
        default="all",
    )
    run.add_argument("--iterations", type=int, default=200)
    run.add_argument("--output", type=Path)

    args = parser.parse_args()

    try:
        cases, tolerance, sidereal_tolerance, horizon_threshold = load_cases(args.cases)

        if args.command == "prepare":
            prepare_references(
                cases,
                args.output,
                overwrite=args.overwrite,
            )
            return 0

        if args.command == "prepare-skyfield-data":
            prepare_skyfield_data(
                cases,
                args.cache_dir,
                overwrite=args.overwrite,
            )
            return 0

        if args.iterations < 1:
            parser.error("--iterations must be at least one.")

        references = load_references(args.references, cases)

        selected = ["skyfield", "astropy", "pyephem"] if args.engine == "all" else [args.engine]

        adapters, unavailable = build_adapters(
            selected,
            args.cache_dir,
        )

        if not adapters:
            print("No requested engine could be initialized.")
            for name, reason in unavailable.items():
                print(f"- {name}: {reason}")
            return 2

        report = build_report(
            cases=cases,
            references=references,
            adapters=adapters,
            unavailable=unavailable,
            tolerance_arcseconds=tolerance,
            sidereal_tolerance_seconds=sidereal_tolerance,
            horizon_threshold_degrees=horizon_threshold,
            iterations=args.iterations,
        )

        rendered = json.dumps(
            normalize_json_value(report),
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )

        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered + "\n", encoding="utf-8")
            print(f"Report written to: {args.output}")

        print(rendered)

        failures = [
            name for name, result in report["engines"].items() if not result["passed_reference"]
        ]

        if failures:
            print("\nReference failures: " + ", ".join(failures))
            return 1

        print("\nAll initialized engines passed the reference tolerances.")
        return 0

    except EvaluationError as exc:
        print(f"Evaluation error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
