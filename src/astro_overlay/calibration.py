"""Camera-to-sky calibration models and persistence."""

import json
import math
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from astro_overlay.coordinates import EquatorialCoordinate


class CalibrationError(RuntimeError):
    """Base exception for calibration operations."""


class CalibrationPersistenceError(CalibrationError):
    """Raised when calibration data cannot be loaded or saved."""


class CalibrationStatus(StrEnum):
    UNCALIBRATED = "uncalibrated"
    CALIBRATED = "calibrated"
    STALE = "stale"
    FAILED = "failed"


class CalibrationMethod(StrEnum):
    MANUAL = "manual"
    PLATE_SOLVING = "plate_solving"


@dataclass(frozen=True, slots=True)
class CalibrationSolution:
    """A camera pointing solution established by a calibration process."""

    center_coordinate: EquatorialCoordinate
    image_width_pixels: int
    image_height_pixels: int
    rotation_degrees: float
    pixel_scale_arcsec_per_pixel: float
    solved_at: datetime
    method: CalibrationMethod
    rms_error_arcsec: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.image_width_pixels <= 0 or self.image_height_pixels <= 0:
            raise ValueError("Calibration image dimensions must be positive.")

        if not math.isfinite(self.rotation_degrees):
            raise ValueError("Calibration rotation must be finite.")

        if not 0.0 <= self.rotation_degrees < 360.0:
            raise ValueError("Calibration rotation must be in [0, 360) degrees.")

        if (
            not math.isfinite(self.pixel_scale_arcsec_per_pixel)
            or self.pixel_scale_arcsec_per_pixel <= 0
        ):
            raise ValueError("Calibration pixel scale must be finite and positive.")

        if self.solved_at.tzinfo is None or self.solved_at.utcoffset() is None:
            raise ValueError("Calibration timestamp must be timezone-aware.")

        if self.rms_error_arcsec is not None:
            if not math.isfinite(self.rms_error_arcsec) or self.rms_error_arcsec < 0:
                raise ValueError("RMS error must be finite and non-negative.")


@dataclass(frozen=True, slots=True)
class CalibrationState:
    """Current calibration state.

    A stale state may retain a previous solution, but it must not be treated
    as a currently valid alignment.
    """

    status: CalibrationStatus = CalibrationStatus.UNCALIBRATED
    solution: CalibrationSolution | None = None
    message: str | None = None

    def __post_init__(self) -> None:
        if self.status == CalibrationStatus.CALIBRATED and self.solution is None:
            raise ValueError("A calibrated state requires a calibration solution.")

        if self.status == CalibrationStatus.STALE and self.solution is None:
            raise ValueError("A stale state requires its previous solution.")

    @property
    def is_usable(self) -> bool:
        """Whether this state represents a currently valid alignment."""
        return self.status == CalibrationStatus.CALIBRATED and self.solution is not None

    @classmethod
    def uncalibrated(cls) -> "CalibrationState":
        return cls(status=CalibrationStatus.UNCALIBRATED)

    @classmethod
    def calibrated(cls, solution: CalibrationSolution) -> "CalibrationState":
        return cls(
            status=CalibrationStatus.CALIBRATED,
            solution=solution,
        )

    @classmethod
    def stale(
        cls,
        solution: CalibrationSolution,
        message: str = "Calibration requires verification.",
    ) -> "CalibrationState":
        return cls(
            status=CalibrationStatus.STALE,
            solution=solution,
            message=message,
        )

    @classmethod
    def failed(cls, message: str) -> "CalibrationState":
        if not message.strip():
            raise ValueError("A calibration failure requires an explanation.")

        return cls(
            status=CalibrationStatus.FAILED,
            message=message,
        )


def _solution_to_dict(solution: CalibrationSolution) -> dict[str, Any]:
    return {
        "center_coordinate": {
            "right_ascension_hours": solution.center_coordinate.right_ascension_hours,
            "declination_degrees": solution.center_coordinate.declination_degrees,
        },
        "image_width_pixels": solution.image_width_pixels,
        "image_height_pixels": solution.image_height_pixels,
        "rotation_degrees": solution.rotation_degrees,
        "pixel_scale_arcsec_per_pixel": solution.pixel_scale_arcsec_per_pixel,
        "solved_at": solution.solved_at.isoformat(),
        "method": solution.method.value,
        "rms_error_arcsec": solution.rms_error_arcsec,
        "metadata": solution.metadata,
    }


def _solution_from_dict(data: dict[str, Any]) -> CalibrationSolution:
    coordinate_data = data["center_coordinate"]

    return CalibrationSolution(
        center_coordinate=EquatorialCoordinate(
            right_ascension_hours=coordinate_data["right_ascension_hours"],
            declination_degrees=coordinate_data["declination_degrees"],
        ),
        image_width_pixels=data["image_width_pixels"],
        image_height_pixels=data["image_height_pixels"],
        rotation_degrees=data["rotation_degrees"],
        pixel_scale_arcsec_per_pixel=data["pixel_scale_arcsec_per_pixel"],
        solved_at=datetime.fromisoformat(data["solved_at"]),
        method=CalibrationMethod(data["method"]),
        rms_error_arcsec=data.get("rms_error_arcsec"),
        metadata=data.get("metadata", {}),
    )


class CalibrationStore:
    """Persist calibration solutions as local JSON files."""

    FORMAT_VERSION = 1

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def save(self, solution: CalibrationSolution) -> None:
        """Atomically save a calibration solution."""
        payload = {
            "format_version": self.FORMAT_VERSION,
            "solution": _solution_to_dict(solution),
        }

        temporary_path: Path | None = None

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                json.dump(payload, temporary_file, indent=2)
                temporary_file.write("\n")
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            os.replace(temporary_path, self.path)

        except (OSError, TypeError, ValueError) as exc:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

            raise CalibrationPersistenceError(
                f"Could not save calibration to {self.path}: {exc}"
            ) from exc

    def load(self) -> CalibrationState:
        """Load a calibration solution.

        Missing files represent an uncalibrated system. Invalid files raise
        an error rather than silently pretending calibration is available.
        """
        if not self.path.exists():
            return CalibrationState.uncalibrated()

        try:
            with self.path.open("r", encoding="utf-8") as file:
                payload = json.load(file)

            if payload.get("format_version") != self.FORMAT_VERSION:
                raise ValueError("Unsupported calibration format version.")

            solution = _solution_from_dict(payload["solution"])
            return CalibrationState.calibrated(solution)

        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise CalibrationPersistenceError(
                f"Could not load calibration from {self.path}: {exc}"
            ) from exc

    def clear(self) -> None:
        """Remove a saved calibration solution."""
        try:
            self.path.unlink(missing_ok=True)
        except OSError as exc:
            raise CalibrationPersistenceError(
                f"Could not remove calibration file {self.path}: {exc}"
            ) from exc
