import numpy as np
import pytest

from astro_overlay.rendering import OverlayCompositor


def test_fully_transparent_overlay_preserves_camera() -> None:
    camera = np.full((10, 10, 3), 100, dtype=np.uint8)
    overlay = np.zeros((10, 10, 4), dtype=np.uint8)

    result = OverlayCompositor.compose(camera, overlay)

    assert np.array_equal(result, camera)


def test_fully_opaque_overlay_replaces_camera() -> None:
    camera = np.zeros((10, 10, 3), dtype=np.uint8)
    overlay = np.zeros((10, 10, 4), dtype=np.uint8)

    overlay[:, :, 0] = 255
    overlay[:, :, 3] = 255

    result = OverlayCompositor.compose(camera, overlay)

    # RGBA red must become BGR red.
    assert np.all(result[:, :, 0] == 0)
    assert np.all(result[:, :, 1] == 0)
    assert np.all(result[:, :, 2] == 255)


def test_half_transparent_overlay_blends() -> None:
    camera = np.zeros((2, 2, 3), dtype=np.uint8)
    overlay = np.zeros((2, 2, 4), dtype=np.uint8)

    overlay[:, :, 0] = 255
    overlay[:, :, 3] = 128

    result = OverlayCompositor.compose(camera, overlay)

    assert np.all(result[:, :, 2] == 128)


def test_compositor_does_not_modify_inputs() -> None:
    camera = np.full((5, 5, 3), 50, dtype=np.uint8)
    overlay = np.full((5, 5, 4), 100, dtype=np.uint8)

    camera_before = camera.copy()
    overlay_before = overlay.copy()

    OverlayCompositor.compose(camera, overlay)

    assert np.array_equal(camera, camera_before)
    assert np.array_equal(overlay, overlay_before)


def test_dimension_mismatch_is_rejected() -> None:
    camera = np.zeros((10, 10, 3), dtype=np.uint8)
    overlay = np.zeros((5, 5, 4), dtype=np.uint8)

    with pytest.raises(ValueError):
        OverlayCompositor.compose(camera, overlay)


def test_invalid_overlay_shape_is_rejected() -> None:
    camera = np.zeros((10, 10, 3), dtype=np.uint8)
    overlay = np.zeros((10, 10, 3), dtype=np.uint8)

    with pytest.raises(ValueError):
        OverlayCompositor.compose(camera, overlay)
