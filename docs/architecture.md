# Architecture

## Overview

AstroOverlay is divided into a reusable core and hardware-specific
integration adapters.

The core receives camera frames and produces composited frames. It does not
own the camera, display, or operating-system lifecycle.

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
JSON Schema.

Configuration includes:

- Display behavior.
- Overlay-layer defaults.
- Camera rotation and pixel format expectations.
- Calibration configuration.

Machine-specific settings and calibration files remain local.

### Observing context

Represents:

- Observer latitude and longitude.
- Elevation.
- IANA timezone.
- Observation timestamp.

Observation timestamps must be timezone-aware. Astronomy calculations
should use UTC internally where appropriate.

### Camera optics

Represents the optical geometry required for camera projection:

- Active sensor width and height.
- Image width and height.
- Telescope or lens focal length.
- Optional Barlow magnification factor.
- Camera rotation.

The optics model provides estimated field of view and angular pixel scale.
These estimates do not establish camera pointing.

### Astronomy

Responsible for:

- Celestial coordinate models.
- Time-dependent astronomical positions.
- Coordinate transformations.
- Object visibility calculations.

### Catalogs

Responsible for:

- Stable object identifiers.
- Object names and aliases.
- Object classifications.
- Catalog coordinates and metadata.

Catalog source and licensing requirements must be reviewed before data is
bundled or redistributed.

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
images and compositing those images over the camera feed.

Rendering must not modify the source camera frame.

### Tracking and target acquisition

Responsible for maintaining a selected target and determining whether it is
within the calibrated camera field of view.

It may later provide directional guidance, but it does not initially control
telescope motors.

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
Astronomy calculations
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
- AstroLabFrameAdapter
- OverlayCompositor
- EquatorialCoordinate
- SkyObject

The next foundation layer adds:

- Configuration loading and validation.
- ObserverLocation.
- ObservationContext.
- CameraOptics.
- CalibrationSolution.
- CalibrationState.
- CalibrationStore.

## Performance considerations

The initial target is Raspberry Pi 5.

Design considerations include:

- Avoid unnecessary frame copies.
- Avoid repeated expensive astronomical calculations.
- Separate calibration frequency from rendering frequency.
- Cache catalog data.
- Keep plate solving off the critical per-frame rendering path.
- Measure actual latency and frame rate on target hardware.

## Error handling

An unavailable overlay should not interrupt camera preview.

An invalid overlay must be rejected rather than silently composited.

Invalid configuration must produce a useful error.

Calibration failure must be distinguishable from a valid alignment.

## Future integrations

AstroLab is the first integration.

Other camera providers should be able to implement the same frame and overlay
interfaces without importing AstroLab internals.

Universe Explorer may provide optional educational data through a documented
integration interface.
