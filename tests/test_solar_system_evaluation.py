"""Tests for the development-only solar-system evaluation harness."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

MODULE_PATH = Path(__file__).parents[1] / "tools" / "astronomy-evaluation" / "solar_system.py"

SPEC = importlib.util.spec_from_file_location(
    "solar_system_evaluation",
    MODULE_PATH,
)

assert SPEC is not None
assert SPEC.loader is not None

solar_system = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = solar_system
SPEC.loader.exec_module(solar_system)

EvaluationError = solar_system.EvaluationError
AdapterUnavailable = solar_system.AdapterUnavailable
SolarCase = solar_system.SolarCase
SolarPosition = solar_system.SolarPosition
build_horizons_parameters = solar_system.build_horizons_parameters
classify_horizon = solar_system.classify_horizon
load_cases = solar_system.load_cases
normalize_hours = solar_system.normalize_hours
parse_horizons_result = solar_system.parse_horizons_result
sidereal_difference_seconds = solar_system.sidereal_difference_seconds
normalize_json_value = solar_system.normalize_json_value
load_skyfield_ephemeris = solar_system.load_skyfield_ephemeris
sha256_file = solar_system.sha256_file
SKYFIELD_KERNEL_SPECS = solar_system.SKYFIELD_KERNEL_SPECS
SKYFIELD_EPHEMERIS = solar_system.SKYFIELD_EPHEMERIS
SKYFIELD_MANIFEST = solar_system.SKYFIELD_MANIFEST
SKYFIELD_REQUIRED_TARGET_IDS = solar_system.SKYFIELD_REQUIRED_TARGET_IDS

CASES = Path("tools/astronomy-evaluation/solar-system-cases.json")


def test_default_cases_load_and_expand() -> None:
    cases, tolerance, sidereal_tolerance, horizon_threshold = load_cases(CASES)

    assert len(cases) == 21
    assert tolerance == 180.0
    assert sidereal_tolerance == 10.0
    assert horizon_threshold == 0.0
    assert {case.body for case in cases} == {
        "sun",
        "moon",
        "mercury",
        "venus",
        "mars",
        "jupiter",
        "saturn",
    }
    assert {case.observer_id for case in cases} == {
        "ashburn",
        "sydney",
        "tromso",
    }


def test_case_timestamps_are_aware_utc() -> None:
    cases, *_ = load_cases(CASES)

    assert all(case.observed_at_utc.tzinfo is UTC for case in cases)


def test_case_loader_rejects_invalid_latitude(tmp_path: Path) -> None:
    payload = {
        "schema_version": 1,
        "reference_tolerance_arcseconds": 180,
        "sidereal_time_tolerance_seconds": 10,
        "horizon_threshold_degrees": 0,
        "bodies": [{"name": "sun", "horizons_id": "10"}],
        "observers": [
            {
                "id": "invalid",
                "latitude_degrees": 91,
                "longitude_degrees": 0,
                "elevation_meters": 0,
                "observed_at_utc": "2026-01-01T00:00:00Z",
            }
        ],
    }
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(EvaluationError, match="latitude"):
        load_cases(path)


def test_case_loader_rejects_wrong_horizons_id(tmp_path: Path) -> None:
    payload = {
        "schema_version": 1,
        "reference_tolerance_arcseconds": 180,
        "sidereal_time_tolerance_seconds": 10,
        "horizon_threshold_degrees": 0,
        "bodies": [{"name": "mars", "horizons_id": "10"}],
        "observers": [
            {
                "id": "test",
                "latitude_degrees": 0,
                "longitude_degrees": 0,
                "elevation_meters": 0,
                "observed_at_utc": "2026-01-01T00:00:00Z",
            }
        ],
    }
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(EvaluationError, match="Horizons ID"):
        load_cases(path)


def test_horizons_parameters_are_explicit() -> None:
    case = SolarCase(
        case_id="mars-test",
        body="mars",
        horizons_id="499",
        observer_id="test",
        latitude_degrees=40.0,
        longitude_degrees=-75.0,
        elevation_meters=100.0,
        observed_at_utc=datetime(2026, 1, 1, tzinfo=UTC),
    )

    parameters = build_horizons_parameters(case)

    assert parameters["EPHEM_TYPE"] == "OBSERVER"
    assert parameters["CENTER"] == "coord"
    assert parameters["COORD_TYPE"] == "GEODETIC"
    assert parameters["SITE_COORD"] == "-75.0,40.0,100.0"
    assert parameters["TIME_TYPE"] == "UT"
    assert parameters["QUANTITIES"] == "'4,7'"
    assert parameters["APPARENT"] == "AIRLESS"
    assert parameters["CSV_FORMAT"] == "YES"


def test_horizons_result_parser() -> None:
    case = SolarCase(
        case_id="mars-test",
        body="mars",
        horizons_id="499",
        observer_id="test",
        latitude_degrees=40.0,
        longitude_degrees=-75.0,
        elevation_meters=100.0,
        observed_at_utc=datetime(2026, 1, 1, tzinfo=UTC),
    )

    result = """Target body name: Mars
