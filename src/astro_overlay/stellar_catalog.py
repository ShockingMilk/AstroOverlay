"""Offline stellar catalog models, TCB-aware proper motion, and SQLite lookup."""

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


@lru_cache(maxsize=1)
def _timescale():
    return load.timescale(builtin=True)


def utc_to_tcb_jyear(observed_at: datetime) -> float:
    """Convert an aware datetime to Julian year TCB using bundled Skyfield data."""
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("observed_at must be timezone-aware.")
    t = _timescale().from_datetime(observed_at.astimezone(UTC))
    jd_tdb = float(t.tdb)
    jd_tcb = (jd_tdb - TCB_LB * TCB_T0_JD - TDB0_SECONDS / 86400.0) / (1.0 - TCB_LB)
    return 2000.0 + (jd_tcb - J2000_JD) / JULIAN_YEAR_DAYS


@dataclass(frozen=True, slots=True)
class StellarObject:
    """A Gaia-derived stellar record at its per-source catalog epoch."""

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
            "astrometric_gof_al",
        ):
            value = getattr(self, name)
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{name} must be finite when supplied.")
        if self.ruwe is not None and self.ruwe < 0:
            raise ValueError("RUWE cannot be negative.")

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
    def catalog_coordinates(self) -> EquatorialCoordinate:
        return EquatorialCoordinate(self.right_ascension_degrees / 15.0, self.declination_degrees)

    def coordinates_at(self, observed_at: datetime) -> EquatorialCoordinate:
        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware.")
        if not self.has_full_proper_motion:
            return self.catalog_coordinates
        years = utc_to_tcb_jyear(observed_at) - self.reference_epoch_jyear
        ra, dec = math.radians(self.right_ascension_degrees), math.radians(self.declination_degrees)
        cd = math.cos(dec)
        pos = [cd * math.cos(ra), cd * math.sin(ra), math.sin(dec)]
        east = [-math.sin(ra), math.cos(ra), 0.0]
        north = [-math.sin(dec) * math.cos(ra), -math.sin(dec) * math.sin(ra), cd]
        pmra = self.proper_motion_ra_mas_per_year or 0.0
        pmdec = self.proper_motion_dec_mas_per_year or 0.0
        scale = years * MAS_TO_RADIANS
        moved = [pos[i] + scale * (pmra * east[i] + pmdec * north[i]) for i in range(3)]
        norm = math.sqrt(sum(v * v for v in moved))
        x, y, z = (v / norm for v in moved)
        return EquatorialCoordinate(
            math.degrees(math.atan2(y, x)) % 360.0 / 15.0,
            math.degrees(math.asin(max(-1.0, min(1.0, z)))),
        )


