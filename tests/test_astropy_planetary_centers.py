"""Tests for Astropy's explicit planetary-center kernel adapter."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "astronomy-evaluation" / "solar_system.py"
SPEC = importlib.util.spec_from_file_location("astrooverlay_solar_system", SOURCE)
assert SPEC is not None and SPEC.loader is not None
solar_system = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = solar_system
SPEC.loader.exec_module(solar_system)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("mars", ((solar_system.SKYFIELD_EPHEMERIS, ((0, 4),)),
                  ("mars-2026.bsp", ((4, 499),)))),
        ("jupiter", ((solar_system.SKYFIELD_EPHEMERIS, ((0, 5),)),
                     ("jupiter-2026.bsp", ((5, 599),)))),
        ("saturn", ((solar_system.SKYFIELD_EPHEMERIS, ((0, 6),)),
                    ("saturn-2026.bsp", ((6, 699),)))),
    ],
)
def test_outer_planet_chains_end_at_planet_centers(body, expected):
    assert solar_system.ASTROPY_BODY_KERNEL_CHAINS[body] == expected


class Vector:
    def __init__(self, value: float):
        self.value = value

    def __add__(self, other: Vector) -> Vector:
        return Vector(self.value + other.value)


@pytest.mark.parametrize(
    ("body", "expected_calls"),
    [
        (
            "mars",
            [
                ([(0, 4)], "de440s.bsp"),
                ([(4, 499)], "mars-2026.bsp"),
            ],
        ),
        (
            "jupiter",
            [
                ([(0, 5)], "de440s.bsp"),
                ([(5, 599)], "jupiter-2026.bsp"),
            ],
        ),
        (
            "saturn",
            [
                ([(0, 6)], "de440s.bsp"),
                ([(6, 699)], "saturn-2026.bsp"),
            ],
        ),
    ],
)
def test_barycentric_position_sums_explicit_center_segments(
    body, expected_calls
):
    adapter = solar_system.AstropyAdapter.__new__(solar_system.AstropyAdapter)
    adapter._kernel_paths = {
        filename: Path("/evaluation-cache") / filename
        for filename in (
            "de440s.bsp",
            "mars-2026.bsp",
            "jupiter-2026.bsp",
            "saturn-2026.bsp",
        )
    }

    calls = []

    def fake_get_body_barycentric(segment_pairs, moment, *, ephemeris):
        calls.append((segment_pairs, Path(ephemeris).name))
        return Vector(len(calls))

    adapter._get_body_barycentric = fake_get_body_barycentric

    result = adapter._barycentric_position(body, object())

    assert calls == expected_calls
    assert result.value == 3


class FakeSegment:
    def __init__(self, center, target):
        self.center = center
        self.target = target


class FakeKernel:
    def __init__(self, segments):
        self.segments = [FakeSegment(*pair) for pair in segments]
        self.closed = False

    def close(self):
        self.closed = True


def install_fake_jplephem(monkeypatch, segments_by_filename):
    class FakeSPK:
        @staticmethod
        def open(path):
            return FakeKernel(segments_by_filename[Path(path).name])

    package = types.ModuleType("jplephem")
    package.__path__ = []
    spk_module = types.ModuleType("jplephem.spk")
    spk_module.SPK = FakeSPK
    monkeypatch.setitem(sys.modules, "jplephem", package)
    monkeypatch.setitem(sys.modules, "jplephem.spk", spk_module)


def make_kernel_cache(tmp_path, monkeypatch, segments_by_filename=None):
    if segments_by_filename is None:
        segments_by_filename = {
            filename: segments
            for filename, segments in (
                solar_system.ASTROPY_REQUIRED_KERNEL_SEGMENTS.items()
            )
        }

    install_fake_jplephem(monkeypatch, segments_by_filename)

    files = {}
    for filename in solar_system.ASTROPY_REQUIRED_KERNEL_SEGMENTS:
        path = tmp_path / filename
        path.write_bytes(f"test-kernel:{filename}".encode())
        files[filename] = {
            "sha256": solar_system.sha256_file(path),
        }

    manifest = {
        "schema_version": 1,
        "date_coverage": {
            "start": "2026-03-19",
            "end": "2026-12-22",
        },
        "files": files,
    }
    (tmp_path / solar_system.SKYFIELD_MANIFEST).write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    return files


def test_load_astropy_kernel_paths_validates_manifest_and_segments(
    tmp_path, monkeypatch
):
    make_kernel_cache(tmp_path, monkeypatch)

    paths, start, end = solar_system.load_astropy_kernel_paths(tmp_path)

    assert set(paths) == set(solar_system.ASTROPY_REQUIRED_KERNEL_SEGMENTS)
    assert start == "2026-03-19"
    assert end == "2026-12-22"
    assert all(path.is_file() for path in paths.values())


def test_load_astropy_kernel_paths_rejects_checksum_mismatch(
    tmp_path, monkeypatch
):
    files = make_kernel_cache(tmp_path, monkeypatch)
    files["mars-2026.bsp"]["sha256"] = "0" * 64
    manifest_path = tmp_path / solar_system.SKYFIELD_MANIFEST
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"] = files
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(solar_system.AdapterUnavailable, match="SHA-256 mismatch"):
        solar_system.load_astropy_kernel_paths(tmp_path)


def test_load_astropy_kernel_paths_rejects_missing_planet_center_segment(
    tmp_path, monkeypatch
):
    segments = {
        filename: list(required)
        for filename, required in solar_system.ASTROPY_REQUIRED_KERNEL_SEGMENTS.items()
    }
    segments["jupiter-2026.bsp"] = []

    make_kernel_cache(tmp_path, monkeypatch, segments)

    with pytest.raises(
        solar_system.AdapterUnavailable,
        match=r"5->599",
    ):
        solar_system.load_astropy_kernel_paths(tmp_path)


def test_load_astropy_kernel_paths_rejects_missing_manifest(tmp_path):
    with pytest.raises(solar_system.AdapterUnavailable, match="manifest"):
        solar_system.load_astropy_kernel_paths(tmp_path)
