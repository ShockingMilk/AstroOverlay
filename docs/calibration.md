# Calibration

## Purpose

Calibration establishes the relationship between a camera image and the
celestial coordinate system.

Knowing the observer's location, observation time, focal length, and field
of view is not sufficient to determine where the camera is pointed.

A valid calibration solution is required before AstroOverlay can claim that
celestial markers are accurately aligned with the camera image.

## Calibration states

| State | Meaning | Accurate overlay permitted |
| --- | --- | --- |
| Uncalibrated | No valid solution exists | No |
| Calibrated | A valid solution has been established | Yes, subject to validation |
| Stale | A previous solution exists but needs verification | No |
| Failed | The latest calibration attempt failed | No |

A stale calibration retains its previous solution for diagnostic purposes.
It must not be treated as a valid current alignment.

## Calibration methods

### Manual calibration

A future manual workflow may allow an observer to identify known stars or
other reference points and establish camera alignment.

The workflow must account for image orientation, scale, and reference
coordinate accuracy.

### Plate solving

Plate solving will be the preferred automated approach to establish
celestial alignment.

A solver should identify stars in a camera image and determine the image's
celestial center, orientation, and scale.

The solver does not need to run on every camera frame. A successful solution
may be reused between solving attempts while the camera and telescope remain
stationary.

## Calibration persistence

CalibrationStore stores a solution in a local JSON file.

The caller is responsible for deciding when a saved solution becomes stale.

Examples include:

- Camera rotation or crop changes.
- Focal length or Barlow configuration changes.
- Camera or telescope movement.
- A change in image dimensions.
- A new observation session where pointing cannot be assumed unchanged.

Calibration files are machine-specific data and should not be committed to
the public repository.

## Accuracy

The stored pixel scale and RMS error are measurements or estimates supplied
by the calibration process.

AstroOverlay must not invent these values or imply that an optical estimate
is equivalent to a solved camera alignment.

Calibration quality must eventually be validated against known reference
objects and actual observing conditions.
