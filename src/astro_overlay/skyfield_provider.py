"""Production Skyfield implementation of the astronomy provider interface."""

from __future__ import annotations

import importlib.metadata
from pathlib import Path

from astro_overlay.astronomy import (
    AstronomicalPosition,
    PositionReference,
    SolarSystemBody,
)
from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.ephemeris import (
    EphemerisError,
    validate_prepared_ephemeris,
)
from astro_overlay.observing import ObservationContext

# DE440s target IDs. Mars, Jupiter, and Saturn deliberately use system
# barycenters because those are the targets available in the selected kernel.
_BODY_TARGET_IDS = {
    SolarSystemBody.SUN: 10,
    SolarSystemBody.MOON: 301,
    SolarSystemBody.MERCURY: 199,
    SolarSystemBody.VENUS: 299,
    SolarSystemBody.MARS: 4,
    SolarSystemBody.JUPITER: 5,
    SolarSystemBody.SATURN: 6,
}
_BODY_REFERENCE_POINTS = {
    SolarSystemBody.MARS: PositionReference.SYSTEM_BARYCENTER,
    SolarSystemBody.JUPITER: PositionReference.SYSTEM_BARYCENTER,
    SolarSystemBody.SATURN: PositionReference.SYSTEM_BARYCENTER,
}


class SkyfieldProviderError(RuntimeError):
    """Raised when the production Skyfield provider cannot calculate a position."""


class SkyfieldAstronomyProvider:
    """Calculate topocentric apparent solar-system positions using local DE440s.

    Construction is offline-only: it validates and loads an already-prepared
    kernel. Use ``astrooverlay-prepare-ephemeris`` separately while online.
    """

    def __init__(self, cache_dir: str | Path | None = None) -> None:
        try:
            from skyfield.api import load, wgs84
        except ImportError as exc:  # pragma: no cover - dependency is declared at runtime
            raise SkyfieldProviderError("Skyfield is not installed.") from exc
        try:
            self._kernel_path, self._ephemeris = validate_prepared_ephemeris(cache_dir)
        except EphemerisError:
            raise
        except Exception as exc:
            raise SkyfieldProviderError(f"Could not initialize DE440s: {exc}") from exc
        self._timescale = load.timescale(builtin=True)
        self._wgs84 = wgs84
        self._earth = self._ephemeris[399]
        self.version = importlib.metadata.version("skyfield")

    @property
    def ephemeris_path(self) -> Path:
        """Path to the verified local DE440s file."""
        return self._kernel_path

    def calculate(
        self,
        body: SolarSystemBody,
        context: ObservationContext,
    ) -> AstronomicalPosition:
        """Return topocentric apparent equatorial and horizontal coordinates."""
        try:
            normalized_body = SolarSystemBody(body)
        except ValueError as exc:
            raise SkyfieldProviderError(f"Unsupported solar-system body: {body!r}") from exc
        target_id = _BODY_TARGET_IDS[normalized_body]
        observer = self._wgs84.latlon(
            latitude_degrees=context.observer.latitude_degrees,
            longitude_degrees=context.observer.longitude_degrees,
            elevation_m=context.observer.elevation_meters,
        )
        moment = self._timescale.from_datetime(context.observed_at_utc)
        apparent = (
            (self._earth + observer).at(moment).observe(self._ephemeris[target_id]).apparent()
        )
        right_ascension, declination, distance = apparent.radec(epoch="date")
        altitude, azimuth, _ = apparent.altaz(pressure_mbar=0.0)
        try:
            return AstronomicalPosition(
                body=normalized_body,
                reference_point=_BODY_REFERENCE_POINTS.get(
                    normalized_body, PositionReference.BODY_CENTER
                ),
                equatorial=EquatorialCoordinate(
                    right_ascension_hours=float(right_ascension.hours) % 24.0,
                    declination_degrees=float(declination.degrees),
                ),
                azimuth_degrees=float(azimuth.degrees) % 360.0,
                altitude_degrees=float(altitude.degrees),
                distance_au=float(distance.au),
                observed_at_utc=context.observed_at_utc,
            )
        except (ValueError, TypeError, OverflowError) as exc:
            raise SkyfieldProviderError(
                f"Skyfield returned an invalid position for {normalized_body.value}."
            ) from exc

    def calculate_many(
        self,
        bodies: tuple[SolarSystemBody, ...],
        context: ObservationContext,
    ) -> tuple[AstronomicalPosition, ...]:
        """Calculate a requested group of bodies for one shared observation time."""
        return tuple(self.calculate(body, context) for body in bodies)