$$SOE
2026-Jan-01 00:00:00.000, 123.5, -12.25, 06 30 00.000
$$EOE
"""

    parsed = parse_horizons_result(result, case)

    assert parsed.azimuth_degrees == 123.5
    assert parsed.altitude_degrees == -12.25
    assert parsed.local_apparent_sidereal_hours == pytest.approx(6.5)
    assert parsed.source == "JPL Horizons observer table"


def test_horizons_parser_rejects_missing_data() -> None:
    case = SolarCase(
        case_id="mars-test",
        body="mars",
        horizons_id="499",
        observer_id="test",
        latitude_degrees=40.0,
        longitude_degrees=-75.0,
        elevation_meters=100.0,
        observed_at_utc=datetime(2026, 1, 1, tzinfo=UTC),
    )

    with pytest.raises(EvaluationError, match="no data block"):
        parse_horizons_result("No data available.", case)


@pytest.mark.parametrize(
    ("altitude", "expected"),
    [
        (45.0, "above"),
        (-45.0, "below"),
        (0.0, "at_threshold"),
        (1e-10, "at_threshold"),
    ],
)
def test_horizon_classification(
    altitude: float,
    expected: str,
) -> None:
    assert classify_horizon(altitude) == expected


def test_horizon_classification_uses_configured_threshold() -> None:
    assert classify_horizon(12.0, 15.0) == "below"
    assert classify_horizon(15.0, 15.0) == "at_threshold"
    assert classify_horizon(18.0, 15.0) == "above"


def test_horizon_classification_rejects_non_finite_values() -> None:
    with pytest.raises(ValueError, match="finite"):
        classify_horizon(float("nan"))


def test_sidereal_hours_normalize() -> None:
    assert normalize_hours(25.0) == 1.0
    assert normalize_hours(-1.0) == 23.0


def test_sidereal_difference_wraps_at_24_hours() -> None:
    assert sidereal_difference_seconds(23.999, 0.001) == pytest.approx(7.2)


def test_solar_position_data_contract() -> None:
    position = SolarPosition(
        altitude_degrees=30.0,
        azimuth_degrees=360.0,
        local_apparent_sidereal_hours=12.0,
    )

    assert position.altitude_degrees == 30.0
    assert position.azimuth_degrees == 360.0


def test_parse_horizons_result_handles_blank_fields_and_trailing_delimiter() -> None:
    case = SolarCase(
        case_id="sun-ashburn",
        body="sun",
        horizons_id="10",
        observer_id="ashburn",
        latitude_degrees=39.0438,
        longitude_degrees=-77.4874,
        elevation_meters=90.0,
        observed_at_utc=datetime(2026, 6, 21, 4, 0, tzinfo=UTC),
    )

    result = """Target body name: Sun
$$SOE
 2026-Jun-21 04:00:00.000, ,m, 341.800593, -25.308060, 16.7923613247,
