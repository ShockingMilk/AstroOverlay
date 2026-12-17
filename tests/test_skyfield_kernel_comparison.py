"""Tests for the isolated Skyfield kernel comparison helper."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "astronomy-evaluation"
    / "compare_skyfield_kernels.py"
)

spec = importlib.util.spec_from_file_location("compare_skyfield_kernels", SCRIPT)
assert spec is not None and spec.loader is not None
comparison = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comparison)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("sun", 10),
        ("moon", 301),
        ("mercury", 199),
        ("venus", 299),
        ("mars", 4),
        ("jupiter", 5),
        ("saturn", 6),
    ],
)
def test_target_id_for_case_uses_de440s_targets(body: str, expected: int) -> None:
    evaluator = SimpleNamespace(
        BODY_IDS={
            "sun": "10",
            "moon": "301",
            "mercury": "199",
            "venus": "299",
            "mars": "499",
            "jupiter": "599",
            "saturn": "699",
        }
    )

    assert comparison.target_id_for_case(body, evaluator) == expected


def test_target_id_for_case_rejects_unknown_body() -> None:
    with pytest.raises(comparison.KernelComparisonError, match="Unsupported"):
        comparison.target_id_for_case("pluto", SimpleNamespace(BODY_IDS={}))


def test_verify_de440s_file_accepts_matching_manifest_checksum(tmp_path: Path) -> None:
    kernel = tmp_path / "de440s.bsp"
    kernel.write_bytes(b"test-kernel-content")
    digest = hashlib.sha256(kernel.read_bytes()).hexdigest()
    (tmp_path / "skyfield-kernels.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": {"de440s.bsp": {"sha256": digest}},
            }
        ),
        encoding="utf-8",
    )
    evaluator = SimpleNamespace(
        SKYFIELD_MANIFEST="skyfield-kernels.json",
        SKYFIELD_EPHEMERIS="de440s.bsp",
        sha256_file=lambda path: hashlib.sha256(path.read_bytes()).hexdigest(),
    )

    assert comparison.verify_de440s_file(tmp_path, evaluator) == kernel


def test_verify_de440s_file_rejects_checksum_mismatch(tmp_path: Path) -> None:
    kernel = tmp_path / "de440s.bsp"
    kernel.write_bytes(b"modified-kernel-content")
    (tmp_path / "skyfield-kernels.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": {"de440s.bsp": {"sha256": "0" * 64}},
            }
        ),
        encoding="utf-8",
    )
    evaluator = SimpleNamespace(
        SKYFIELD_MANIFEST="skyfield-kernels.json",
        SKYFIELD_EPHEMERIS="de440s.bsp",
        sha256_file=lambda path: hashlib.sha256(path.read_bytes()).hexdigest(),
    )

    with pytest.raises(comparison.KernelComparisonError, match="SHA-256"):
        comparison.verify_de440s_file(tmp_path, evaluator)


def test_verify_de440s_file_rejects_missing_supplementary_independent_manifest_entry(
    tmp_path: Path,
) -> None:
    """The lean validator needs only the DE440s manifest entry."""
    kernel = tmp_path / "de440s.bsp"
    kernel.write_bytes(b"test-kernel-content")
    digest = hashlib.sha256(kernel.read_bytes()).hexdigest()
    (tmp_path / "skyfield-kernels.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": {"de440s.bsp": {"sha256": digest}},
            }
        ),
        encoding="utf-8",
    )
    evaluator = SimpleNamespace(
        SKYFIELD_MANIFEST="skyfield-kernels.json",
        SKYFIELD_EPHEMERIS="de440s.bsp",
        sha256_file=lambda path: hashlib.sha256(path.read_bytes()).hexdigest(),
    )

    assert comparison.verify_de440s_file(tmp_path, evaluator) == kernel


def test_barycenter_adapter_calculate_uses_its_evaluator_reference() -> None:
    class FakePosition:
        def __init__(self, altitude_degrees, azimuth_degrees, local_apparent_sidereal_hours):
            self.altitude_degrees = altitude_degrees
            self.azimuth_degrees = azimuth_degrees
            self.local_apparent_sidereal_hours = local_apparent_sidereal_hours

    class FakeAngle:
        def __init__(self, degrees):
            self.degrees = degrees

    class FakeApparent:
        def altaz(self, pressure_mbar):
            assert pressure_mbar == 0.0
            return FakeAngle(12.5), FakeAngle(725.0), None

    class FakeAstrometric:
        def apparent(self):
            return FakeApparent()

    class FakeObserver:
        def at(self, moment):
            assert moment.gast == 10.0
            return self

        def observe(self, target):
            assert target == "mars-barycenter"
            return FakeAstrometric()

    class FakeEarth:
        def __add__(self, observer):
            assert isinstance(observer, FakeObserver)
            return FakeObserver()

    class FakeTimescale:
        def from_datetime(self, value):
            assert value == "2026-06-21T12:00:00Z"
            return SimpleNamespace(gast=10.0)

    evaluator = SimpleNamespace(
        BODY_IDS={"mars": "499"},
        SolarPosition=FakePosition,
    )
    adapter = comparison.De440sBarycenterAdapter.__new__(
        comparison.De440sBarycenterAdapter
    )
    adapter._evaluator = evaluator
    adapter._wgs84 = SimpleNamespace(
        latlon=lambda **kwargs: FakeObserver()
    )
    adapter._timescale = FakeTimescale()
    adapter._earth = FakeEarth()
    adapter._ephemeris = {4: "mars-barycenter"}
    case = SimpleNamespace(
        latitude_degrees=1.0,
        longitude_degrees=2.0,
        elevation_meters=3.0,
        observed_at_utc="2026-06-21T12:00:00Z",
        body="mars",
    )

    result = adapter.calculate(case)

    assert result.altitude_degrees == 12.5
    assert result.azimuth_degrees == 5.0
    assert result.local_apparent_sidereal_hours == 10.0 + 2.0 / 15.0
