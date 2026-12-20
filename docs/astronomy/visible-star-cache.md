# Visible-star runtime cache

## Purpose

`VisibleStarCache` separates catalog candidate discovery from repeated
camera-field updates. It is independent of AstroLab and does not own a camera,
camera frame, calibration, or rendering surface.

The catalog remains the source of truth. The cache is a short-lived runtime
optimization layered over `SQLiteStarCatalog`.

## Runtime behavior

On initial acquisition, the cache asks the catalog for stars inside the
requested circular field plus a configurable angular margin. It retains those
candidate records in memory.

On subsequent updates it:

1. Propagates each cached candidate to the requested observation timestamp.
2. Measures great-circle separation from the current field center.
3. Returns only stars inside the requested field, ordered by separation and
   then Gaia source ID.
4. Reuses the candidate set until an invalidation condition is reached.

The catalog is queried again when:

- The cache has not yet been populated or `invalidate()` was called.
- The requested field radius changes.
- The magnitude limit changes.
- Pointing moves beyond `margin_degrees * pointing_shift_fraction` from the
  center used for the last catalog query.
- Observation time moves backwards or exceeds the configured cache age.

The `limit` argument is applied to the final visible result. It does not
truncate the retained candidate set.

## Example

```python
from datetime import UTC, datetime

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import SQLiteStarCatalog
from astro_overlay.visible_stars import VisibleStarCache

catalog = SQLiteStarCatalog(
    "~/.cache/astrooverlay/catalogs/regional-rv-v3/g18/galactic-center.sqlite"
)
visible_stars = VisibleStarCache(
    catalog,
    margin_degrees=0.25,
    max_cache_age_seconds=30.0,
)

snapshot = visible_stars.update(
    EquatorialCoordinate(17.76, -28.94),
    radius_degrees=0.5,
    observed_at=datetime.now(UTC),
    max_magnitude=18.0,
)

for item in snapshot.stars:
    print(item.star.object_id, item.coordinate, item.separation_degrees)

# For the next camera update, call update() with the latest solved center and
# timestamp. The catalog query is reused unless an invalidation condition fires.
```

## Accuracy and freshness contract

The cache does not change stellar astrometry or catalog filtering. Every returned
position is recomputed with `StellarObject.coordinates_at()` at the supplied
observation time, and every returned star is checked against the requested
field radius.

The angular margin provides pointing hysteresis. The maximum cache age bounds
how long stars not present in the candidate set can remain undiscovered. It is
not a mathematical guarantee that no fast-moving source can cross the margin
between refreshes. For a workflow that prioritizes completeness over speed,
use a shorter maximum age or call `invalidate()` after a significant change in
observing conditions.

A later optimization can add a catalog-derived motion envelope and use it to
adapt the spatial margin to the cache age. That should be measured against the
actual catalog distributions before being introduced.

## Integration boundaries

- Plate solving or validated manual calibration supplies the field center.
- Camera optics/calibration supplies the field radius or a future non-circular
  field geometry.
- AstroOverlay's catalog layer supplies Gaia records and their proper-motion
  propagation.
- A later overlay renderer consumes the immutable `VisibleStarSnapshot`.
- The cache does not claim that a catalog barycentric coordinate is already a
  topocentric apparent camera coordinate. Observer parallax, aberration, light
  deflection, refraction, and camera projection remain separate concerns.

## Threading

A `VisibleStarCache` instance is intended to be owned by one observing/update
loop. It is not currently thread-safe. If catalog lookup and rendering are
moved to separate threads, pass immutable snapshots between them or add
explicit synchronization at that integration boundary.
