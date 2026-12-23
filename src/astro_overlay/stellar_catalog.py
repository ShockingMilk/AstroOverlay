"""Offline stellar catalog models, space-motion propagation, and SQLite lookup."""

from __future__ import annotations

import math
import os
import sqlite3
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from skyfield.api import load

from astro_overlay.coordinates import EquatorialCoordinate

JULIAN_YEAR_DAYS = 365.25
MAS_TO_RADIANS = math.pi / (180.0 * 3_600_000.0)
TCB_LB = 1.550519768e-8
TCB_T0_JD = 2443144.5003725
TDB0_SECONDS = -6.55e-5
J2000_JD = 2451545.0
SPEED_OF_LIGHT_KM_PER_SECOND = 299_792.458
SECONDS_PER_JULIAN_YEAR = JULIAN_YEAR_DAYS * 86_400.0
KILOMETRES_PER_PARSEC = 3.085677581491367e13
KM_PER_SECOND_TO_PARSEC_PER_YEAR = SECONDS_PER_JULIAN_YEAR / KILOMETRES_PER_PARSEC


@lru_cache(maxsize=1)
def _timescale():
    return load.timescale(builtin=True)


def utc_to_tcb_jyear(observed_at: datetime) -> float:
    """Convert an aware datetime to Julian year TCB using bundled Skyfield data."""
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("observed_at must be timezone-aware.")
    t = _timescale().from_datetime(observed_at.astimezone(UTC))
    jd_tdb = float(t.tdb)
    jd_tcb = (jd_tdb - TCB_LB * TCB_T0_JD - TDB0_SECONDS / 86_400.0) / (1.0 - TCB_LB)
    return 2000.0 + (jd_tcb - J2000_JD) / JULIAN_YEAR_DAYS


