# Production astronomy provider

## Selected implementation

AstroOverlay's initial production astronomy provider is Skyfield 1.55 using
JPL DE440s. The architecture decision and evaluation evidence are recorded in
[ADR-0001](../architecture/decisions/0001-skyfield-and-de440s.md).

The provider is implemented in:

- `astro_overlay.astronomy`: provider-independent body identifiers, result
  model, and protocol.
- `astro_overlay.ephemeris`: explicit DE440s preparation, manifest creation,
  checksum verification, and offline loading.
- `astro_overlay.skyfield_provider`: Skyfield implementation.

The provider does not import AstroLab, camera adapters, rendering, or
calibration modules.

## Supported bodies and target semantics

| Body | DE440s target | Semantics |
| --- | ---: | --- |
| Sun | 10 | Sun center |
| Moon | 301 | Moon center |
| Mercury | 199 | Mercury center |
| Venus | 299 | Venus center |
| Mars | 4 | Mars-system barycenter |
| Jupiter | 5 | Jupiter-system barycenter |
| Saturn | 6 | Saturn-system barycenter |

Mars, Jupiter, and Saturn are system barycenters, not their physical centers.
This is an intentional tradeoff supported by the tested kernel comparison.
The supplementary planetary-center kernels remain part of the development
evaluation harness, not the production cache.

## Prepare data explicitly

Install the project and its runtime dependencies:

```bash
python -m pip install -e ".[dev]"
```

While connected to the internet, prepare the kernel:

```bash
astrooverlay-prepare-ephemeris
```

The default cache directory is:

- macOS/Linux: `~/.cache/astrooverlay/ephemeris/`
- Windows: `%LOCALAPPDATA%/AstroOverlay/ephemeris/`

The cache contains:

```text
de440s.bsp
de440s-manifest.json
```

If DE440s is already present in the evaluation cache, seed the production
cache from that local file without downloading it again:

```bash
astrooverlay-prepare-ephemeris \
    --source-file "$HOME/.cache/astrooverlay/astronomy-evaluation/de440s.bsp"
```

To use a different destination:

```bash
astrooverlay-prepare-ephemeris --cache-dir /path/to/astrooverlay/ephemeris
```

To explicitly refresh an existing cache:

```bash
astrooverlay-prepare-ephemeris --overwrite
```

To verify the existing cache without network access:

```bash
astrooverlay-prepare-ephemeris --verify-only
```

The manifest records the source URL, file size, SHA-256 digest, preparation
time, required target IDs, and the barycenter semantics. SHA-256 detects local
file changes; it is not a digital signature and does not independently
authenticate the download source.

Do not commit the kernel or manifest to Git. The data is prepared once and
then reused offline. Normal provider initialization never attempts a
network request or silently downloads a missing file.

## Use the provider

```python
from datetime import UTC, datetime

from astro_overlay.astronomy import SolarSystemBody
from astro_overlay.observing import ObservationContext, ObserverLocation
from astro_overlay.skyfield_provider import SkyfieldAstronomyProvider

context = ObservationContext(
    observer=ObserverLocation(
        latitude_degrees=39.0438,
        longitude_degrees=-77.4874,
        elevation_meters=90.0,
        timezone_name="America/New_York",
    ),
    observed_at=datetime.now(UTC),
)

provider = SkyfieldAstronomyProvider()
position = provider.calculate(SolarSystemBody.MARS, context)

print(position.equatorial)
print(position.azimuth_degrees, position.altitude_degrees)
```

The example's observer values are illustrative only; applications must use
the configured observing location and an actual timezone-aware timestamp.

`AstronomicalPosition` contains:

- Topocentric apparent equatorial coordinates of date.
- Topocentric apparent azimuth and geometric altitude.
- Apparent observer-to-body distance in astronomical units.
- The observation timestamp normalized to UTC.
- The physical reference point (`body_center` or `system_barycenter`) so
  downstream code cannot silently confuse the outer-planet barycenters with
  physical planetary centers.

Azimuth is clockwise from geographic north. Atmospheric refraction is
disabled. Altitude is relative to the local geometric horizon; it does not
account for terrain, buildings, daylight, clouds, or practical observing
conditions.

## Runtime behavior and performance boundary

Construct the provider once and reuse it; do not load the ephemeris for every
camera frame. Astronomy calculations should run on a controlled update cadence
separate from frame compositing. The camera/rendering pipeline should consume
recent calculated positions rather than recalculating all bodies per frame.

The provider calculates positions only. It does not establish where the
camera is pointed and must not be used to claim camera-to-sky alignment before
calibration or plate solving has been validated.

## Offline and failure behavior

Provider initialization validates the local manifest, file size, SHA-256
checksum, kernel readability, and required target IDs. Missing or invalid data
raises an explicit error. It never falls back to a network download, a
built-in approximate ephemeris, or another astronomy engine.

The DE440s-only production provider has not yet been physically validated on
the Raspberry Pi 5. That hardware checkpoint remains open.
