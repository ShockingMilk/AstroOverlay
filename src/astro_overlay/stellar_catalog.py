"""Offline stellar catalog models, proper-motion propagation, and SQLite lookup."""

from __future__ import annotations

import math
import os
import sqlite3
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from astro_overlay.coordinates import EquatorialCoordinate

GAIA_DR4_REFERENCE_EPOCH_UTC = datetime(2017, 7, 2, 9, 0, tzinfo=UTC)
JULIAN_YEAR_DAYS = 365.25
MAS_TO_RADIANS = math.pi / (180.0 * 3_600_000.0)


@dataclass(frozen=True, slots=True)
class StellarObject:
    """A Gaia-derived stellar record, with astrometry at its catalog epoch."""

    source_id: int
    right_ascension_degrees: float
    declination_degrees: float
    g_magnitude: float | None = None
    bp_magnitude: float | None = None
    rp_magnitude: float | None = None
    proper_motion_ra_mas_per_year: float | None = None
    proper_motion_dec_mas_per_year: float | None = None
    parallax_mas: float | None = None
    ruwe: float | None = None
    astrometric_params_solved: int | None = None
    duplicated_source: bool | None = None
    unreliable_astrometry: bool | None = None
    reference_epoch_jyear: float = 2017.5

    def __post_init__(self) -> None:
        if self.source_id <= 0:
            raise ValueError("Gaia source_id must be a positive integer.")
        if (
            not math.isfinite(self.right_ascension_degrees)
            or not 0 <= self.right_ascension_degrees < 360
        ):
            raise ValueError("Right ascension must be finite and in [0, 360) degrees.")
        if not math.isfinite(self.declination_degrees) or not -90 <= self.declination_degrees <= 90:
            raise ValueError("Declination must be finite and in [-90, 90] degrees.")
        if not math.isfinite(self.reference_epoch_jyear):
            raise ValueError("Reference epoch must be finite.")
        for name in (
            "g_magnitude",
            "bp_magnitude",
            "rp_magnitude",
            "proper_motion_ra_mas_per_year",
            "proper_motion_dec_mas_per_year",
            "parallax_mas",
            "ruwe",
        ):
            value = getattr(self, name)
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{name} must be finite when supplied.")
        if self.ruwe is not None and self.ruwe < 0:
            raise ValueError("RUWE cannot be negative.")

    @property
    def object_id(self) -> str:
        """Stable, release-namespaced identifier."""
        return f"gaia_dr4:{self.source_id}"

    @property
    def has_full_proper_motion(self) -> bool:
        return (
            self.proper_motion_ra_mas_per_year is not None
            and self.proper_motion_dec_mas_per_year is not None
        )

    def coordinates_at(self, observed_at: datetime) -> EquatorialCoordinate:
        """Propagate the catalog position using Gaia's two-component proper motion.

        The calculation uses a spherical unit-vector tangent-plane update. It
        avoids division by cos(dec), including close to either celestial pole.
        Parallax, radial velocity, perspective acceleration, and relativistic
        frame effects are deliberately not applied by this first catalog layer.
        """
        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware.")
        if not self.has_full_proper_motion:
            return self.catalog_coordinates

        elapsed_years = (
            observed_at.astimezone(UTC) - GAIA_DR4_REFERENCE_EPOCH_UTC
        ).total_seconds() / (JULIAN_YEAR_DAYS * 86400.0)
        # Gaia DR4's formal epoch is J2017.5 in TCB. UTC elapsed years are a
        # sub-second approximation to TCB elapsed years for this display layer.
        elapsed_years += 2017.5 - self.reference_epoch_jyear

        ra = math.radians(self.right_ascension_degrees)
        dec = math.radians(self.declination_degrees)
        cos_dec = math.cos(dec)
        position = [cos_dec * math.cos(ra), cos_dec * math.sin(ra), math.sin(dec)]
        east = [-math.sin(ra), math.cos(ra), 0.0]
        north = [-math.sin(dec) * math.cos(ra), -math.sin(dec) * math.sin(ra), cos_dec]
        pm_ra = self.proper_motion_ra_mas_per_year or 0.0
        pm_dec = self.proper_motion_dec_mas_per_year or 0.0
        scale = elapsed_years * MAS_TO_RADIANS
        moved = [position[i] + scale * (pm_ra * east[i] + pm_dec * north[i]) for i in range(3)]
        norm = math.sqrt(sum(component * component for component in moved))
        x, y, z = (component / norm for component in moved)
        propagated_ra = math.degrees(math.atan2(y, x)) % 360.0
        propagated_dec = math.degrees(math.asin(max(-1.0, min(1.0, z))))
        return EquatorialCoordinate(propagated_ra / 15.0, propagated_dec)

    @property
    def catalog_coordinates(self) -> EquatorialCoordinate:
        return EquatorialCoordinate(
            self.right_ascension_degrees / 15.0,
            self.declination_degrees,
        )


