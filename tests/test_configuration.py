import json
from pathlib import Path

import pytest

from astro_overlay.configuration import (
    ConfigurationError,
    load_settings,
    validate_configuration,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_SETTINGS = ROOT / "config" / "examples" / "settings.example.json"
SCHEMA = ROOT / "config" / "schemas" / "settings.schema.json"


def test_load_example_settings() -> None:
    settings = load_settings(EXAMPLE_SETTINGS)

    assert settings.schema_version == 1
    assert settings.display.enabled is True
    assert settings.display.opacity == 0.9
    assert settings.camera.rotation_degrees == 180
    assert settings.calibration.method == "unconfigured"


def test_invalid_opacity_is_rejected() -> None:
    configuration = json.loads(EXAMPLE_SETTINGS.read_text(encoding="utf-8"))
    configuration["display"]["opacity"] = 1.5

    with pytest.raises(ConfigurationError, match="opacity"):
        validate_configuration(configuration, SCHEMA)


def test_unknown_configuration_property_is_rejected() -> None:
    configuration = json.loads(EXAMPLE_SETTINGS.read_text(encoding="utf-8"))
    configuration["private_setting"] = "not allowed"

    with pytest.raises(ConfigurationError, match="private_setting"):
        validate_configuration(configuration, SCHEMA)


def test_invalid_rotation_is_rejected() -> None:
    configuration = json.loads(EXAMPLE_SETTINGS.read_text(encoding="utf-8"))
    configuration["camera"]["rotation_degrees"] = 45

    with pytest.raises(ConfigurationError, match="rotation_degrees"):
        validate_configuration(configuration, SCHEMA)


def test_missing_configuration_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_settings(tmp_path / "missing.json")


def test_invalid_json_is_rejected(tmp_path: Path) -> None:
    settings_file = tmp_path / "settings.json"
    settings_file.write_text("{ invalid json", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="Invalid JSON"):
        load_settings(settings_file)
