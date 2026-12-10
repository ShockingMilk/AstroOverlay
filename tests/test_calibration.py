from datetime import UTC, datetime
from pathlib import Path

import pytest

from astro_overlay.calibration import (
    CalibrationMethod,
    CalibrationPersistenceError,
    CalibrationSolution,
    CalibrationState,
    CalibrationStatus,
    CalibrationStore,
)
from astro_overlay.coordinates import EquatorialCoordinate


def create_solution() -> CalibrationSolution:
    return CalibrationSolution(
        center_coordinate=EquatorialCoordinate(10.5, 20.0),
        image_width_pixels=1280,
        image_height_pixels=960,
        rotation_degrees=180.0,
        pixel_scale_arcsec_per_pixel=2.5,
        solved_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        method=CalibrationMethod.PLATE_SOLVING,
        rms_error_arcsec=1.2,
    )


def test_uncalibrated_state_is_not_usable() -> None:
    state = CalibrationState.uncalibrated()

    assert state.status == CalibrationStatus.UNCALIBRATED
    assert state.is_usable is False


def test_calibrated_state_requires_solution() -> None:
    with pytest.raises(ValueError, match="requires a calibration solution"):
        CalibrationState(status=CalibrationStatus.CALIBRATED)


def test_calibrated_state_is_usable() -> None:
    state = CalibrationState.calibrated(create_solution())

    assert state.status == CalibrationStatus.CALIBRATED
    assert state.is_usable is True


def test_stale_state_is_not_usable() -> None:
    state = CalibrationState.stale(create_solution())

    assert state.status == CalibrationStatus.STALE
    assert state.solution is not None
    assert state.is_usable is False


def test_failed_state_requires_message() -> None:
    with pytest.raises(ValueError, match="requires an explanation"):
        CalibrationState.failed(" ")


def test_calibration_solution_requires_aware_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        CalibrationSolution(
            center_coordinate=EquatorialCoordinate(10.5, 20.0),
            image_width_pixels=1280,
            image_height_pixels=960,
            rotation_degrees=0,
            pixel_scale_arcsec_per_pixel=2.5,
            solved_at=datetime(2026, 1, 1, 12, 0),
            method=CalibrationMethod.MANUAL,
        )


def test_calibration_store_round_trip(tmp_path: Path) -> None:
    store = CalibrationStore(tmp_path / "calibration" / "solution.json")
    solution = create_solution()

    store.save(solution)
    loaded = store.load()

    assert loaded.status == CalibrationStatus.CALIBRATED
    assert loaded.solution == solution
    assert loaded.is_usable is True


def test_missing_calibration_file_is_uncalibrated(tmp_path: Path) -> None:
    store = CalibrationStore(tmp_path / "missing.json")

    assert store.load().status == CalibrationStatus.UNCALIBRATED


def test_clear_removes_saved_calibration(tmp_path: Path) -> None:
    store = CalibrationStore(tmp_path / "solution.json")
    store.save(create_solution())

    store.clear()

    assert store.load().status == CalibrationStatus.UNCALIBRATED


def test_corrupt_calibration_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "solution.json"
    path.write_text("{ invalid json", encoding="utf-8")
    store = CalibrationStore(path)

    with pytest.raises(CalibrationPersistenceError, match="Could not load"):
        store.load()


def test_unknown_calibration_format_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "solution.json"
    path.write_text('{"format_version": 99}', encoding="utf-8")
    store = CalibrationStore(path)

    with pytest.raises(CalibrationPersistenceError, match="Unsupported"):
        store.load()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_calibration_values_are_rejected(value: float) -> None:
    solution = create_solution()

    with pytest.raises(ValueError):
        CalibrationSolution(
            center_coordinate=solution.center_coordinate,
            image_width_pixels=solution.image_width_pixels,
            image_height_pixels=solution.image_height_pixels,
            rotation_degrees=value,
            pixel_scale_arcsec_per_pixel=solution.pixel_scale_arcsec_per_pixel,
            solved_at=solution.solved_at,
            method=solution.method,
        )

    with pytest.raises(ValueError):
        CalibrationSolution(
            center_coordinate=solution.center_coordinate,
            image_width_pixels=solution.image_width_pixels,
            image_height_pixels=solution.image_height_pixels,
            rotation_degrees=solution.rotation_degrees,
            pixel_scale_arcsec_per_pixel=value,
            solved_at=solution.solved_at,
            method=solution.method,
        )

    with pytest.raises(ValueError):
        CalibrationSolution(
            center_coordinate=solution.center_coordinate,
            image_width_pixels=solution.image_width_pixels,
            image_height_pixels=solution.image_height_pixels,
            rotation_degrees=solution.rotation_degrees,
            pixel_scale_arcsec_per_pixel=solution.pixel_scale_arcsec_per_pixel,
            solved_at=solution.solved_at,
            method=solution.method,
            rms_error_arcsec=value,
        )
