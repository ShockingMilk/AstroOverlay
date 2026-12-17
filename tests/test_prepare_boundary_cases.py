"""Unit tests for the boundary-case discovery helper."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

MODULE_PATH = (
    Path(__file__).parents[1]
    / "tools"
    / "astronomy-evaluation"
    / "prepare_boundary_cases.py"
)
SPEC = importlib.util.spec_from_file_location("astrooverlay_boundary_cases", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = module
SPEC.loader.exec_module(module)


def test_circular_distance_handles_zero_360_wrap() -> None:
    assert module.circular_distance_degrees(359.9, 0.1) == pytest.approx(0.2)


def test_observer_record_normalizes_utc() -> None:
    moment = datetime(2026, 6, 21, 12, 0, tzinfo=UTC)
    record = module.observer_record("test", module.ASHBURN, moment)
    assert record["id"] == "test"
    assert record["observed_at_utc"] == "2026-06-21T12:00:00Z"
    assert record["latitude_degrees"] == module.ASHBURN["latitude_degrees"]


def test_altitude_crossing_uses_bisection() -> None:
    class FakeAdapter:
        def calculate(self, case):
            # Altitude rises one degree per hour from the start of the day.
            hours = case.observed_at_utc.hour + case.observed_at_utc.minute / 60
            return SimpleNamespace(altitude_degrees=hours - 12.0)

    # Supply the minimal SolarCase contract used by _sun_case.
    class Case:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    fake_module = SimpleNamespace(SolarCase=Case)
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    end = start + timedelta(days=1)
    result = module.find_altitude_crossing(
        FakeAdapter(),
        fake_module,
        module.ASHBURN,
        start,
        end,
        target_altitude=0.0,
        sample_minutes=60,
    )
    assert abs((result - (start + timedelta(hours=12))).total_seconds()) <= 1.0


def test_kernel_coverage_samples_inside_manifest_bounds(tmp_path: Path) -> None:
    manifest = {
        "date_coverage": {"start": "2026-03-19", "end": "2026-12-22"}
    }
    (tmp_path / "skyfield-kernels.json").write_text(
        __import__("json").dumps(manifest), encoding="utf-8"
    )
    start, end = module.read_kernel_coverage(tmp_path)
    assert start == datetime(2026, 3, 20, 1, tzinfo=UTC)
    assert end == datetime(2026, 12, 21, 23, tzinfo=UTC)
    assert start < end
