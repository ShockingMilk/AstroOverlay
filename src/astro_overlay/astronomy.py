"""Provider-independent astronomy interfaces and result models."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.observing import ObservationContext


class SolarSystemBody(StrEnum):
    """Solar-system bodies supported by the initial production provider."""

    SUN = "sun"
    MOON = "moon"
    MERCURY = "mercury"
    VENUS = "venus"
    MARS = "mars"
    JUPITER = "jupiter"
    SATURN = "saturn"


class PositionReference(StrEnum):
    """Physical reference point represented by a calculated position."""

    BODY_CENTER = "body_center"
    SYSTEM_BARYCENTER = "system_barycenter"


@dataclass(frozen=True, slots=True)
class AstronomicalPosition:
    """Topocentric apparent position for one body and observation time.

    Equatorial coordinates are apparent coordinates of date. Horizontal
    coordinates use azimuth clockwise from geographic north and altitude
    relative to the geometric horizon, with atmospheric refraction disabled.
    Distance is the apparent observer-to-body distance in astronomical units.
    """

    body: SolarSystemBody
    reference_point: PositionReference
    equatorial: EquatorialCoordinate
    azimuth_degrees: float
    altitude_degrees: float
    distance_au: float
    observed_at_utc: datetime

    def __post_init__(self) -> None:
        values = (self.azimuth_degrees, self.altitude_degrees, self.distance_au)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Astronomical position values must be finite.")
        if not 0.0 <= self.azimuth_degrees < 360.0:
            raise ValueError("Azimuth must be in the range [0, 360).")
        if not -90.0 <= self.altitude_degrees <= 90.0:
            raise ValueError("Altitude must be in the range [-90, 90].")
        if self.distance_au <= 0.0:
            raise ValueError("Distance must be positive.")
        if self.observed_at_utc.tzinfo is None or self.observed_at_utc.utcoffset() is None:
            raise ValueError("observed_at_utc must be timezone-aware.")
        object.__setattr__(self, "observed_at_utc", self.observed_at_utc.astimezone(UTC))


class AstronomyProvider(Protocol):
    """Interface implemented by astronomy calculation providers."""

    def calculate(
        self,
        body: SolarSystemBody,
        context: ObservationContext,
    ) -> AstronomicalPosition:
        """Calculate a body's apparent position for an observing context."""
