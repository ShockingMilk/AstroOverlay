"""Observer location and observation context models."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True, slots=True)
class ObserverLocation:
    """Geographic location of the observer."""

    latitude_degrees: float
    longitude_degrees: float
    elevation_meters: float = 0.0
    timezone_name: str = "UTC"

    def __post_init__(self) -> None:
        coordinates = (
            self.latitude_degrees,
            self.longitude_degrees,
            self.elevation_meters,
        )

        if not all(math.isfinite(value) for value in coordinates):
            raise ValueError("Observer location values must be finite numbers.")

        if not -90.0 <= self.latitude_degrees <= 90.0:
            raise ValueError("Latitude must be in the range [-90, 90].")

        if not -180.0 <= self.longitude_degrees <= 180.0:
            raise ValueError("Longitude must be in the range [-180, 180].")

        if not -500.0 <= self.elevation_meters <= 10000.0:
            raise ValueError("Elevation must be in the range [-500, 10000] meters.")

        if not self.timezone_name.strip():
            raise ValueError("Timezone name cannot be empty.")

        try:
            ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown IANA timezone: {self.timezone_name}") from exc


@dataclass(frozen=True, slots=True)
class ObservationContext:
    """The observer and timestamp associated with an observation."""

    observer: ObserverLocation
    observed_at: datetime

    def __post_init__(self) -> None:
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware.")

    @property
    def observed_at_utc(self) -> datetime:
        """Return the observation timestamp normalized to UTC."""
        return self.observed_at.astimezone(UTC)

    @property
    def observed_at_local(self) -> datetime:
        """Return the observation timestamp in the observer's timezone."""
        return self.observed_at.astimezone(ZoneInfo(self.observer.timezone_name))
