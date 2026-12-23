"""Cached visible-star selection for repeated camera-field updates.

This module is camera-independent. It keeps catalog membership work out of the
per-frame path while propagating cached stars to each requested observation
time and filtering them against the current field of view.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import StellarObject, utc_to_tcb_jyear


class StarCatalog(Protocol):
    """Minimal catalog interface required by :class:`VisibleStarCache`."""

    def query_cone(
        self,
        center: EquatorialCoordinate,
        radius_degrees: float,
        *,
        observed_at: datetime | None = None,
        max_magnitude: float | None = None,
        limit: int | None = None,
    ) -> list[StellarObject]:
        """Return stars within a cone, optionally propagated to an epoch."""


@dataclass(frozen=True, slots=True)
class VisibleStar:
    """A star and its propagated position relative to the requested camera field."""

    star: StellarObject
    coordinate: EquatorialCoordinate
    separation_degrees: float


@dataclass(frozen=True, slots=True)
class VisibleStarSnapshot:
    """Immutable result of one visible-star cache update."""

    center: EquatorialCoordinate
    radius_degrees: float
    observed_at: datetime
    stars: tuple[VisibleStar, ...]
    refreshed: bool
    candidate_count: int


class VisibleStarCache:
    """Cache catalog candidates and cheaply update their visible positions.

    The initial catalog query includes a spatial margin around the requested
    field. Small pointing changes can therefore reuse the candidate set.
    Candidate positions are propagated on every ``update()`` call, but the
    SQLite catalog is queried again only when the cache is first populated,
    the pointing moves beyond its hysteresis threshold, the field parameters
    change, or the observation-time age exceeds ``max_cache_age_seconds``.

    The margin is a deliberate hysteresis buffer, not a claim that stars can
    never cross it. The maximum cache age bounds how long newly entering stars
    can remain undiscovered. Applications requiring strict per-frame
    completeness should use a shorter age or explicitly call ``invalidate()``.
    """

    def __init__(
        self,
        catalog: StarCatalog,
        *,
        margin_degrees: float = 0.25,
        max_cache_age_seconds: float = 30.0,
        pointing_shift_fraction: float = 0.5,
    ) -> None:
        if not math.isfinite(margin_degrees) or margin_degrees < 0:
            raise ValueError("margin_degrees must be finite and non-negative.")
        if not math.isfinite(max_cache_age_seconds) or max_cache_age_seconds < 0:
            raise ValueError("max_cache_age_seconds must be finite and non-negative.")
        if not math.isfinite(pointing_shift_fraction) or not 0 < pointing_shift_fraction <= 1:
            raise ValueError("pointing_shift_fraction must be in (0, 1].")

        self._catalog = catalog
        self.margin_degrees = margin_degrees
        self.max_cache_age_seconds = max_cache_age_seconds
        self.pointing_shift_fraction = pointing_shift_fraction
        self._candidates: tuple[StellarObject, ...] = ()
        self._refresh_center: EquatorialCoordinate | None = None
        self._refresh_radius_degrees: float | None = None
        self._refresh_magnitude: float | None = None
        self._refresh_time: datetime | None = None
        self._refresh_count = 0

    @property
    def refresh_count(self) -> int:
        """Number of successful catalog candidate queries performed."""
        return self._refresh_count

    @property
    def candidate_count(self) -> int:
        """Number of catalog records currently held in the candidate cache."""
        return len(self._candidates)

    @property
    def last_refresh_at(self) -> datetime | None:
        """Observation timestamp used for the most recent successful refresh."""
        return self._refresh_time

    def invalidate(self) -> None:
        """Force a catalog refresh on the next update."""
        self._candidates = ()
        self._refresh_center = None
        self._refresh_radius_degrees = None
        self._refresh_magnitude = None
        self._refresh_time = None

    def update(
        self,
        center: EquatorialCoordinate,
        radius_degrees: float,
        observed_at: datetime,
        *,
        max_magnitude: float | None = None,
        limit: int | None = None,
    ) -> VisibleStarSnapshot:
        """Return visible stars at ``observed_at``, refreshing candidates as needed.

        ``radius_degrees`` is the angular radius of the camera field (or the
        caller's chosen circular approximation). ``limit`` is applied after
        exact current-epoch visibility filtering and does not truncate the
        reusable candidate cache.
        """
        self._validate_request(radius_degrees, observed_at, max_magnitude, limit)
        observation_epoch_jyear = utc_to_tcb_jyear(observed_at)
        refreshed = self._needs_refresh(center, radius_degrees, observed_at, max_magnitude)

        if refreshed:
            query_radius = min(180.0, radius_degrees + self.margin_degrees)
            # Build into a temporary value so a failed query does not destroy
            # the last known-good candidate set.
            candidates: Sequence[StellarObject] = self._catalog.query_cone(
                center,
                query_radius,
                observed_at=observed_at,
                max_magnitude=max_magnitude,
                limit=None,
            )
            self._candidates = tuple(candidates)
            self._refresh_center = center
            self._refresh_radius_degrees = radius_degrees
            self._refresh_magnitude = max_magnitude
            self._refresh_time = observed_at
            self._refresh_count += 1

        visible: list[VisibleStar] = []
        for star in self._candidates:
            coordinate = star.coordinates_at_tcb_jyear(observation_epoch_jyear)
            separation = angular_separation_degrees(center, coordinate)
            if separation <= radius_degrees:
                visible.append(VisibleStar(star, coordinate, separation))

        visible.sort(key=lambda item: (item.separation_degrees, item.star.source_id))
        if limit is not None:
            visible = visible[:limit]

        return VisibleStarSnapshot(
            center=center,
            radius_degrees=radius_degrees,
            observed_at=observed_at,
            stars=tuple(visible),
            refreshed=refreshed,
            candidate_count=len(self._candidates),
        )

    def _needs_refresh(
        self,
        center: EquatorialCoordinate,
        radius_degrees: float,
        observed_at: datetime,
        max_magnitude: float | None,
    ) -> bool:
        if (
            self._refresh_center is None
            or self._refresh_radius_degrees is None
            or self._refresh_time is None
        ):
            return True
        if radius_degrees != self._refresh_radius_degrees:
            return True
        if max_magnitude != self._refresh_magnitude:
            return True

        pointing_shift = angular_separation_degrees(self._refresh_center, center)
        shift_threshold = self.margin_degrees * self.pointing_shift_fraction
        if pointing_shift > shift_threshold:
            return True

        age_seconds = (observed_at - self._refresh_time).total_seconds()
        if age_seconds < 0 or age_seconds > self.max_cache_age_seconds:
            return True
        return False

    @staticmethod
    def _validate_request(
        radius_degrees: float,
        observed_at: datetime,
        max_magnitude: float | None,
        limit: int | None,
    ) -> None:
        if not math.isfinite(radius_degrees) or not 0 < radius_degrees <= 180:
            raise ValueError("radius_degrees must be finite and in (0, 180].")
        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware.")
        if max_magnitude is not None and not math.isfinite(max_magnitude):
            raise ValueError("max_magnitude must be finite when supplied.")
        if limit is not None and limit <= 0:
            raise ValueError("limit must be positive when supplied.")


def angular_separation_degrees(
    first: EquatorialCoordinate,
    second: EquatorialCoordinate,
) -> float:
    """Return stable great-circle separation in degrees."""
    ra1 = math.radians(first.right_ascension_hours * 15.0)
    dec1 = math.radians(first.declination_degrees)
    ra2 = math.radians(second.right_ascension_hours * 15.0)
    dec2 = math.radians(second.declination_degrees)

    first_vector = (
        math.cos(dec1) * math.cos(ra1),
        math.cos(dec1) * math.sin(ra1),
        math.sin(dec1),
    )
    second_vector = (
        math.cos(dec2) * math.cos(ra2),
        math.cos(dec2) * math.sin(ra2),
        math.sin(dec2),
    )
    dot = sum(a * b for a, b in zip(first_vector, second_vector, strict=True))
    cross_x = first_vector[1] * second_vector[2] - first_vector[2] * second_vector[1]
    cross_y = first_vector[2] * second_vector[0] - first_vector[0] * second_vector[2]
    cross_z = first_vector[0] * second_vector[1] - first_vector[1] * second_vector[0]
    cross = math.sqrt(cross_x * cross_x + cross_y * cross_y + cross_z * cross_z)
    return math.degrees(math.atan2(cross, max(-1.0, min(1.0, dot))))
