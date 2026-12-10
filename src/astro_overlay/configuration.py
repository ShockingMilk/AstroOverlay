"""Configuration loading and validation."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


class ConfigurationError(ValueError):
    """Raised when application configuration cannot be loaded or validated."""


@dataclass(frozen=True, slots=True)
class DisplaySettings:
    enabled: bool
    opacity: float


@dataclass(frozen=True, slots=True)
class LayerSettings:
    stars: bool
    constellation_lines: bool
    constellation_names: bool
    planets: bool
    moon: bool
    deep_sky_objects: bool
    coordinate_grid: bool
    target_reticle: bool


@dataclass(frozen=True, slots=True)
class CameraSettings:
    rotation_degrees: int
    expected_pixel_format: str


@dataclass(frozen=True, slots=True)
class CalibrationSettings:
    method: str
    plate_solving_enabled: bool


@dataclass(frozen=True, slots=True)
class AppSettings:
    schema_version: int
    display: DisplaySettings
    layers: LayerSettings
    camera: CameraSettings
    calibration: CalibrationSettings


def _default_schema_path() -> Path:
    """Return the schema location in a source checkout."""
    repository_root = Path(__file__).resolve().parents[2]
    return repository_root / "config" / "schemas" / "settings.schema.json"


def _load_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as file:
            value = json.load(file)
    except FileNotFoundError as exc:
        raise ConfigurationError(f"Configuration file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(
            f"Invalid JSON in {path}, line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc
    except OSError as exc:
        raise ConfigurationError(f"Could not read configuration file {path}: {exc}") from exc

    if not isinstance(value, dict):
        raise ConfigurationError("Configuration root must be a JSON object.")

    return value


def validate_configuration(
    configuration: dict[str, Any],
    schema_path: str | Path | None = None,
) -> None:
    """Validate a configuration dictionary against the project JSON Schema."""
    resolved_schema_path = Path(schema_path) if schema_path else _default_schema_path()
    schema = _load_json(resolved_schema_path)

    validator = Draft202012Validator(schema)
    errors = sorted(
        validator.iter_errors(configuration),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )

    if errors:
        messages = []

        for error in errors:
            location = ".".join(str(part) for part in error.absolute_path) or "<root>"
            messages.append(f"{location}: {error.message}")

        raise ConfigurationError("Configuration validation failed:\n- " + "\n- ".join(messages))


def load_settings(
    settings_path: str | Path,
    schema_path: str | Path | None = None,
) -> AppSettings:
    """Load and validate application settings from a JSON file."""
    resolved_settings_path = Path(settings_path)
    configuration = _load_json(resolved_settings_path)

    validate_configuration(configuration, schema_path)

    try:
        return AppSettings(
            schema_version=configuration["schema_version"],
            display=DisplaySettings(**configuration["display"]),
            layers=LayerSettings(**configuration["layers"]),
            camera=CameraSettings(**configuration["camera"]),
            calibration=CalibrationSettings(**configuration["calibration"]),
        )
    except (KeyError, TypeError) as exc:
        raise ConfigurationError(
            f"Validated configuration could not be converted into settings: {exc}"
        ) from exc