$$EOE
"""

    reference = parse_horizons_result(result, case)

    assert reference.azimuth_degrees == pytest.approx(341.800593)
    assert reference.altitude_degrees == pytest.approx(-25.308060)
    assert reference.local_apparent_sidereal_hours == pytest.approx(16.7923613247)


def test_normalize_json_value_handles_nested_native_values() -> None:
    value = {
        "passed": True,
        "measurements": [1.25, 2, None],
        "metadata": {"name": "Skyfield"},
    }

    assert normalize_json_value(value) == value


def test_normalize_json_value_rejects_unsupported_values() -> None:
    with pytest.raises(TypeError, match="Unsupported JSON value"):
        normalize_json_value(object())


def _write_fake_kernel_set(cache_dir: Path, target_ids: set[int]) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    paths = [
        cache_dir / SKYFIELD_EPHEMERIS,
        *(cache_dir / spec["filename"] for spec in SKYFIELD_KERNEL_SPECS),
    ]
    files: dict[str, dict[str, str]] = {}

    for index, path in enumerate(paths):
        path.write_bytes(f"fake-kernel-{index}".encode())
        files[path.name] = {"sha256": sha256_file(path)}

    manifest = {
        "schema_version": 1,
        "files": files,
        "date_coverage": {"start": "2026-03-19", "end": "2026-12-22"},
    }
    (cache_dir / SKYFIELD_MANIFEST).write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )


class _FakeKernel:
    def __init__(self, target_ids: set[int]) -> None:
        self.segments = [SimpleNamespace(target=target_id) for target_id in target_ids]

    def __getitem__(self, target_id: int) -> object:
        if target_id not in {segment.target for segment in self.segments}:
            raise KeyError(target_id)
        return object()


def _fake_kernel_loader(target_ids: set[int]):
    def load_file(path: str) -> _FakeKernel:
        if Path(path).name == SKYFIELD_EPHEMERIS:
            base_targets = target_ids - {499, 599, 699}
            return _FakeKernel(base_targets)
        spec = next(
            item for item in SKYFIELD_KERNEL_SPECS if item["filename"] == Path(path).name
        )
        target_id = int(spec["target_id"])
        return _FakeKernel({target_id} if target_id in target_ids else set())

    return load_file


def test_skyfield_kernel_loader_combines_and_validates_all_targets(tmp_path: Path) -> None:
    _write_fake_kernel_set(tmp_path, set(SKYFIELD_REQUIRED_TARGET_IDS))

    ephemeris, kernels = load_skyfield_ephemeris(
        tmp_path,
        _fake_kernel_loader(set(SKYFIELD_REQUIRED_TARGET_IDS)),
    )

    assert len(kernels) == 4
    assert all(ephemeris[target_id] is not None for target_id in SKYFIELD_REQUIRED_TARGET_IDS)
    assert len(ephemeris.segments) == len(SKYFIELD_REQUIRED_TARGET_IDS)


def test_skyfield_kernel_loader_rejects_missing_kernel(tmp_path: Path) -> None:
    _write_fake_kernel_set(tmp_path, set(SKYFIELD_REQUIRED_TARGET_IDS))
    (tmp_path / "mars-2026.bsp").unlink()

    with pytest.raises(AdapterUnavailable, match="Missing local Skyfield kernel"):
        load_skyfield_ephemeris(
            tmp_path,
            _fake_kernel_loader(set(SKYFIELD_REQUIRED_TARGET_IDS)),
        )


def test_skyfield_kernel_loader_rejects_checksum_mismatch(tmp_path: Path) -> None:
    _write_fake_kernel_set(tmp_path, set(SKYFIELD_REQUIRED_TARGET_IDS))
    (tmp_path / SKYFIELD_EPHEMERIS).write_bytes(b"changed")

    with pytest.raises(AdapterUnavailable, match="SHA-256 mismatch"):
        load_skyfield_ephemeris(
            tmp_path,
            _fake_kernel_loader(set(SKYFIELD_REQUIRED_TARGET_IDS)),
        )


def test_skyfield_kernel_loader_rejects_missing_planet_center(tmp_path: Path) -> None:
    available_targets = set(SKYFIELD_REQUIRED_TARGET_IDS) - {699}
    _write_fake_kernel_set(tmp_path, available_targets)

    with pytest.raises(AdapterUnavailable, match="699"):
        load_skyfield_ephemeris(
            tmp_path,
            _fake_kernel_loader(available_targets),
        )