@dataclass(frozen=True, slots=True)
class StellarObject:
    """A Gaia-derived stellar record at its per-source catalog epoch.

    Gaia proper motions are mu_alpha*cos(dec) and mu_delta, in mas/year.
    Positive parallax enables finite-distance space-motion propagation.
    ``rv_used_in_astrometry`` is preferred because it records the radial
    velocity Gaia used when fitting perspective acceleration.
    """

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
    astrometric_gof_al: float | None = None
    astrometric_params: int | None = None
    unreliable_astrometry: bool | None = None
    reference_epoch_jyear: float = 2017.5
    # Appended to preserve the positional field order of schema-v2 callers.
    radial_velocity_km_per_s: float | None = None
    astrometric_radial_velocity_km_per_s: float | None = None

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
            "radial_velocity_km_per_s",
            "astrometric_radial_velocity_km_per_s",
            "ruwe",
            "astrometric_gof_al",
        ):
            value = getattr(self, name)
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{name} must be finite when supplied.")
        if self.ruwe is not None and self.ruwe < 0:
            raise ValueError("RUWE cannot be negative.")
        for name in (
            "radial_velocity_km_per_s",
            "astrometric_radial_velocity_km_per_s",
        ):
            value = getattr(self, name)
            if value is not None and abs(value) >= SPEED_OF_LIGHT_KM_PER_SECOND:
                raise ValueError(f"{name} must have an absolute value below c.")

    @property
    def object_id(self) -> str:
        return f"gaia_dr4:{self.source_id}"

    @property
    def has_full_proper_motion(self) -> bool:
        return (
            self.proper_motion_ra_mas_per_year is not None
            and self.proper_motion_dec_mas_per_year is not None
        )

    @property
    def proper_motion_status(self) -> str:
        """Return full, partial, or unavailable without inventing missing values."""
        if self.has_full_proper_motion:
            return "full"
        if (
            self.proper_motion_ra_mas_per_year is not None
            or self.proper_motion_dec_mas_per_year is not None
        ):
            return "partial"
        return "unavailable"

    @property
    def effective_radial_velocity_km_per_s(self) -> float | None:
        """Return Gaia's astrometric RV preferentially, then its measured RV."""
        if self.astrometric_radial_velocity_km_per_s is not None:
            return self.astrometric_radial_velocity_km_per_s
        return self.radial_velocity_km_per_s

    @property
    def catalog_coordinates(self) -> EquatorialCoordinate:
        return EquatorialCoordinate(
            self.right_ascension_degrees / 15.0,
            self.declination_degrees,
        )

    def coordinates_at(self, observed_at: datetime) -> EquatorialCoordinate:
        """Propagate the barycentric catalog direction to an observation epoch.

        With positive parallax, this uses rectilinear 3-D space motion, including
        perspective effects from radial velocity when available. Without a
        usable positive parallax, it falls back to angular proper-motion
        propagation and cannot model radial perspective effects.

        This returns a barycentric astrometric direction, not a topocentric
        apparent direction. Observer parallax, aberration, and light deflection
        belong in the later observer/apparent-place layer.
        """
        return self.coordinates_at_tcb_jyear(utc_to_tcb_jyear(observed_at))

    def coordinates_at_tcb_jyear(
        self,
        observation_epoch_jyear: float,
    ) -> EquatorialCoordinate:
        """Propagate to an already-converted observation epoch in Julian-year TCB.

        Callers processing many stars at the same timestamp should convert the
        timestamp once with :func:`utc_to_tcb_jyear` and reuse that value here.
        """
        if not math.isfinite(observation_epoch_jyear):
            raise ValueError("observation_epoch_jyear must be finite.")
        if not self.has_full_proper_motion:
            return self.catalog_coordinates

        years = observation_epoch_jyear - self.reference_epoch_jyear
        ra = math.radians(self.right_ascension_degrees)
        dec = math.radians(self.declination_degrees)

        cos_dec = math.cos(dec)
        direction = (
            cos_dec * math.cos(ra),
            cos_dec * math.sin(ra),
            math.sin(dec),
        )
        east = (-math.sin(ra), math.cos(ra), 0.0)
        north = (
            -math.sin(dec) * math.cos(ra),
            -math.sin(dec) * math.sin(ra),
            cos_dec,
        )

        pmra = self.proper_motion_ra_mas_per_year or 0.0
        pmdec = self.proper_motion_dec_mas_per_year or 0.0
        angular_velocity = tuple(
            MAS_TO_RADIANS * (pmra * east[i] + pmdec * north[i]) for i in range(3)
        )

        if self.parallax_mas is not None and self.parallax_mas > 0:
            distance_pc = 1000.0 / self.parallax_mas
            radial_velocity = self.effective_radial_velocity_km_per_s or 0.0
            doppler_factor = 1.0 / (1.0 - radial_velocity / SPEED_OF_LIGHT_KM_PER_SECOND)
            radial_velocity_pc_per_year = radial_velocity * KM_PER_SECOND_TO_PARSEC_PER_YEAR

            moved = tuple(
                distance_pc * direction[i]
                + years
                * (
                    distance_pc * doppler_factor * angular_velocity[i]
                    + radial_velocity_pc_per_year * doppler_factor * direction[i]
                )
                for i in range(3)
            )
        else:
            angular_rate = math.hypot(pmra, pmdec) * MAS_TO_RADIANS

            if angular_rate == 0.0:
                moved = direction
            else:
                tangent = tuple(component / angular_rate for component in angular_velocity)
                angle = angular_rate * years
                moved = tuple(
                    math.cos(angle) * direction[i] + math.sin(angle) * tangent[i] for i in range(3)
                )

        norm = math.sqrt(sum(component * component for component in moved))
        if not math.isfinite(norm) or norm == 0:
            raise ValueError("Space-motion propagation produced an undefined direction.")

        x, y, z = (component / norm for component in moved)
        propagated_ra = math.degrees(math.atan2(y, x)) % 360.0
        propagated_dec = math.degrees(math.atan2(z, math.hypot(x, y)))

        return EquatorialCoordinate(
            propagated_ra / 15.0,
            propagated_dec,
        )


