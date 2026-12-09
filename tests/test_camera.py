from datetime import UTC, datetime

import numpy as np
import pytest

from astro_overlay.camera import AstroLabFrameAdapter, CameraFrame


class EmptyOverlayProvider:
    def render_overlay(self, frame: CameraFrame) -> None:
        return None


def test_valid_camera_frame() -> None:
    image = np.zeros((480, 640, 3), dtype=np.uint8)

    frame = CameraFrame(
        image_bgr=image,
        captured_at=datetime.now(UTC),
        metadata={"camera": "test"},
    )

    assert frame.image_bgr.shape == (480, 640, 3)
    assert frame.metadata["camera"] == "test"


def test_invalid_camera_frame_dimensions() -> None:
    image = np.zeros((480, 640), dtype=np.uint8)

    with pytest.raises(ValueError):
        CameraFrame(image)


def test_invalid_camera_frame_dtype() -> None:
    image = np.zeros((480, 640, 3), dtype=np.float32)

    with pytest.raises(TypeError):
        CameraFrame(image)


def test_adapter_without_overlay_returns_copy() -> None:
    image = np.zeros((20, 30, 3), dtype=np.uint8)
    adapter = AstroLabFrameAdapter(EmptyOverlayProvider())

    result = adapter.process_frame(image)

    assert np.array_equal(result, image)
    assert result is not image
