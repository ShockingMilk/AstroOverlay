"""Camera frame contracts and integration interfaces."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

BGRImage = NDArray[np.uint8]
RGBAImage = NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class CameraFrame:
    """A camera frame supplied to AstroOverlay.

    image_bgr must be an H x W x 3 uint8 NumPy array.
    The frame is treated as read-only by AstroOverlay.
    """

    image_bgr: BGRImage
    captured_at: datetime | None = None
    metadata: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        image = self.image_bgr

        if not isinstance(image, np.ndarray):
            raise TypeError("image_bgr must be a NumPy array.")

        if image.dtype != np.uint8:
            raise TypeError("image_bgr must use uint8 values.")

        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("image_bgr must have shape (height, width, 3).")

        if image.shape[0] <= 0 or image.shape[1] <= 0:
            raise ValueError("Camera frame dimensions must be positive.")


class OverlayProvider(Protocol):
    """Interface implemented by an astronomy overlay renderer."""

    def render_overlay(self, frame: CameraFrame) -> RGBAImage | None:
        """Return an RGBA overlay matching the camera frame dimensions.

        Return None when no overlay is available.
        The provider must not modify the original camera frame.
        """


class AstroLabFrameAdapter:
    """Adapt an AstroLab-style BGR frame to the AstroOverlay pipeline."""

    def __init__(self, provider: OverlayProvider) -> None:
        self.provider = provider

    def process_frame(
        self,
        image_bgr: BGRImage,
        captured_at: datetime | None = None,
        metadata: dict[str, object] | None = None,
    ) -> BGRImage:
        """Return a composited BGR frame without modifying the input."""

        from astro_overlay.rendering import OverlayCompositor

        frame = CameraFrame(
            image_bgr=image_bgr,
            captured_at=captured_at,
            metadata=metadata or {},
        )

        overlay = self.provider.render_overlay(frame)

        if overlay is None:
            return image_bgr.copy()

        return OverlayCompositor.compose(image_bgr, overlay)