class SQLiteStarCatalog:
    """Read-only SQLite catalog with a 3-D unit-sphere R*Tree."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path).expanduser()
        if not self.database_path.is_file():
            raise FileNotFoundError(f"Star catalog database does not exist: {self.database_path}")
        self._validate_schema()

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(f"{self.database_path.resolve().as_uri()}?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        return c

    def _validate_schema(self) -> None:
        with self._connect() as c:
            tables = {
                r[0]
                for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")
            }
            if not {"stars", "star_spatial_index", "catalog_metadata"} <= tables:
                raise ValueError("File is not a supported AstroOverlay stellar catalog.")
            columns = {r[1] for r in c.execute("PRAGMA table_info(stars)")}
            if not {"astrometric_params", "astrometric_gof_al", "reference_epoch_jyear"} <= columns:
                raise ValueError(
                    "Catalog schema is outdated. Rebuild it from the Gaia CSV with --replace."
                )

    @property
    def star_count(self) -> int:
        with self._connect() as c:
            return int(c.execute("SELECT COUNT(*) FROM stars").fetchone()[0])

    @property
    def metadata(self) -> dict[str, str]:
        with self._connect() as c:
            return {
                str(r["key"]): str(r["value"])
                for r in c.execute("SELECT key,value FROM catalog_metadata")
            }

    def get(self, source_id: int) -> StellarObject | None:
        with self._connect() as c:
            row = c.execute("SELECT * FROM stars WHERE source_id=?", (source_id,)).fetchone()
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
        ra, dec = (
            center.right_ascension_hours * math.pi / 12,
            math.radians(center.declination_degrees),
        )
        cx, cy, cz = math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)
        with self._connect() as c:
            maxra, maxdec, minepoch, maxepoch = c.execute(
                
                    "SELECT MAX(ABS(pmra)), MAX(ABS(pmdec)), "
                    "MIN(reference_epoch_jyear), MAX(reference_epoch_jyear) "
                    "FROM stars"
                
            ).fetchone()
            padding = 0.0
            if observed_at is not None and (maxra is not None or maxdec is not None):
                epoch = utc_to_tcb_jyear(observed_at)
                years = max(abs(epoch - float(minepoch)), abs(epoch - float(maxepoch)))
                padding = math.hypot(maxra or 0.0, maxdec or 0.0) * years / 3_600_000.0
            search_radius = min(180.0, radius_degrees + padding + 1e-7)
            chord = 2 * math.sin(math.radians(search_radius) / 2)
            rows = c.execute(
                """SELECT s.* FROM star_spatial_index i JOIN stars s ON s.id=i.id
                WHERE i.min_x<=? AND i.max_x>=? AND i.min_y<=? AND i.max_y>=?
                AND i.min_z<=? AND i.max_z>=?""",
                (cx + chord, cx - chord, cy + chord, cy - chord, cz + chord, cz - chord),
            ).fetchall()
        found: list[tuple[float, StellarObject]] = []
        for row in rows:
            star = _row_to_star(row)
            if max_magnitude is not None and (
                star.g_magnitude is None or star.g_magnitude > max_magnitude
            ):
                continue
            p = star.coordinates_at(observed_at) if observed_at else star.catalog_coordinates
            pra, pdec = p.right_ascension_hours * math.pi / 12, math.radians(p.declination_degrees)
            px, py, pz = (
                math.cos(pdec) * math.cos(pra),
                math.cos(pdec) * math.sin(pra),
                math.sin(pdec),
            )
            dot = cx * px + cy * py + cz * pz
            cross = math.sqrt(
                (cy * pz - cz * py) ** 2 + (cz * px - cx * pz) ** 2 + (cx * py - cy * px) ** 2
            )
            sep = math.degrees(math.atan2(cross, max(-1.0, min(1.0, dot))))
            if sep <= radius_degrees:
                found.append((sep, star))
        found.sort(key=lambda pair: (pair[0], pair[1].source_id))
        return [s for _, s in (found if limit is None else found[:limit])]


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
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".building", dir=path.parent)
    os.close(fd)
    temp = Path(name)
    conn: sqlite3.Connection | None = sqlite3.connect(temp)
    try:
        conn.executescript("""CREATE TABLE stars (
            id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL UNIQUE,
            ra_deg REAL NOT NULL, dec_deg REAL NOT NULL, g_mag REAL, bp_mag REAL, rp_mag REAL,
            pmra REAL, pmdec REAL, parallax REAL, ruwe REAL, astrometric_gof_al REAL,
            astrometric_params INTEGER, unreliable_astrometry INTEGER,
            reference_epoch_jyear REAL NOT NULL);
            CREATE VIRTUAL TABLE star_spatial_index USING rtree(
                id, min_x, max_x, min_y, max_y, min_z, max_z
            );
            CREATE TABLE catalog_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE INDEX stars_source_id_idx ON stars(source_id);""")
        count = 0
        for s in records:
            ra, dec = math.radians(s.right_ascension_degrees), math.radians(s.declination_degrees)
            x, y, z = math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)
            cur = conn.execute(
                """INSERT INTO stars(source_id,ra_deg,dec_deg,g_mag,bp_mag,rp_mag,
                pmra,pmdec,parallax,ruwe,astrometric_gof_al,astrometric_params,
                unreliable_astrometry,reference_epoch_jyear) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    s.source_id,
                    s.right_ascension_degrees,
                    s.declination_degrees,
                    s.g_magnitude,
                    s.bp_magnitude,
                    s.rp_magnitude,
                    s.proper_motion_ra_mas_per_year,
                    s.proper_motion_dec_mas_per_year,
                    s.parallax_mas,
                    s.ruwe,
                    s.astrometric_gof_al,
                    s.astrometric_params,
                    _bool_int(s.unreliable_astrometry),
                    s.reference_epoch_jyear,
                ),
            )
            conn.execute(
                "INSERT INTO star_spatial_index VALUES(?,?,?,?,?,?,?)",
                (cur.lastrowid, x, x, y, y, z, z),
            )
            count += 1
        values = {
            "catalog": "Gaia DR4 gaia_source",
            "schema_version": "2",
            "reference_epoch": "Per-row ref_epoch, Julian year TCB",
            "coordinate_frame": "Gaia-CRF4 / ICRS-aligned",
            **(metadata or {}),
        }
        conn.executemany("INSERT INTO catalog_metadata VALUES(?,?)", sorted(values.items()))
        conn.commit()
        conn.close()
        conn = None
        os.replace(temp, path)
        return count
    except Exception:
        if conn is not None:
            conn.rollback()
            conn.close()
        temp.unlink(missing_ok=True)
        raise


def _bool_int(value: bool | None) -> int | None:
    return None if value is None else int(value)


def _row_to_star(r: sqlite3.Row) -> StellarObject:
    return StellarObject(
        source_id=int(r["source_id"]),
        right_ascension_degrees=float(r["ra_deg"]),
        declination_degrees=float(r["dec_deg"]),
        g_magnitude=r["g_mag"],
        bp_magnitude=r["bp_mag"],
        rp_magnitude=r["rp_mag"],
        proper_motion_ra_mas_per_year=r["pmra"],
        proper_motion_dec_mas_per_year=r["pmdec"],
        parallax_mas=r["parallax"],
        ruwe=r["ruwe"],
        astrometric_gof_al=r["astrometric_gof_al"],
        astrometric_params=r["astrometric_params"],
        unreliable_astrometry=None
        if r["unreliable_astrometry"] is None
        else bool(r["unreliable_astrometry"]),
        reference_epoch_jyear=float(r["reference_epoch_jyear"]),
    )
