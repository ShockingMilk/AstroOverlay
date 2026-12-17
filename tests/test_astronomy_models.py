"""Tests for provider-independent astronomy result models."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from astro_overlay.astronomy import (
    AstronomicalPosition,
    PositionReference,
    SolarSystemBody,
)
from astro_overlay.coordinates import EquatorialCoordinate


def _position(**overrides: object) -> AstronomicalPosition:
    values = {
        "body": SolarSystemBody.MARS,
        "reference_point": PositionReference.SYSTEM_BARYCENTER,
        "equatorial": EquatorialCoordinate(12.0, -10.0),
        "azimuth_degrees": 180.0,
        "altitude_degrees": 30.0,
        "distance_au": 1.5,
        "observed_at_utc": datetime(2026, 12, 17, tzinfo=UTC),
    }
    values.update(overrides)
    return AstronomicalPosition(**values)  # type: ignore[arg-type]


def test_valid_position_is_accepted() -> None:
    result = _position()
    assert result.body is SolarSystemBody.MARS
    assert result.azimuth_degrees == 180.0


@pytest.mark.parametrize(
    "field,value",
    [("azimuth_degrees", 360.0), ("altitude_degrees", 91.0), ("distance_au", 0.0)],
)
def test_invalid_position_values_are_rejected(field: str, value: float) -> None:
    with pytest.raises(ValueError):
        _position(**{field: value})


def test_naive_result_timestamp_is_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        _position(observed_at_utc=datetime(2026, 12, 17))


def test_result_timestamp_is_normalized_to_utc() -> None:
    result = _position(
        observed_at_utc=datetime(2026, 12, 17, 7, tzinfo=timezone(timedelta(hours=-5)))
    )
    assert result.observed_at_utc == datetime(2026, 12, 17, 12, tzinfo=UTC)
