# AstroLab Integration

## Purpose

AstroLab is the first host application for AstroOverlay.

AstroLab retains ownership of:

- Camera initialization.
- Picamera2 lifecycle.
- Camera configuration.
- Frame acquisition.
- Preview window lifecycle.
- Display output.

AstroOverlay receives frames and returns composited frames.

## Initial frame contract

The existing AstroLab camera pipeline supplies BGR NumPy image frames.

AstroOverlay expects:

- NumPy array.
- uint8 data type.
- Shape: height x width x 3.
- BGR channel order.

The adapter optionally accepts a capture timestamp and metadata dictionary.

## Integration point

The intended integration point is between camera frame acquisition and
preview presentation.

Conceptually:

```python
frame = camera_manager.get_latest_frame()

if frame is not None:
    display_frame = astro_overlay_adapter.process_frame(frame)
    camera_preview.update(display_frame)
```

This is an architectural example, not a committed AstroLab code change.
The actual integration must match the current AstroLab method signatures.

## Ownership

AstroLab owns the original frame.

AstroOverlay treats it as read-only and returns a new composited image.

AstroOverlay must not:

- Initialize Picamera2.
- Change camera resolution.
- Change camera exposure.
- Stop or restart the camera.
- Own the Tkinter event loop.
- Directly modify AstroLab preview widgets.

## Camera metadata

Future integration may pass:

- Sensor dimensions.
- Active image crop.
- Camera rotation.
- Optical configuration.
- Focal length.
- Barlow lens configuration.
- Pixel scale or field of view, when known.

These values must be measured or confirmed, not guessed.

## Orientation

AstroLab has a validated 180-degree camera orientation in its current
hardware setup.

The integration must establish whether frames are already rotated before
AstroOverlay receives them. Rotation must be applied exactly once.

## Calibration

A manually positioned telescope has no guaranteed pointing information.

AstroOverlay must determine the actual sky orientation through plate solving
or a validated calibration process before presenting accurate celestial
markers.

## Failure behavior

If AstroOverlay is unavailable or cannot produce an overlay, AstroLab should
continue displaying the unmodified camera feed.

The camera preview must not depend on successful astronomical calculations.