class SQLiteStarCatalog:
    """Read-only SQLite catalog with a 3-D unit-sphere R*Tree.

    Schema version 2 remains readable. Version 3 additionally stores both
    Gaia's published radial velocity and rv_used_in_astrometry.
    """

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path).expanduser()
        if not self.database_path.is_file():
            raise FileNotFoundError(f"Star catalog database does not exist: {self.database_path}")
        self._has_radial_velocity_columns = False
        self._validate_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            f"{self.database_path.resolve().as_uri()}?mode=ro",
            uri=True,
        )
        connection.row_factory = sqlite3.Row
        return connection

    def _validate_schema(self) -> None:
        with self._connect() as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
                )
            }
            if (
                not {
                    "stars",
                    "star_spatial_index",
                    "catalog_metadata",
                }
                <= tables
            ):
                raise ValueError("File is not a supported AstroOverlay stellar catalog.")
            columns = {row[1] for row in connection.execute("PRAGMA table_info(stars)")}
            required = {
                "source_id",
                "ra_deg",
                "dec_deg",
                "pmra",
                "pmdec",
                "parallax",
                "astrometric_params",
                "astrometric_gof_al",
                "reference_epoch_jyear",
            }
            if not required <= columns:
                raise ValueError(
                    "Catalog schema is outdated. Rebuild it from the Gaia CSV with --replace."
                )
            self._has_radial_velocity_columns = {
                "radial_velocity_km_per_s",
                "astrometric_radial_velocity_km_per_s",
            } <= columns

    @property
    def star_count(self) -> int:
        with self._connect() as connection:
            return int(connection.execute("SELECT COUNT(*) FROM stars").fetchone()[0])

    @property
    def metadata(self) -> dict[str, str]:
        with self._connect() as connection:
            return {
                str(row["key"]): str(row["value"])
                for row in connection.execute("SELECT key,value FROM catalog_metadata")
            }

    def get(self, source_id: int) -> StellarObject | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM stars WHERE source_id=?",
                (source_id,),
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

        # Convert the shared observation timestamp once. The same epoch is
        # reused for motion padding and every candidate propagated below.
        observation_epoch_jyear = utc_to_tcb_jyear(observed_at) if observed_at is not None else None

        ra = center.right_ascension_hours * math.pi / 12.0
        dec = math.radians(center.declination_degrees)
        cx = math.cos(dec) * math.cos(ra)
        cy = math.cos(dec) * math.sin(ra)
        cz = math.sin(dec)

        with self._connect() as connection:
            if self._has_radial_velocity_columns:
                radial_columns = """
                    MAX(ABS(COALESCE(
                        astrometric_radial_velocity_km_per_s,
                        radial_velocity_km_per_s
                    ))),
                    MAX(CASE
                        WHEN parallax > 0 THEN
                            ABS(COALESCE(
                                astrometric_radial_velocity_km_per_s,
                                radial_velocity_km_per_s
                            )) * parallax
                        ELSE 0
                    END)
                """
            else:
                radial_columns = "0.0, 0.0"

            aggregate = connection.execute(
                f"""
                SELECT
                    MAX(ABS(pmra)),
                    MAX(ABS(pmdec)),
                    MIN(reference_epoch_jyear),
                    MAX(reference_epoch_jyear),
                    {radial_columns}
                FROM stars
                """
            ).fetchone()

            max_pmra, max_pmdec, min_epoch, max_epoch, max_rv, max_rv_parallax = aggregate

            padding = 0.0
            if (
                observed_at is not None
                and min_epoch is not None
                and (max_pmra is not None or max_pmdec is not None)
            ):
                years = max(
                    abs(observation_epoch_jyear - float(min_epoch)),
                    abs(observation_epoch_jyear - float(max_epoch)),
                )
                radial_fraction = (
                    float(max_rv_parallax or 0.0)
                    * KM_PER_SECOND_TO_PARSEC_PER_YEAR
                    * years
                    / 1000.0
                )

                if radial_fraction >= 1.0:
                    padding = 180.0
                else:
                    radial_speed = float(max_rv or 0.0)
                    doppler_factor = 1.0 / (1.0 - radial_speed / SPEED_OF_LIGHT_KM_PER_SECOND)
                    angular_displacement = (
                        math.hypot(
                            float(max_pmra or 0.0),
                            float(max_pmdec or 0.0),
                        )
                        * MAS_TO_RADIANS
                        * years
                        * doppler_factor
                    )
                    angular_only_padding = math.degrees(angular_displacement)
                    finite_distance_padding = math.degrees(
                        math.atan2(angular_displacement, 1.0 - radial_fraction)
                    )
                    padding = max(
                        angular_only_padding,
                        finite_distance_padding,
                    )

            search_radius = min(180.0, radius_degrees + padding + 1e-7)
            chord = 2.0 * math.sin(math.radians(search_radius) / 2.0)
            rows = connection.execute(
                """
                SELECT s.* FROM star_spatial_index i
                JOIN stars s ON s.id=i.id
                WHERE i.min_x<=? AND i.max_x>=?
                  AND i.min_y<=? AND i.max_y>=?
                  AND i.min_z<=? AND i.max_z>=?
                """,
                (
                    cx + chord,
                    cx - chord,
                    cy + chord,
                    cy - chord,
                    cz + chord,
                    cz - chord,
                ),
            ).fetchall()

        found: list[tuple[float, StellarObject]] = []
        for row in rows:
            star = _row_to_star(row)
            if max_magnitude is not None and (
                star.g_magnitude is None or star.g_magnitude > max_magnitude
            ):
                continue

            position = (
                star.coordinates_at_tcb_jyear(observation_epoch_jyear)
                if observation_epoch_jyear is not None
                else star.catalog_coordinates
            )
            pra = position.right_ascension_hours * math.pi / 12.0
            pdec = math.radians(position.declination_degrees)
            px = math.cos(pdec) * math.cos(pra)
            py = math.cos(pdec) * math.sin(pra)
            pz = math.sin(pdec)

            dot = cx * px + cy * py + cz * pz
            cross = math.sqrt(
                (cy * pz - cz * py) ** 2 + (cz * px - cx * pz) ** 2 + (cx * py - cy * px) ** 2
            )
            separation = math.degrees(math.atan2(cross, max(-1.0, min(1.0, dot))))
            if separation <= radius_degrees:
                found.append((separation, star))

        found.sort(key=lambda pair: (pair[0], pair[1].source_id))
        selected = found if limit is None else found[:limit]
        return [star for _, star in selected]


