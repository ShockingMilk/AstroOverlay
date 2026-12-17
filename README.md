# AstroOverlay

Camera-first augmented-reality astronomy for live telescope observations.

AstroOverlay is an independent Python project that places astronomical
information over a live telescope camera feed. Its initial integration target
is AstroLab, running on a Raspberry Pi 5 with a Picamera2-compatible camera.

The project is designed to help observers locate, identify, and learn about
celestial objects while looking through an actual telescope camera.

## Project status

**Early development — production astronomy foundation in progress**

The initial application foundation and astronomy-engine evaluation are
complete. Skyfield 1.55 with the JPL DE440s ephemeris has been selected as the
initial production astronomy engine. The production provider and explicit
local ephemeris workflow are being introduced in the current milestone.

The production configuration uses DE440s system barycenters for Mars, Jupiter,
and Saturn. It does not download ephemeris data during normal application
startup or observing. Raspberry Pi validation of the exact DE440s-only
production configuration remains deferred until the hardware is available.

Accurate camera-to-sky alignment, plate solving, production star catalogs,
and live telescope overlays remain future implementation work.

See [Project Status](docs/development/project-status.md) for current progress,
the [Continuation Guide](docs/development/continuation-guide.md) for project
handoff procedures, and the [Astronomy Provider Guide](docs/astronomy/skyfield-provider.md)
for production ephemeris setup and use.

## Design principles

- Camera-first rather than planetarium-first.
- Independent of any one camera implementation.
- Local-first and designed for offline observing.
- Modular astronomy, calibration, catalog, and rendering components.
- Stable astronomical object identifiers.
- No modification of the original camera frame.
- Explicit calibration before claiming accurate sky alignment.
- Explicit ephemeris preparation; no silent runtime downloads.

## Initial target environment

- Raspberry Pi 5
- AstroLab camera integration
- Sony IMX477 camera (initial hardware target)
- Python 3.11 or newer
- Linux

Development and automated tests should also work on ordinary desktop systems.

## Installation

Clone the repository and create a virtual environment:

```bash
git clone https://github.com/ShockingMilk/AstroOverlay.git
cd AstroOverlay

python3 -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell, activate with:

```powershell
.venv\Scripts\Activate.ps1
```

Install the development environment:

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Prepare the JPL DE440s data while online:

```bash
astrooverlay-prepare-ephemeris
```

Normal application use reads the prepared local kernel and works offline.
See the [Astronomy Provider Guide](docs/astronomy/skyfield-provider.md) for
cache location, verification, and API details.

## Run tests

```bash
pytest
```

## Run quality checks

```bash
ruff check .
ruff format --check .
```

## Architecture

AstroOverlay separates the camera integration from astronomy processing.

```text
AstroLab
   |
   | BGR camera frames
   v
AstroLab Integration Adapter
   |
   v
AstroOverlay Core
   |
   +-- Astronomy provider (Skyfield / local DE440s)
   +-- Object catalogs
   +-- Coordinate transformations
   +-- Calibration and plate solving
   +-- Overlay rendering
   |
   v
Composited BGR frame
   |
   v
AstroLab display
```

AstroOverlay does not own or initialize the camera. AstroLab remains
responsible for camera lifecycle, acquisition, and display.

## Calibration

The telescope is manually positioned. Unless mount telemetry is available,
the application cannot assume it knows where the telescope is pointing.

Accurate overlays therefore require a reliable alignment process, such as
astronomical plate solving or a validated manual calibration procedure.

Until alignment is available, calculated celestial positions must not be
presented as accurately aligned camera markers.

## Documentation

- [Vision and scope](docs/vision-and-scope.md)
- [Architecture](docs/architecture.md)
- [Development guide](docs/development.md)
- [AstroLab integration](docs/integration-astrolab.md)
- [Project roadmap](docs/project-roadmap.md)
- [Production astronomy provider](docs/astronomy/skyfield-provider.md)
- [Architecture decisions](docs/architecture/decisions/README.md)
- [Contributing](CONTRIBUTING.md)

## License

License selection is pending. Until a license is added, no additional
permission to redistribute or reuse this project should be assumed.

## Project identity

AstroOverlay is developed under the ShockingMilk project identity.
