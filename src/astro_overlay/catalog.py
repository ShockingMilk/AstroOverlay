"""Astronomical object data models."""

from dataclasses import dataclass

from astro_overlay.coordinates import EquatorialCoordinate


@dataclass(frozen=True, slots=True)
class SkyObject:
    """A catalog-independent representation of a celestial object.

    object_id should be a stable, namespaced identifier such as "messier:m31".
    Coordinates may be absent when an object has not yet been resolved.
    """

    object_id: str
    name: str
    object_type: str
    coordinates: EquatorialCoordinate | None = None
    description: str | None = None

    def __post_init__(self) -> None:
        if not self.object_id or ":" not in self.object_id:
            raise ValueError("object_id must be a non-empty namespaced identifier.")

        namespace, identifier = self.object_id.split(":", maxsplit=1)

        if not namespace.strip() or not identifier.strip():
            raise ValueError("object_id must contain both a namespace and an identifier.")

        if not self.name.strip():
            raise ValueError("Object name cannot be empty.")

        if not self.object_type.strip():
            raise ValueError("Object type cannot be empty.")
