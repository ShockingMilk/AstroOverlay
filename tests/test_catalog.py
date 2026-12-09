import pytest

from astro_overlay.catalog import SkyObject
from astro_overlay.coordinates import EquatorialCoordinate


def test_create_sky_object() -> None:
    coordinates = EquatorialCoordinate(0.712, 41.269)

    sky_object = SkyObject(
        object_id="messier:m31",
        name="Andromeda Galaxy",
        object_type="galaxy",
        coordinates=coordinates,
    )

    assert sky_object.object_id == "messier:m31"
    assert sky_object.name == "Andromeda Galaxy"
    assert sky_object.coordinates == coordinates


def test_object_can_have_unresolved_coordinates() -> None:
    sky_object = SkyObject(
        object_id="custom:example",
        name="Example Object",
        object_type="unknown",
    )

    assert sky_object.coordinates is None


@pytest.mark.parametrize("object_id", ["", "m31", ":m31", "messier:"])
def test_invalid_object_id(object_id: str) -> None:
    with pytest.raises(ValueError):
        SkyObject(object_id, "Example", "galaxy")


def test_empty_name_is_rejected() -> None:
    with pytest.raises(ValueError):
        SkyObject("messier:m31", " ", "galaxy")


def test_empty_object_type_is_rejected() -> None:
    with pytest.raises(ValueError):
        SkyObject("messier:m31", "Andromeda Galaxy", " ")
