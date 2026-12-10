import pytest

from astro_overlay.coordinates import EquatorialCoordinate


def test_valid_equatorial_coordinate() -> None:
    coordinate = EquatorialCoordinate(
        right_ascension_hours=12.5,
        declination_degrees=-30.0,
    )

    assert coordinate.right_ascension_hours == 12.5
    assert coordinate.declination_degrees == -30.0


@pytest.mark.parametrize("ra", [-0.1, 24.0, 25.0])
def test_invalid_right_ascension(ra: float) -> None:
    with pytest.raises(ValueError):
        EquatorialCoordinate(ra, 0.0)


@pytest.mark.parametrize("dec", [-90.1, 90.1])
def test_invalid_declination(dec: float) -> None:
    with pytest.raises(ValueError):
        EquatorialCoordinate(12.0, dec)


def test_coordinate_boundaries_are_valid() -> None:
    EquatorialCoordinate(0.0, -90.0)
    EquatorialCoordinate(23.999, 90.0)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_coordinates_are_rejected(value: float) -> None:
    with pytest.raises(ValueError):
        EquatorialCoordinate(value, 0.0)

    with pytest.raises(ValueError):
        EquatorialCoordinate(0.0, value)
