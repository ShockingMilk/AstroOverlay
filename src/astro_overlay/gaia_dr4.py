"""Import a user-downloaded Gaia DR4 gaia_source CSV into the local catalog."""

from __future__ import annotations

import csv
import gzip
import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from astro_overlay.stellar_catalog import StellarObject, create_catalog_database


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
    reference_epoch_jyear: float = 2017.5,
    query_description: str | None = None,
) -> GaiaImportReport:
    """Import Gaia DR4 CSV exported from the ``gaiadr4.gaia_source`` table.

    The input is expected to contain the column names listed in the catalog
    guide. Plain CSV and gzip-compressed CSV are supported. The input is never
    modified, and no network access is performed.
    """
    source = Path(source_file).expanduser()
    destination = Path(database_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Gaia CSV file does not exist: {source}")
    opener = gzip.open if source.suffix.lower() == ".gz" else open
    with opener(source, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError("Gaia CSV must include a header row.")
        required = {"source_id", "ra", "dec"}
        missing = required.difference(reader.fieldnames)
        if missing:
            raise ValueError(f"Gaia CSV is missing required columns: {', '.join(sorted(missing))}")
        records = _records(reader, reference_epoch_jyear)
        count = create_catalog_database(
            destination,
            records,
            replace=replace,
            metadata={
                "source_file": source.name,
                "source_release": "Gaia DR4",
                "reference_epoch_jyear": str(reference_epoch_jyear),
                "import_format": "CSV",
                "source_sha256": _sha256_file(source),
                "query_description": query_description or "Not recorded",
            },
        )
    return GaiaImportReport(destination, count, source)


def _records(reader: csv.DictReader, epoch: float) -> Iterator[StellarObject]:
    for line_number, row in enumerate(reader, start=2):
        try:
            yield StellarObject(
                source_id=int(_required(row, "source_id")),
                right_ascension_degrees=float(_required(row, "ra")),
                declination_degrees=float(_required(row, "dec")),
                g_magnitude=_optional_float(row, "phot_g_mean_mag"),
                bp_magnitude=_optional_float(row, "phot_bp_mean_mag"),
                rp_magnitude=_optional_float(row, "phot_rp_mean_mag"),
                proper_motion_ra_mas_per_year=_optional_float(row, "pmra"),
                proper_motion_dec_mas_per_year=_optional_float(row, "pmdec"),
                parallax_mas=_optional_float(row, "parallax"),
                ruwe=_optional_float(row, "ruwe"),
                astrometric_params_solved=_optional_int(row, "astrometric_params_solved"),
                duplicated_source=_optional_bool(row, "duplicated_source"),
                unreliable_astrometry=_optional_bool(row, "unreliable_astrometry"),
                reference_epoch_jyear=epoch,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid Gaia CSV data on line {line_number}: {exc}") from exc


def _required(row: dict[str, str | None], name: str) -> str:
    value = row.get(name)
    if value is None or not value.strip():
        raise ValueError(f"Required field {name!r} is empty.")
    return value.strip()


def _optional_float(row: dict[str, str | None], name: str) -> float | None:
    value = row.get(name)
    return None if value is None or not value.strip() else float(value)


def _optional_int(row: dict[str, str | None], name: str) -> int | None:
    value = row.get(name)
    return None if value is None or not value.strip() else int(value)


def _optional_bool(row: dict[str, str | None], name: str) -> bool | None:
    value = row.get(name)
    if value is None or not value.strip():
        return None
    normalized = value.strip().lower()
    if normalized in {"true", "1", "t"}:
        return True
    if normalized in {"false", "0", "f"}:
        return False
    raise ValueError(f"Field {name!r} must be true or false, not {value!r}.")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
