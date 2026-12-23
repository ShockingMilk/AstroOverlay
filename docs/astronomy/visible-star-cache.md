# Visible-star runtime cache

## Purpose

`VisibleStarCache` separates catalog candidate discovery from repeated
camera-field updates. It is independent of AstroLab and does not own a camera,
camera frame, calibration, or rendering surface.

The catalog remains the source of truth. The cache is a short-lived runtime
optimization layered over `SQLiteStarCatalog`.

## Adaptive runtime behavior

The first update performs a catalog query for the requested field plus the
configured angular margin. The number of returned candidates selects one of
two strategies:

- `cached_candidates`: when the candidate count is at or below
  `max_cached_candidates`, records are retained in memory and propagated on
  each update.
- `direct_query`: when the candidate count exceeds the threshold, records are
  not retained. Each update uses a fresh exact-cone catalog query, allowing
  SQLite's spatial index to select the current field population.

The default `max_cached_candidates` is 1,500. This is an initial benchmark-
informed operating point, not a universal performance boundary. Catalog
density, field radius, storage, CPU, and cache warmth all affect the crossover.
The threshold is configurable when constructing `VisibleStarCache`.

Strategy selection is reconsidered whenever the normal refresh conditions
fire. These are:

- The cache has not yet been initialized or `invalidate()` was called.
- The requested field radius changes.
- The magnitude limit changes.
- Pointing moves beyond `margin_degrees * pointing_shift_fraction` from the
  center used for the last strategy-selection query.
- Observation time moves backwards or exceeds the configured cache age.

In direct-query mode, an exact catalog query occurs on every update, even when
`refreshed` is false. The `refreshed` flag indicates that the margin candidate
population and strategy were re-evaluated; it does not mean that a direct
per-update query was skipped.

## Snapshot diagnostics

`VisibleStarSnapshot.strategy` reports `cached_candidates` or `direct_query`.
`candidate_count` reports the count from the most recent margin query. In
direct-query mode this is a diagnostic count only; those candidate records are
not retained. `VisibleStarCache.strategy` and `candidate_count` expose the
current selection state.

The `limit` argument is applied after exact visibility filtering and sorting.
It does not truncate the margin candidate set or influence strategy selection.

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
    max_cached_candidates=1500,
)

snapshot = visible_stars.update(
    EquatorialCoordinate(17.76, -28.94),
    radius_degrees=0.5,
    observed_at=datetime.now(UTC),
    max_magnitude=18.0,
)

print("Selection strategy:", snapshot.strategy)
for item in snapshot.stars:
    print(item.star.object_id, item.coordinate, item.separation_degrees)
```

## Accuracy and freshness contract

Both strategies use the same catalog astrometry and exact current-epoch
visibility radius. Cached candidates are propagated at every update. Direct
queries delegate epoch propagation and exact cone filtering to the catalog,
then build the same `VisibleStar` records and enforce the requested radius
again.

Results are ordered by great-circle separation and then Gaia source ID. The
`limit` is applied after this ordering. The adaptive strategy does not silently
truncate candidates or weaken visibility filtering.

The angular margin provides pointing hysteresis for strategy selection. The
maximum cache age bounds how long newly entering stars can remain undiscovered
in cached mode. It is not a mathematical guarantee that no fast-moving source
can cross the margin between refreshes. For workflows prioritizing
completeness, use a shorter maximum age or call `invalidate()` after a
significant change in observing conditions.

The cache does not claim that a catalog barycentric coordinate is already a
topocentric apparent camera coordinate. Observer parallax, aberration, light
deflection, refraction, and camera projection remain separate concerns.

## Threading

A `VisibleStarCache` instance is intended to be owned by one observing/update
loop. It is not currently thread-safe. If catalog lookup and rendering are
moved to separate threads, pass immutable snapshots between them or add
explicit synchronization at that integration boundary.
