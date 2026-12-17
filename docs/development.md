# Development Guide

## Requirements

- Python 3.11 or newer
- Git
- pip
- A virtual environment

A Raspberry Pi is not required for ordinary development or unit testing.

## Setup

```bash
git clone https://github.com/ShockingMilk/AstroOverlay.git
cd AstroOverlay

python3 -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

On Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

## Tests

```bash
pytest
```

With coverage:

```bash
pytest --cov=astro_overlay --cov-report=term-missing
```

## Linting and formatting

```bash
ruff check .
ruff format --check .
```

Apply formatting:

```bash
ruff format .
```

## Configuration

The example configuration is located at:

```text
config/examples/settings.example.json
```

Load it with:

```python
from astro_overlay.configuration import load_settings

settings = load_settings("config/examples/settings.example.json")

print(settings.display.opacity)
print(settings.camera.rotation_degrees)
```

Configuration is validated against:

```text
config/schemas/settings.schema.json
```

A different schema path can be supplied to `load_settings()` when required.

## Observer and observation context

Observer locations use decimal degrees and meters:

```python
from datetime import UTC, datetime

from astro_overlay.observing import (
    ObservationContext,
    ObserverLocation,
)

observer = ObserverLocation(
    latitude_degrees=37.7749,
    longitude_degrees=-122.4194,
    elevation_meters=15,
    timezone_name="America/Los_Angeles",
)

observation = ObservationContext(
    observer=observer,
    observed_at=datetime.now(UTC),
)
```

Observation timestamps must be timezone-aware.

## Production astronomy and ephemeris data

Skyfield 1.55 with JPL DE440s is the selected production astronomy
configuration. Install it as part of the normal project dependencies with
the editable installation command above.

Prepare the production ephemeris explicitly while online:

```bash
astrooverlay-prepare-ephemeris
```

If the DE440s file already exists in the evaluation cache, seed the production
cache from that local file without downloading it again:

```bash
astrooverlay-prepare-ephemeris \\
    --source-file "$HOME/.cache/astrooverlay/astronomy-evaluation/de440s.bsp"
```

Verify an existing cache without network access:

```bash
astrooverlay-prepare-ephemeris --verify-only
```

The production cache is separate from the evaluation cache. Do not commit
ephemeris files or manifests to Git. Provider initialization validates local
data and never downloads or silently substitutes another ephemeris. See
[`docs/astronomy/skyfield-provider.md`](astronomy/skyfield-provider.md) for
full details and API examples.

## Camera optics

Supply measured or confirmed active sensor dimensions, image dimensions,
focal length, and optional Barlow factor:

```python
from astro_overlay.optics import CameraOptics

optics = CameraOptics(
    sensor_width_mm=6.287,
    sensor_height_mm=4.712,
    image_width_pixels=4056,
    image_height_pixels=3040,
    focal_length_mm=1000,
    barlow_factor=1.0,
    rotation_degrees=180,
)

print(optics.field_of_view_degrees)
print(optics.pixel_scale_arcsec_per_pixel)
```

The values above are illustrative. Confirm the actual active sensor area
and optical configuration before using the results for alignment.

## Calibration storage

Calibration data should be kept outside the public repository:

```python
from astro_overlay.calibration import CalibrationStore

store = CalibrationStore("local-data/calibration.json")
state = store.load()

if not state.is_usable:
    print("Camera alignment is not currently valid.")
```

The application is responsible for marking calibration stale when camera
or optical configuration changes. Never commit actual calibration files or
private observing data.

## Development conventions

- Keep hardware dependencies out of the core package.
- Use type hints for public interfaces.
- Validate external inputs.
- Avoid modifying camera frames supplied by callers.
- Add tests for new behavior.
- Keep configuration examples free of private information.
- Document hardware assumptions.
- Prefer small, independently testable components.

## Branching

Use `main` for stable work. Use `dev` for integration and ongoing development.
Use feature branches for substantial additions:

```text
feature/astronomy-engine
feature/plate-solving
feature/star-catalog
feature/constellation-rendering
feature/target-acquisition
```

Merge tested work into `dev`, then promote validated milestones to `main`.

## Raspberry Pi testing

Desktop tests are not a substitute for hardware testing. Before declaring a
camera integration ready, measure:

- Frame dimensions.
- Actual frame rate.
- Processing latency.
- CPU and memory usage.
- Preview stability.
- Behavior during camera interruptions.

The DE440s-only production provider still requires a dedicated Raspberry Pi
validation run; the earlier Pi benchmark used the full planetary-center
kernel configuration from the evaluation harness.

## Security and privacy

Never commit local calibration data, private camera settings, credentials,
or machine-specific infrastructure details.
