# AstroOverlay

Camera-first augmented-reality astronomy for live telescope observations.

AstroOverlay is an independent Python project that places astronomical
information over a live telescope camera feed. Its initial integration target
is AstroLab, running on a Raspberry Pi 5 with a Picamera2-compatible camera.

The project is designed to help observers locate, identify, and learn about
celestial objects while looking through an actual telescope camera.

## Project status

**Early development — astronomy-engine evaluation**

The initial application foundation and fixed-star astronomy-engine
evaluation harness are complete.

The evaluation currently compares Skyfield, Astropy, and PyEphem.
All three engines passed the initial fixed-star reference cases and
offline checks on macOS.

The expanded evaluation of solar-system objects, observer-relative
calculations, and boundary cases is the next milestone.

No production astronomy engine has been selected.

Accurate camera-to-sky alignment, plate solving, production catalogs,
and live telescope overlays remain future implementation work.

See [Project Status](docs/development/project-status.md) for current
progress and [Continuation Guide](docs/development/continuation-guide.md)
for project handoff procedures.

## Design principles

- Camera-first rather than planetarium-first.
- Independent of any one camera implementation.
- Local-first and designed for offline observing.
- Modular astronomy, calibration, catalog, and rendering components.
- Stable astronomical object identifiers.
- No modification of the original camera frame.
- Explicit calibration before claiming accurate sky alignment.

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
   +-- Astronomy calculations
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
- [Contributing](CONTRIBUTING.md)

## License

License selection is pending. Until a license is added, no additional
permission to redistribute or reuse this project should be assumed.

## Project identity

AstroOverlay is developed under the ShockingMilk project identity.
