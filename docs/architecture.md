# Architecture

## Overview

AstroOverlay is divided into a reusable core and hardware-specific
integration adapters. The core receives camera frames and produces
composited frames. It does not own the camera, display, or operating-system
lifecycle.

## Component responsibilities

### Camera integration

Receives frames from the host application and provides:

- Image data.
- Pixel format.
- Capture timestamp when available.
- Camera metadata when available.

The initial frame contract uses BGR uint8 NumPy arrays.

### Configuration

Loads local application settings and validates them against the project's
JSON Schema. Configuration includes display behavior, overlay-layer defaults,
camera rotation and pixel-format expectations, and calibration configuration.

Machine-specific settings and calibration files remain local.

### Observing context

Represents observer latitude and longitude, elevation, IANA timezone, and
observation timestamp. Observation timestamps must be timezone-aware.
Astronomy calculations normalize timestamps to UTC internally.

### Camera optics

Represents the optical geometry required for camera projection:

- Active sensor width and height.
- Image width and height.
- Telescope or lens focal length.
- Optional Barlow magnification factor.
- Camera rotation.

The optics model provides estimated field of view and angular pixel scale.
These estimates do not establish camera pointing.

### Astronomy provider

Responsible for time-dependent celestial positions and the astronomy
coordinate calculations required by the application.

The initial production provider is Skyfield 1.55 using the local JPL DE440s
ephemeris. Its provider-independent contract is defined in
`astro_overlay.astronomy`; its implementation is in
`astro_overlay.skyfield_provider`.

The provider returns topocentric apparent equatorial coordinates of date,
apparent azimuth and geometric altitude, distance, and the observation time.
Atmospheric refraction is disabled. Mars, Jupiter, and Saturn use the
system-barycenter targets available in DE440s, not the physical planetary
centers. This semantic distinction is represented in the returned position.

DE440s preparation is an explicit operation. The provider validates a local
manifest, file size, SHA-256 checksum, kernel readability, and required target
IDs. Normal provider initialization is offline-only and never downloads data.
See `docs/astronomy/skyfield-provider.md` and ADR-0001.

### Catalogs

Responsible for stable object identifiers, object names and aliases,
classifications, catalog coordinates, and metadata. Catalog source and
licensing requirements must be reviewed before data is bundled or
redistributed.

### Calibration

Responsible for determining the relationship between the camera image and
the celestial coordinate system.

Potential methods:

- Plate solving from detected star fields.
- Validated manual calibration.
- Future mount telemetry integration, if available.

Calibration state must be explicit. Uncalibrated, stale, and failed states
must never be treated as valid alignment.

### Rendering

Responsible for drawing astronomical information into transparent overlay
images and compositing those images over the camera feed. Rendering must not
modify the source camera frame.

### Tracking and target acquisition

Responsible for maintaining a selected target and determining whether it is
within the calibrated camera field of view. It may later provide directional
guidance, but it does not initially control telescope motors.

## Data flow

```text
Camera source
     |
     v
CameraFrame
     |
     v
Camera optics + calibration
     |
     v
Observer + observation time
     |
     v
Astronomy provider (local DE440s)
     |
     v
Overlay provider
     |
     v
RGBA overlay
     |
     v
Overlay compositor
     |
     v
BGR output frame
```

## Current implementation

The foundation includes:

- CameraFrame
- OverlayProvider protocol
- AstroLab frame adapter
- OverlayCompositor
- EquatorialCoordinate
- SkyObject
- ObserverLocation and ObservationContext
- CameraOptics
- CalibrationSolution, CalibrationState, and CalibrationStore
- Configuration loading and validation

The production astronomy foundation adds:

- Provider-independent solar-system body and position models.
- Skyfield astronomy provider.
- Explicit DE440s preparation and offline integrity validation.
- A command-line entry point for preparing or verifying the ephemeris.

## Performance considerations

The initial target is Raspberry Pi 5.

Design considerations include:

- Avoid unnecessary frame copies.
- Avoid repeated expensive astronomical calculations.
- Construct and reuse the astronomy provider rather than loading the kernel per
  calculation.
- Separate astronomy update cadence from per-frame rendering.
- Cache catalog data.
- Keep plate solving off the critical per-frame rendering path.
- Measure actual latency and frame rate on target hardware.

## Error handling

An unavailable overlay should not interrupt camera preview. An invalid overlay
must be rejected rather than silently composited. Invalid configuration must
produce a useful error. Missing or corrupt ephemeris data must produce an
explicit error and must not trigger a runtime download. Calibration failure
must be distinguishable from a valid alignment.

## Future integrations

AstroLab is the first integration. Other camera providers should be able to
implement the same frame and overlay interfaces without importing AstroLab
internals. Universe Explorer may provide optional educational data through a
documented integration interface.
