# Contributing

Thank you for helping improve AstroOverlay.

## Development expectations

- Keep changes focused and testable.
- Preserve the separation between AstroOverlay and host camera applications.
- Avoid hardware-specific dependencies in the core package.
- Document new configuration options.
- Include tests for new functionality.
- Do not commit credentials or private infrastructure information.

## Before submitting changes

Run:

```bash
ruff check .
ruff format --check .
pytest
```

## Pull requests

Pull requests should explain:

- What changed.
- Why the change is needed.
- How it was tested.
- Whether hardware testing was performed.
- Any new dependencies or configuration requirements.

Do not describe untested hardware behavior as verified.

## Scientific accuracy

Astronomical calculations and coordinate transformations should include
references or explanations sufficient for review.

Calibration and object identification must distinguish between confirmed
results, estimates, and unverified assumptions.

## Project scope

AstroOverlay is intended to remain a reusable camera-first astronomy
application. Integrations should use documented interfaces rather than
coupling the core to a particular host application.
