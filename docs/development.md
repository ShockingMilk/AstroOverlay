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

Use `main` for stable work.

Use `dev` for integration and ongoing development.

Use feature branches for substantial additions:

```text
feature/plate-solving
feature/star-catalog
feature/constellation-rendering
feature/target-acquisition
```

Merge tested work into `dev`, then promote validated milestones to `main`.

## Raspberry Pi testing

Desktop tests are not a substitute for hardware testing.

Before declaring a camera integration ready, measure:

- Frame dimensions.
- Actual frame rate.
- Processing latency.
- CPU and memory usage.
- Preview stability.
- Behavior during camera interruptions.

## Configuration

Use the example configuration as a starting point.

Never commit local calibration data, private camera settings, credentials,
or machine-specific infrastructure details.
