"""Adaptive visible-star selection for repeated camera-field updates.

This module is camera-independent. It retains a reusable candidate set for
sparse and moderately dense fields, and switches to direct spatially indexed
catalog queries when the candidate set is too large to process efficiently.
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
    strategy: str = "cached_candidates"


class VisibleStarCache:
    """Adaptively select cached candidates or direct catalog cone queries.

    A margin query establishes the candidate population and strategy. When
    that population is no larger than ``max_cached_candidates``, records are
    retained and propagated between updates. Larger populations use a fresh
    exact-cone catalog query on every update, allowing the catalog's spatial
    index to do the candidate selection instead of scanning a large Python
    collection.

    Strategy selection is reconsidered whenever the ordinary cache refresh
    conditions fire. The direct-query strategy still performs exact visibility
    filtering in the catalog and returns the same ordering and limit semantics.
    """

    CACHED_STRATEGY = "cached_candidates"
    DIRECT_STRATEGY = "direct_query"

    def __init__(
        self,
        catalog: StarCatalog,
        *,
        margin_degrees: float = 0.25,
        max_cache_age_seconds: float = 30.0,
        pointing_shift_fraction: float = 0.5,
        max_cached_candidates: int = 1500,
    ) -> None:
        if not math.isfinite(margin_degrees) or margin_degrees < 0:
            raise ValueError("margin_degrees must be finite and non-negative.")
        if not math.isfinite(max_cache_age_seconds) or max_cache_age_seconds < 0:
            raise ValueError("max_cache_age_seconds must be finite and non-negative.")
        if not math.isfinite(pointing_shift_fraction) or not 0 < pointing_shift_fraction <= 1:
            raise ValueError("pointing_shift_fraction must be in (0, 1].")
        if (
            isinstance(max_cached_candidates, bool)
            or not isinstance(max_cached_candidates, int)
            or max_cached_candidates < 0
        ):
            raise ValueError("max_cached_candidates must be a non-negative integer.")

        self._catalog = catalog
        self.margin_degrees = margin_degrees
        self.max_cache_age_seconds = max_cache_age_seconds
        self.pointing_shift_fraction = pointing_shift_fraction
        self.max_cached_candidates = max_cached_candidates
        self._candidates: tuple[StellarObject, ...] = ()
        self._candidate_count = 0
        self._strategy: str | None = None
        self._refresh_center: EquatorialCoordinate | None = None
        self._refresh_radius_degrees: float | None = None
        self._refresh_magnitude: float | None = None
        self._refresh_time: datetime | None = None
        self._refresh_count = 0

    @property
    def refresh_count(self) -> int:
        """Number of successful strategy-selection candidate queries."""
        return self._refresh_count

    @property
    def candidate_count(self) -> int:
        """Number of records found by the latest strategy-selection query.

        In direct-query mode these records are counted but not retained.
        """
        return self._candidate_count

    @property
    def strategy(self) -> str | None:
        """Current strategy, or ``None`` before the first successful update."""
        return self._strategy

    @property
    def last_refresh_at(self) -> datetime | None:
        """Observation timestamp used for the most recent strategy selection."""
        return self._refresh_time

    def invalidate(self) -> None:
        """Force strategy selection and candidate discovery on the next update."""
        self._candidates = ()
        self._candidate_count = 0
        self._strategy = None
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
        """Return visible stars at ``observed_at``, selecting a suitable strategy.

        ``limit`` is applied after exact current-epoch visibility filtering. It
        never truncates the reusable candidate set or changes strategy choice.
        """
        self._validate_request(radius_degrees, observed_at, max_magnitude, limit)
        observation_epoch_jyear = utc_to_tcb_jyear(observed_at)
        refreshed = self._needs_refresh(
            center,
            radius_degrees,
            observed_at,
            max_magnitude,
        )

        if refreshed:
            query_radius = min(180.0, radius_degrees + self.margin_degrees)
            candidates: Sequence[StellarObject] = self._catalog.query_cone(
                center,
                query_radius,
                observed_at=observed_at,
                max_magnitude=max_magnitude,
                limit=None,
            )
            candidate_count = len(candidates)
            strategy = (
                self.CACHED_STRATEGY
                if candidate_count <= self.max_cached_candidates
                else self.DIRECT_STRATEGY
            )

            if strategy == self.CACHED_STRATEGY:
                visible = self._visible_from_candidates(
                    candidates,
                    center,
                    radius_degrees,
                    observation_epoch_jyear,
                    limit,
                )
            else:
                # Do not commit the new strategy until the exact query succeeds.
                # A failure therefore leaves the last known-good state intact.
                visible = self._visible_from_direct_query(
                    center,
                    radius_degrees,
                    observed_at,
                    observation_epoch_jyear,
                    max_magnitude,
                    limit,
                )

            self._candidates = tuple(candidates) if strategy == self.CACHED_STRATEGY else ()
            self._candidate_count = candidate_count
            self._strategy = strategy
            self._refresh_center = center
            self._refresh_radius_degrees = radius_degrees
            self._refresh_magnitude = max_magnitude
            self._refresh_time = observed_at
            self._refresh_count += 1
        elif self._strategy == self.DIRECT_STRATEGY:
            visible = self._visible_from_direct_query(
                center,
                radius_degrees,
                observed_at,
                observation_epoch_jyear,
                max_magnitude,
                limit,
            )
        else:
            visible = self._visible_from_candidates(
                self._candidates,
                center,
                radius_degrees,
                observation_epoch_jyear,
                limit,
            )

        return VisibleStarSnapshot(
            center=center,
            radius_degrees=radius_degrees,
            observed_at=observed_at,
            stars=tuple(visible),
            refreshed=refreshed,
            candidate_count=self._candidate_count,
            strategy=self._strategy or self.CACHED_STRATEGY,
        )

    def _visible_from_candidates(
        self,
        candidates: Sequence[StellarObject],
        center: EquatorialCoordinate,
        radius_degrees: float,
        observation_epoch_jyear: float,
        limit: int | None,
    ) -> list[VisibleStar]:
        visible: list[VisibleStar] = []
        for star in candidates:
            coordinate = star.coordinates_at_tcb_jyear(observation_epoch_jyear)
            separation = angular_separation_degrees(center, coordinate)
            if separation <= radius_degrees:
                visible.append(VisibleStar(star, coordinate, separation))

        visible.sort(key=lambda item: (item.separation_degrees, item.star.source_id))
        return visible if limit is None else visible[:limit]

    def _visible_from_direct_query(
        self,
        center: EquatorialCoordinate,
        radius_degrees: float,
        observed_at: datetime,
        observation_epoch_jyear: float,
        max_magnitude: float | None,
        limit: int | None,
    ) -> list[VisibleStar]:
        stars = self._catalog.query_cone(
            center,
            radius_degrees,
            observed_at=observed_at,
            max_magnitude=max_magnitude,
            limit=None,
        )
        visible = []
        for star in stars:
            coordinate = star.coordinates_at_tcb_jyear(observation_epoch_jyear)
            separation = angular_separation_degrees(center, coordinate)
            # The catalog query is the exact-cone authority. Retain this guard
            # so other StarCatalog implementations cannot leak outside sources.
            if separation <= radius_degrees:
                visible.append(VisibleStar(star, coordinate, separation))

        visible.sort(key=lambda item: (item.separation_degrees, item.star.source_id))
        return visible if limit is None else visible[:limit]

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
            or self._strategy is None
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
        return age_seconds < 0 or age_seconds > self.max_cache_age_seconds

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
