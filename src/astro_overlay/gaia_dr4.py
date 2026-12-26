"""Import a user-downloaded Gaia DR4 gaia_source CSV into the local catalog."""

from __future__ import annotations

import csv
import gzip
import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from astro_overlay.stellar_catalog import (
    ASTROMETRIC_CORRELATION_FIELDS,
    ASTROMETRIC_ERROR_FIELDS,
    StellarObject,
    create_catalog_database,
)


@dataclass(frozen=True, slots=True)
class GaiaImportReport:
    database_path: Path
    imported_rows: int
    source_file: Path


def import_gaia_dr4_csv(
    source_file: str | Path,
    database_path: str | Path,
    *,
    replace: bool = False,
    query_description: str | None = None,
) -> GaiaImportReport:
    source = Path(source_file).expanduser()
    destination = Path(database_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Gaia CSV file does not exist: {source}")
    opener = gzip.open if source.suffix.lower() == ".gz" else open
    with opener(source, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError("Gaia CSV must include a header row.")
        missing = {"source_id", "ref_epoch", "ra", "dec"} - set(reader.fieldnames)
        if missing:
            raise ValueError(f"Gaia CSV is missing required columns: {', '.join(sorted(missing))}")
        count = create_catalog_database(
            destination,
            _records(reader),
            replace=replace,
            metadata={
                "source_file": source.name,
                "source_release": "Gaia DR4",
                "reference_epoch_source": "CSV ref_epoch (TCB Julian year)",
                "import_format": "CSV",
                "source_sha256": _sha256_file(source),
                "query_description": query_description or "Not recorded",
            },
        )
    return GaiaImportReport(destination, count, source)


def _records(reader: csv.DictReader) -> Iterator[StellarObject]:
    for line, row in enumerate(reader, start=2):
        try:
            values = {
                "source_id": int(_required(row, "source_id")),
                "reference_epoch_jyear": float(_required(row, "ref_epoch")),
                "right_ascension_degrees": float(_required(row, "ra")),
                "declination_degrees": float(_required(row, "dec")),
                "proper_motion_ra_mas_per_year": _float(row, "pmra"),
                "proper_motion_dec_mas_per_year": _float(row, "pmdec"),
                "parallax_mas": _float(row, "parallax"),
                "radial_velocity_km_per_s": _float(row, "radial_velocity"),
                "astrometric_radial_velocity_km_per_s": _float(row, "rv_used_in_astrometry"),
                "g_magnitude": _float(row, "phot_g_mean_mag"),
                "bp_magnitude": _float(row, "phot_bp_mean_mag"),
                "rp_magnitude": _float(row, "phot_rp_mean_mag"),
                "ruwe": _float(row, "ruwe"),
                "astrometric_gof_al": _float(row, "astrometric_gof_al"),
                "astrometric_params": _int(row, "astrometric_params"),
                "unreliable_astrometry": _bool(row, "unreliable_astrometry"),
            }
            for field in ASTROMETRIC_ERROR_FIELDS:
                gaia_name = {
                    "ra_error_mas": "ra_error",
                    "dec_error_mas": "dec_error",
                    "parallax_error_mas": "parallax_error",
                    "pmra_error_mas_per_year": "pmra_error",
                    "pmdec_error_mas_per_year": "pmdec_error",
                }[field]
                values[field] = _float(row, gaia_name)
            for field in ASTROMETRIC_CORRELATION_FIELDS:
                values[field] = _float(row, field)
            values.update(
                radial_velocity_origin=_string(row, "radial_velocity_origin"),
                radial_velocity_error_km_per_s=_float(row, "radial_velocity_error"),
                rv_nb_transits=_int(row, "rv_nb_transits"),
                rv_invalid_reason=_int(row, "rv_invalid_reason"),
                rv_single_outlier_probability=_float(row, "rv_single_outlier_probability"),
                has_systemic_rv=_bool(row, "has_systemic_rv"),
            )
            yield StellarObject(**values)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid Gaia CSV data on line {line}: {exc}") from exc


def _required(row: dict[str, str | None], key: str) -> str:
    value = row.get(key)
    if value is None or not value.strip():
        raise ValueError(f"Required field {key!r} is empty.")
    return value.strip()


def _float(row: dict[str, str | None], key: str) -> float | None:
    value = row.get(key)
    return None if value is None or not value.strip() else float(value)


def _int(row: dict[str, str | None], key: str) -> int | None:
    value = row.get(key)
    return None if value is None or not value.strip() else int(value)


def _bool(row: dict[str, str | None], key: str) -> bool | None:
    value = row.get(key)
    if value is None or not value.strip():
        return None
    value = value.strip().lower()
    if value in {"true", "1", "t"}:
        return True
    if value in {"false", "0", "f"}:
        return False
    raise ValueError(f"Field {key!r} must be true or false, not {value!r}.")


def _string(row: dict[str, str | None], key: str) -> str | None:
    value = row.get(key)
    return None if value is None or not value.strip() else value.strip()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
