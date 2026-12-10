"""Camera optics and field-of-view calculations."""

import math
from dataclasses import dataclass

ARCSECONDS_PER_DEGREE = 3600.0
ARCSECONDS_PER_RADIAN = 206264.80624709636


@dataclass(frozen=True, slots=True)
class CameraOptics:
    """Optical and sensor geometry for a camera configuration.

    Sensor dimensions describe the active physical sensor area represented
    by the supplied image dimensions. They should be adjusted when the
    camera uses a sensor crop.

    Focal length and sensor dimensions use millimeters.
    """

    sensor_width_mm: float
    sensor_height_mm: float
    image_width_pixels: int
    image_height_pixels: int
    focal_length_mm: float
    barlow_factor: float = 1.0
    rotation_degrees: int = 0

    def __post_init__(self) -> None:
        numeric_values = (
            self.sensor_width_mm,
            self.sensor_height_mm,
            self.focal_length_mm,
            self.barlow_factor,
        )

        if not all(math.isfinite(value) for value in numeric_values):
            raise ValueError("Optics dimensions and factors must be finite numbers.")

        if self.sensor_width_mm <= 0 or self.sensor_height_mm <= 0:
            raise ValueError("Sensor dimensions must be positive.")

        if self.image_width_pixels <= 0 or self.image_height_pixels <= 0:
            raise ValueError("Image dimensions must be positive.")

        if self.focal_length_mm <= 0:
            raise ValueError("Focal length must be positive.")

        if self.barlow_factor <= 0:
            raise ValueError("Barlow factor must be positive.")

        if self.rotation_degrees not in (0, 90, 180, 270):
            raise ValueError("Rotation must be 0, 90, 180, or 270 degrees.")

    @property
    def effective_focal_length_mm(self) -> float:
        """Return focal length multiplied by the Barlow factor."""
        return self.focal_length_mm * self.barlow_factor

    @staticmethod
    def _field_of_view(sensor_dimension_mm: float, focal_length_mm: float) -> float:
        return math.degrees(2.0 * math.atan(sensor_dimension_mm / (2.0 * focal_length_mm)))

    @property
    def field_of_view_horizontal_degrees(self) -> float:
        """Field of view along the sensor's horizontal axis."""
        return self._field_of_view(
            self.sensor_width_mm,
            self.effective_focal_length_mm,
        )

    @property
    def field_of_view_vertical_degrees(self) -> float:
        """Field of view along the sensor's vertical axis."""
        return self._field_of_view(
            self.sensor_height_mm,
            self.effective_focal_length_mm,
        )

    @property
    def field_of_view_degrees(self) -> tuple[float, float]:
        """Return unrotated horizontal and vertical field of view."""
        return (
            self.field_of_view_horizontal_degrees,
            self.field_of_view_vertical_degrees,
        )

    @property
    def display_field_of_view_degrees(self) -> tuple[float, float]:
        """Return field of view after accounting for quarter-turn rotation."""
        if self.rotation_degrees in (90, 270):
            return (
                self.field_of_view_vertical_degrees,
                self.field_of_view_horizontal_degrees,
            )

        return self.field_of_view_degrees

    @property
    def pixel_scale_horizontal_arcsec(self) -> float:
        """Approximate angular scale per horizontal image pixel."""
        return (
            self.field_of_view_horizontal_degrees * ARCSECONDS_PER_DEGREE / self.image_width_pixels
        )

    @property
    def pixel_scale_vertical_arcsec(self) -> float:
        """Approximate angular scale per vertical image pixel."""
        return (
            self.field_of_view_vertical_degrees * ARCSECONDS_PER_DEGREE / self.image_height_pixels
        )

    @property
    def pixel_scale_arcsec_per_pixel(self) -> tuple[float, float]:
        """Return horizontal and vertical angular pixel scales."""
        return (
            self.pixel_scale_horizontal_arcsec,
            self.pixel_scale_vertical_arcsec,
        )
