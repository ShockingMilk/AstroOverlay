import pytest

from astro_overlay.optics import CameraOptics


def create_optics(**overrides: object) -> CameraOptics:
    values: dict[str, object] = {
        "sensor_width_mm": 6.287,
        "sensor_height_mm": 4.712,
        "image_width_pixels": 4056,
        "image_height_pixels": 3040,
        "focal_length_mm": 1000.0,
    }
    values.update(overrides)
    return CameraOptics(**values)  # type: ignore[arg-type]


def test_effective_focal_length_without_barlow() -> None:
    optics = create_optics()

    assert optics.effective_focal_length_mm == 1000.0


def test_effective_focal_length_with_barlow() -> None:
    optics = create_optics(barlow_factor=2.0)

    assert optics.effective_focal_length_mm == 2000.0


def test_field_of_view_is_positive() -> None:
    optics = create_optics()

    horizontal, vertical = optics.field_of_view_degrees

    assert horizontal > 0
    assert vertical > 0
    assert horizontal > vertical


def test_barlow_reduces_field_of_view() -> None:
    standard = create_optics()
    doubled = create_optics(barlow_factor=2.0)

    assert doubled.field_of_view_horizontal_degrees < standard.field_of_view_horizontal_degrees


def test_pixel_scale_is_positive() -> None:
    optics = create_optics()

    horizontal, vertical = optics.pixel_scale_arcsec_per_pixel

    assert horizontal > 0
    assert vertical > 0


def test_quarter_turn_swaps_display_field_of_view() -> None:
    optics = create_optics(rotation_degrees=90)

    assert optics.display_field_of_view_degrees == (
        optics.field_of_view_vertical_degrees,
        optics.field_of_view_horizontal_degrees,
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"sensor_width_mm": 0},
        {"sensor_height_mm": -1},
        {"image_width_pixels": 0},
        {"image_height_pixels": -1},
        {"focal_length_mm": 0},
        {"barlow_factor": 0},
        {"rotation_degrees": 45},
    ],
)
def test_invalid_optics_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        create_optics(**overrides)
