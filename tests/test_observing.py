from datetime import UTC, datetime, timedelta, timezone

import pytest

from astro_overlay.observing import ObservationContext, ObserverLocation


def test_valid_observer_location() -> None:
    observer = ObserverLocation(
        latitude_degrees=37.7749,
        longitude_degrees=-122.4194,
        elevation_meters=15.0,
        timezone_name="America/Los_Angeles",
    )

    assert observer.latitude_degrees == 37.7749
    assert observer.timezone_name == "America/Los_Angeles"


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (90.1, 0.0),
        (-90.1, 0.0),
        (0.0, 180.1),
        (0.0, -180.1),
    ],
)
def test_invalid_observer_coordinates(latitude: float, longitude: float) -> None:
    with pytest.raises(ValueError):
        ObserverLocation(latitude, longitude)


def test_invalid_timezone_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown IANA timezone"):
        ObserverLocation(0.0, 0.0, timezone_name="Not/A_Timezone")


def test_observation_timestamp_must_be_aware() -> None:
    observer = ObserverLocation(0.0, 0.0)

    with pytest.raises(ValueError, match="timezone-aware"):
        ObservationContext(observer, datetime(2026, 1, 1, 12, 0))


def test_observation_timestamp_converts_to_utc() -> None:
    observer = ObserverLocation(0.0, 0.0)
    local_time = datetime(
        2026,
        1,
        1,
        12,
        0,
        tzinfo=timezone(timedelta(hours=-8)),
    )

    context = ObservationContext(observer, local_time)

    assert context.observed_at_utc == datetime(2026, 1, 1, 20, 0, tzinfo=UTC)


def test_observation_timestamp_converts_to_observer_timezone() -> None:
    observer = ObserverLocation(
        0.0,
        0.0,
        timezone_name="America/Los_Angeles",
    )
    context = ObservationContext(
        observer,
        datetime(2026, 1, 1, 20, 0, tzinfo=UTC),
    )

    assert context.observed_at_local.hour == 12
    assert context.observed_at_local.tzinfo is not None


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_observer_values_are_rejected(value: float) -> None:
    with pytest.raises(ValueError):
        ObserverLocation(value, 0.0)

    with pytest.raises(ValueError):
        ObserverLocation(0.0, value)

    with pytest.raises(ValueError):
        ObserverLocation(0.0, 0.0, elevation_meters=value)