def create_catalog_database(
    database_path: str | Path,
    records: Iterable[StellarObject],
    *,
    metadata: dict[str, str] | None = None,
    replace: bool = False,
) -> int:
    path = Path(database_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not replace:
        raise FileExistsError(f"Catalog already exists: {path}; pass replace=True to replace it.")

    fd, name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".building",
        dir=path.parent,
    )
    os.close(fd)
    temporary_path = Path(name)
    connection: sqlite3.Connection | None = sqlite3.connect(temporary_path)

    try:
        connection.executescript(
            """
            CREATE TABLE stars (
                id INTEGER PRIMARY KEY,
                source_id INTEGER NOT NULL UNIQUE,
                ra_deg REAL NOT NULL,
                dec_deg REAL NOT NULL,
                g_mag REAL,
                bp_mag REAL,
                rp_mag REAL,
                pmra REAL,
                pmdec REAL,
                parallax REAL,
                radial_velocity_km_per_s REAL,
                astrometric_radial_velocity_km_per_s REAL,
                ruwe REAL,
                astrometric_gof_al REAL,
                astrometric_params INTEGER,
                unreliable_astrometry INTEGER,
                reference_epoch_jyear REAL NOT NULL
            );
            CREATE VIRTUAL TABLE star_spatial_index USING rtree(
                id, min_x, max_x, min_y, max_y, min_z, max_z
            );
            CREATE TABLE catalog_metadata(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE INDEX stars_source_id_idx ON stars(source_id);
            """
        )

        count = 0
        for item in records:
            ra = math.radians(item.right_ascension_degrees)
            dec = math.radians(item.declination_degrees)
            x = math.cos(dec) * math.cos(ra)
            y = math.cos(dec) * math.sin(ra)
            z = math.sin(dec)

            cursor = connection.execute(
                """
                INSERT INTO stars(
                    source_id, ra_deg, dec_deg, g_mag, bp_mag, rp_mag,
                    pmra, pmdec, parallax, radial_velocity_km_per_s,
                    astrometric_radial_velocity_km_per_s, ruwe,
                    astrometric_gof_al, astrometric_params,
                    unreliable_astrometry, reference_epoch_jyear
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    item.source_id,
                    item.right_ascension_degrees,
                    item.declination_degrees,
                    item.g_magnitude,
                    item.bp_magnitude,
                    item.rp_magnitude,
                    item.proper_motion_ra_mas_per_year,
                    item.proper_motion_dec_mas_per_year,
                    item.parallax_mas,
                    item.radial_velocity_km_per_s,
                    item.astrometric_radial_velocity_km_per_s,
                    item.ruwe,
                    item.astrometric_gof_al,
                    item.astrometric_params,
                    _bool_int(item.unreliable_astrometry),
                    item.reference_epoch_jyear,
                ),
            )
            connection.execute(
                "INSERT INTO star_spatial_index VALUES(?,?,?,?,?,?,?)",
                (cursor.lastrowid, x, x, y, y, z, z),
            )
            count += 1

        values = {
            "catalog": "Gaia DR4 gaia_source",
            "schema_version": "3",
            "reference_epoch": "Per-row ref_epoch, Julian year TCB",
            "coordinate_frame": "Gaia-CRF4 / ICRS-aligned",
            **(metadata or {}),
        }
        connection.executemany(
            "INSERT INTO catalog_metadata VALUES(?,?)",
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


def _bool_int(value: bool | None) -> int | None:
    return None if value is None else int(value)


def _row_to_star(row: sqlite3.Row) -> StellarObject:
    keys = row.keys()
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
        radial_velocity_km_per_s=(
            row["radial_velocity_km_per_s"] if "radial_velocity_km_per_s" in keys else None
        ),
        astrometric_radial_velocity_km_per_s=(
            row["astrometric_radial_velocity_km_per_s"]
            if "astrometric_radial_velocity_km_per_s" in keys
            else None
        ),
        ruwe=row["ruwe"],
        astrometric_gof_al=row["astrometric_gof_al"],
        astrometric_params=row["astrometric_params"],
        unreliable_astrometry=(
            None if row["unreliable_astrometry"] is None else bool(row["unreliable_astrometry"])
        ),
        reference_epoch_jyear=float(row["reference_epoch_jyear"]),
    )