class SQLiteStarCatalog:
    """Read-only-friendly SQLite catalog with a 3-D unit-sphere R*Tree index."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path).expanduser()
        if not self.database_path.is_file():
            raise FileNotFoundError(f"Star catalog database does not exist: {self.database_path}")
        self._validate_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(f"{self.database_path.resolve().as_uri()}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        return connection

    def _validate_schema(self) -> None:
        with self._connect() as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
                )
            }
            required = {"stars", "star_spatial_index", "catalog_metadata"}
            if not required.issubset(tables):
                raise ValueError("File is not a supported AstroOverlay stellar catalog.")

    @property
    def star_count(self) -> int:
        with self._connect() as connection:
            return int(connection.execute("SELECT COUNT(*) FROM stars").fetchone()[0])

    @property
    def metadata(self) -> dict[str, str]:
        with self._connect() as connection:
            return {
                str(row["key"]): str(row["value"])
                for row in connection.execute("SELECT key, value FROM catalog_metadata")
            }

    def get(self, source_id: int) -> StellarObject | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM stars WHERE source_id = ?", (source_id,)
            ).fetchone()
        return _row_to_star(row) if row else None

    def query_cone(
        self,
        center: EquatorialCoordinate,
        radius_degrees: float,
        *,
        observed_at: datetime | None = None,
        max_magnitude: float | None = None,
        limit: int | None = None,
    ) -> list[StellarObject]:
        """Return stars within an angular cone, ordered by angular distance.

        The R*Tree performs a conservative Cartesian bounding-box search;
        exact great-circle separation is applied afterward. The candidate cone
        is expanded by the largest catalog proper motion to avoid missing fast
        movers before their coordinates are propagated.
        """
        if not math.isfinite(radius_degrees) or not 0 < radius_degrees <= 180:
            raise ValueError("radius_degrees must be in (0, 180].")
        if max_magnitude is not None and not math.isfinite(max_magnitude):
            raise ValueError("max_magnitude must be finite.")
        if limit is not None and limit <= 0:
            raise ValueError("limit must be positive when supplied.")
        if observed_at is not None and (
            observed_at.tzinfo is None or observed_at.utcoffset() is None
        ):
            raise ValueError("observed_at must be timezone-aware.")

        ra = center.right_ascension_hours * math.pi / 12.0
        dec = math.radians(center.declination_degrees)
        cx, cy, cz = math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)
        with self._connect() as connection:
            max_pm_ra, max_pm_dec = connection.execute(
                "SELECT MAX(ABS(pmra)), MAX(ABS(pmdec)) FROM stars"
            ).fetchone()
            padding = 0.0
            if observed_at is not None and (max_pm_ra is not None or max_pm_dec is not None):
                years = abs(
                    (observed_at.astimezone(UTC) - GAIA_DR4_REFERENCE_EPOCH_UTC).total_seconds()
                ) / (JULIAN_YEAR_DAYS * 86400.0)
                maximum_motion = math.hypot(max_pm_ra or 0.0, max_pm_dec or 0.0)
                padding = maximum_motion * years / 3_600_000.0
            search_radius = min(180.0, radius_degrees + padding + 1e-7)
            chord = 2.0 * math.sin(math.radians(search_radius) / 2.0)
            rows = connection.execute(
                """SELECT s.* FROM star_spatial_index i
                   JOIN stars s ON s.id = i.id
                   WHERE i.min_x <= ? AND i.max_x >= ?
                     AND i.min_y <= ? AND i.max_y >= ?
                     AND i.min_z <= ? AND i.max_z >= ?""",
                (cx + chord, cx - chord, cy + chord, cy - chord, cz + chord, cz - chord),
            ).fetchall()

        results: list[tuple[float, StellarObject]] = []
        for row in rows:
            star = _row_to_star(row)
            if max_magnitude is not None and (
                star.g_magnitude is None or star.g_magnitude > max_magnitude
            ):
                continue
            coordinate = (
                star.coordinates_at(observed_at)
                if observed_at is not None
                else star.catalog_coordinates
            )
            star_ra = coordinate.right_ascension_hours * math.pi / 12.0
            star_dec = math.radians(coordinate.declination_degrees)
            dot = math.sin(dec) * math.sin(star_dec) + math.cos(dec) * math.cos(
                star_dec
            ) * math.cos(star_ra - ra)
            separation = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
            if separation <= radius_degrees:
                results.append((separation, star))
        results.sort(key=lambda item: (item[0], item[1].source_id))
        selected = results if limit is None else results[:limit]
        return [star for _, star in selected]


def create_catalog_database(
    database_path: str | Path,
    records: Iterable[StellarObject],
    *,
    metadata: dict[str, str] | None = None,
    replace: bool = False,
) -> int:
    """Create a catalog database from records using an atomic file replacement."""
    path = Path(database_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not replace:
        raise FileExistsError(f"Catalog already exists: {path}; pass replace=True to replace it.")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".building", dir=path.parent
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    connection: sqlite3.Connection | None = sqlite3.connect(temporary_path)
    try:
        connection.execute("PRAGMA journal_mode = DELETE")
        connection.executescript(
            """CREATE TABLE stars (
                id INTEGER PRIMARY KEY,
                source_id INTEGER NOT NULL UNIQUE,
                ra_deg REAL NOT NULL,
                dec_deg REAL NOT NULL,
                g_mag REAL, bp_mag REAL, rp_mag REAL,
                pmra REAL, pmdec REAL, parallax REAL, ruwe REAL,
                astrometric_params_solved INTEGER,
                duplicated_source INTEGER,
                unreliable_astrometry INTEGER,
                reference_epoch_jyear REAL NOT NULL
            );
            CREATE VIRTUAL TABLE star_spatial_index USING rtree(
                id, min_x, max_x, min_y, max_y, min_z, max_z
            );
            CREATE TABLE catalog_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE INDEX stars_source_id_idx ON stars(source_id);"""
        )
        count = 0
        for star in records:
            ra = math.radians(star.right_ascension_degrees)
            dec = math.radians(star.declination_degrees)
            x, y, z = math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)
            cursor = connection.execute(
                """INSERT INTO stars (
                    source_id, ra_deg, dec_deg, g_mag, bp_mag, rp_mag,
                    pmra, pmdec, parallax, ruwe, astrometric_params_solved,
                    duplicated_source, unreliable_astrometry, reference_epoch_jyear
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    star.source_id,
                    star.right_ascension_degrees,
                    star.declination_degrees,
                    star.g_magnitude,
                    star.bp_magnitude,
                    star.rp_magnitude,
                    star.proper_motion_ra_mas_per_year,
                    star.proper_motion_dec_mas_per_year,
                    star.parallax_mas,
                    star.ruwe,
                    star.astrometric_params_solved,
                    _bool_to_int(star.duplicated_source),
                    _bool_to_int(star.unreliable_astrometry),
                    star.reference_epoch_jyear,
                ),
            )
            row_id = cursor.lastrowid
            connection.execute(
                "INSERT INTO star_spatial_index VALUES (?, ?, ?, ?, ?, ?, ?)",
                (row_id, x, x, y, y, z, z),
            )
            count += 1
        values = {
            "catalog": "Gaia DR4 gaia_source",
            "reference_epoch": "J2017.5 TCB (UTC approximation used for proper-motion interval)",
            "coordinate_frame": "Gaia-CRF4 / ICRS-aligned",
            "position_semantics": (
                "Catalog-epoch astrometric position; proper motion applied on query"
            ),
            **(metadata or {}),
        }
        connection.executemany(
            "INSERT INTO catalog_metadata (key, value) VALUES (?, ?)",
            sorted(values.items()),
        )
        connection.commit()
        connection.close()
        connection = None
        os.replace(temporary_path, path)
        return count
    except Exception:
        if connection is not None:
            connection.rollback()
            connection.close()
        temporary_path.unlink(missing_ok=True)
        raise


def _bool_to_int(value: bool | None) -> int | None:
    return None if value is None else int(value)


def _row_to_star(row: sqlite3.Row) -> StellarObject:
    return StellarObject(
        source_id=int(row["source_id"]),
        right_ascension_degrees=float(row["ra_deg"]),
        declination_degrees=float(row["dec_deg"]),
        g_magnitude=row["g_mag"],
        bp_magnitude=row["bp_mag"],
        rp_magnitude=row["rp_mag"],
        proper_motion_ra_mas_per_year=row["pmra"],
        proper_motion_dec_mas_per_year=row["pmdec"],
        parallax_mas=row["parallax"],
        ruwe=row["ruwe"],
        astrometric_params_solved=row["astrometric_params_solved"],
        duplicated_source=(
            None if row["duplicated_source"] is None else bool(row["duplicated_source"])
        ),
        unreliable_astrometry=(
            None if row["unreliable_astrometry"] is None else bool(row["unreliable_astrometry"])
        ),
        reference_epoch_jyear=float(row["reference_epoch_jyear"]),
    )
