"""Explicit preparation and offline validation of the DE440s ephemeris."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DE440S_FILENAME = "de440s.bsp"
MANIFEST_FILENAME = "de440s-manifest.json"
DE440S_URL = "https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de440s.bsp"
MANIFEST_SCHEMA_VERSION = 1
REQUIRED_TARGET_IDS = (10, 301, 199, 299, 4, 5, 6, 399)


class EphemerisError(RuntimeError):
    """Base error for ephemeris preparation and loading."""


class EphemerisNotPreparedError(EphemerisError):
    """Raised when the required local ephemeris has not been prepared."""


class EphemerisIntegrityError(EphemerisError):
    """Raised when the local ephemeris or manifest fails validation."""


def default_ephemeris_directory() -> Path:
    """Return a per-user cache directory without assuming a username or path."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if os.name == "nt" and local_app_data:
        return Path(local_app_data) / "AstroOverlay" / "ephemeris"
    return Path.home() / ".cache" / "astrooverlay" / "ephemeris"


def ephemeris_path(cache_dir: str | Path | None = None) -> Path:
    """Return the configured DE440s file path."""
    root = Path(cache_dir) if cache_dir is not None else default_ephemeris_directory()
    return root / DE440S_FILENAME


def manifest_path(cache_dir: str | Path | None = None) -> Path:
    """Return the DE440s integrity manifest path."""
    root = Path(cache_dir) if cache_dir is not None else default_ephemeris_directory()
    return root / MANIFEST_FILENAME


def sha256_file(path: Path) -> str:
    """Calculate SHA-256 incrementally to avoid loading a large kernel in RAM."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_skyfield_file(path: Path) -> Any:
    try:
        from skyfield.api import load_file
    except ImportError as exc:  # pragma: no cover - dependency is declared at runtime
        raise EphemerisError("Skyfield is required to load the DE440s ephemeris.") from exc
    try:
        return load_file(str(path))
    except Exception as exc:
        raise EphemerisIntegrityError(f"Skyfield could not open {path}: {exc}") from exc


def _validate_targets(ephemeris: Any) -> None:
    missing: list[int] = []
    for target_id in REQUIRED_TARGET_IDS:
        try:
            ephemeris[target_id]
        except (KeyError, IndexError):
            missing.append(target_id)
    if missing:
        formatted = ", ".join(str(target_id) for target_id in missing)
        raise EphemerisIntegrityError(f"DE440s is missing required target IDs: {formatted}.")


def validate_prepared_ephemeris(
    cache_dir: str | Path | None = None,
    *,
    file_loader: Any | None = None,
) -> tuple[Path, Any]:
    """Verify manifest, checksum, kernel readability, and required targets.

    This function is strictly offline. It never attempts to download data.
    ``file_loader`` is an injection seam for deterministic tests.
    """
    path = ephemeris_path(cache_dir)
    metadata_path = manifest_path(cache_dir)
    if not path.is_file() or not metadata_path.is_file():
        raise EphemerisNotPreparedError(
            f"DE440s is not prepared in {path.parent}. Run the explicit "
            "`astrooverlay-prepare-ephemeris` command while online."
        )
    try:
        manifest = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EphemerisIntegrityError(f"Could not read DE440s manifest: {exc}") from exc
    if manifest.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise EphemerisIntegrityError("Unsupported DE440s manifest schema version.")
    record = manifest.get("file")
    if not isinstance(record, dict):
        raise EphemerisIntegrityError("DE440s manifest has no file record.")
    if record.get("filename") != DE440S_FILENAME:
        raise EphemerisIntegrityError("DE440s manifest references an unexpected filename.")
    if record.get("source_url") != DE440S_URL:
        raise EphemerisIntegrityError("DE440s manifest references an unexpected source URL.")
    actual_size = path.stat().st_size
    if actual_size <= 0 or record.get("size_bytes") != actual_size:
        raise EphemerisIntegrityError("DE440s file size does not match its manifest.")
    expected_digest = record.get("sha256")
    if not isinstance(expected_digest, str) or sha256_file(path) != expected_digest:
        raise EphemerisIntegrityError("DE440s SHA-256 does not match its manifest.")
    ephemeris = (file_loader or _load_skyfield_file)(path)
    _validate_targets(ephemeris)
    return path, ephemeris


def prepare_de440s(
    cache_dir: str | Path | None = None,
    *,
    overwrite: bool = False,
    source_file: str | Path | None = None,
    downloader: Any | None = None,
    file_loader: Any | None = None,
) -> Path:
    """Stage and validate DE440s as an explicit preparation step.

    A local ``source_file`` can seed the production cache without networking;
    otherwise the official JPL file is downloaded. Normal provider
    initialization never calls this function. Existing files are retained
    unless ``overwrite=True`` is explicitly requested.
    """
    root = Path(cache_dir) if cache_dir is not None else default_ephemeris_directory()
    root.mkdir(parents=True, exist_ok=True)
    destination = root / DE440S_FILENAME
    metadata_path = root / MANIFEST_FILENAME
    if destination.exists() or metadata_path.exists():
        if not overwrite:
            validate_prepared_ephemeris(root, file_loader=file_loader)
            return metadata_path

    fd, temporary_name = tempfile.mkstemp(prefix="de440s-", suffix=".bsp", dir=root)
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        if source_file is not None:
            source = Path(source_file)
            if not source.is_file():
                raise EphemerisError(f"Local DE440s source file does not exist: {source}")
            shutil.copyfile(source, temporary)
        else:
            fetch = downloader or _download
            fetch(DE440S_URL, temporary)
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise EphemerisIntegrityError("The downloaded DE440s file is empty.")
        staged_ephemeris = (file_loader or _load_skyfield_file)(temporary)
        _validate_targets(staged_ephemeris)
        manifest = {
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "prepared_at_utc": datetime.now(UTC).isoformat(),
            "file": {
                "filename": DE440S_FILENAME,
                "source_url": DE440S_URL,
                "size_bytes": temporary.stat().st_size,
                "sha256": sha256_file(temporary),
            },
            "target_ids": list(REQUIRED_TARGET_IDS),
            "target_semantics": {
                "mars": 4,
                "jupiter": 5,
                "saturn": 6,
                "note": "Planetary-system barycenters, not planetary centers.",
            },
            "integrity_note": (
                "SHA-256 detects local file changes; it is not a digital signature "
                "and does not independently authenticate the download source."
            ),
        }
        os.replace(temporary, destination)
        staged_manifest = metadata_path.with_suffix(metadata_path.suffix + ".tmp")
        staged_manifest.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        os.replace(staged_manifest, metadata_path)
        validate_prepared_ephemeris(root, file_loader=file_loader)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return metadata_path


def _download(url: str, destination: Path) -> None:
    """Download the official JPL file to a temporary path."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "AstroOverlay/0.3 ephemeris preparation"}
    )
    try:
        with urllib.request.urlopen(request, timeout=180.0) as response:
            with destination.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise EphemerisError(f"Could not download DE440s from JPL: {exc}") from exc
