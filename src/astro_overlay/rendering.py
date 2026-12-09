"""Image compositing for astronomy overlays."""

import numpy as np

from astro_overlay.camera import BGRImage, RGBAImage


class OverlayCompositor:
    """Composite an RGBA overlay over a BGR camera image."""

    @staticmethod
    def compose(camera_bgr: BGRImage, overlay_rgba: RGBAImage) -> BGRImage:
        """Return a new BGR image with the RGBA overlay composited.

        Neither input array is modified.
        """

        if not isinstance(camera_bgr, np.ndarray):
            raise TypeError("camera_bgr must be a NumPy array.")

        if not isinstance(overlay_rgba, np.ndarray):
            raise TypeError("overlay_rgba must be a NumPy array.")

        if camera_bgr.dtype != np.uint8:
            raise TypeError("camera_bgr must use uint8 values.")

        if overlay_rgba.dtype != np.uint8:
            raise TypeError("overlay_rgba must use uint8 values.")

        if camera_bgr.ndim != 3 or camera_bgr.shape[2] != 3:
            raise ValueError("camera_bgr must have shape (height, width, 3).")

        if overlay_rgba.ndim != 3 or overlay_rgba.shape[2] != 4:
            raise ValueError("overlay_rgba must have shape (height, width, 4).")

        if camera_bgr.shape[:2] != overlay_rgba.shape[:2]:
            raise ValueError("Camera frame and overlay dimensions must match.")

        camera = camera_bgr.astype(np.float32)
        overlay_bgr = overlay_rgba[:, :, :3][:, :, ::-1].astype(np.float32)
        alpha = overlay_rgba[:, :, 3:4].astype(np.float32) / 255.0

        result = overlay_bgr * alpha + camera * (1.0 - alpha)

        return np.clip(np.rint(result), 0, 255).astype(np.uint8)
