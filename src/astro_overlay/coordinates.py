"""Astronomical coordinate models."""

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EquatorialCoordinate:
    """An equatorial coordinate using right ascension and declination.

    Attributes:
        right_ascension_hours: Right ascension in hours, from 0 inclusive to 24 exclusive.
        declination_degrees: Declination in degrees, from -90 through +90.
    """

    right_ascension_hours: float
    declination_degrees: float

    def __post_init__(self) -> None:
        if not math.isfinite(self.right_ascension_hours):
            raise ValueError("Right ascension must be a finite number.")

        if not math.isfinite(self.declination_degrees):
            raise ValueError("Declination must be a finite number.")

        if not 0.0 <= self.right_ascension_hours < 24.0:
            raise ValueError("Right ascension must be in the range [0, 24).")

        if not -90.0 <= self.declination_degrees <= 90.0:
            raise ValueError("Declination must be in the range [-90, 90].")
