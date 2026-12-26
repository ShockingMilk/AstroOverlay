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

import numpy as np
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

ASTROMETRIC_ERROR_FIELDS = (
    "ra_error_mas",
    "dec_error_mas",
    "parallax_error_mas",
    "pmra_error_mas_per_year",
    "pmdec_error_mas_per_year",
)
ASTROMETRIC_CORRELATION_FIELDS = (
    "ra_dec_corr",
    "ra_parallax_corr",
    "ra_pmra_corr",
    "ra_pmdec_corr",
    "dec_parallax_corr",
    "dec_pmra_corr",
    "dec_pmdec_corr",
    "parallax_pmra_corr",
    "parallax_pmdec_corr",
    "pmra_pmdec_corr",
)
_CORRELATION_PAIRS = (
    (0, 1),
    (0, 2),
    (0, 3),
    (0, 4),
    (1, 2),
    (1, 3),
    (1, 4),
    (2, 3),
    (2, 4),
    (3, 4),
)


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
class PositionUncertainty:
    """Formal propagated 1-sigma position ellipse in the local tangent plane."""

    covariance_mas2: tuple[tuple[float, float], tuple[float, float]]
    major_axis_mas: float
    minor_axis_mas: float
    position_angle_degrees: float


@dataclass(frozen=True, slots=True)
class StellarObject:
    """A Gaia-derived stellar record at its per-source catalog epoch.

    Gaia proper motions are mu_alpha*cos(dec) and mu_delta, in mas/year.
    Positive parallax enables finite-distance space-motion propagation. Gaia's
    astrometric RV is preferred; a spectroscopic RV is used only when its
    provenance supports systemic motion (or when provenance is absent in a
    legacy record).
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
    # Keep all additions after the historic positional constructor fields.
    radial_velocity_km_per_s: float | None = None
    astrometric_radial_velocity_km_per_s: float | None = None
    ra_error_mas: float | None = None
    dec_error_mas: float | None = None
    parallax_error_mas: float | None = None
    pmra_error_mas_per_year: float | None = None
    pmdec_error_mas_per_year: float | None = None
    ra_dec_corr: float | None = None
    ra_parallax_corr: float | None = None
    ra_pmra_corr: float | None = None
    ra_pmdec_corr: float | None = None
    dec_parallax_corr: float | None = None
    dec_pmra_corr: float | None = None
    dec_pmdec_corr: float | None = None
    parallax_pmra_corr: float | None = None
    parallax_pmdec_corr: float | None = None
    pmra_pmdec_corr: float | None = None
    radial_velocity_origin: str | None = None
    radial_velocity_error_km_per_s: float | None = None
    rv_nb_transits: int | None = None
    rv_invalid_reason: int | None = None
    rv_single_outlier_probability: float | None = None
    has_systemic_rv: bool | None = None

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
        numeric_fields = (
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
            *ASTROMETRIC_ERROR_FIELDS,
            "radial_velocity_error_km_per_s",
            "rv_single_outlier_probability",
        )
        for name in numeric_fields:
            value = getattr(self, name)
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{name} must be finite when supplied.")
        if self.ruwe is not None and self.ruwe < 0:
            raise ValueError("RUWE cannot be negative.")
        for name in ASTROMETRIC_ERROR_FIELDS:
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} cannot be negative.")
        for name in ASTROMETRIC_CORRELATION_FIELDS:
            value = getattr(self, name)
            if value is not None and not -1.0 <= value <= 1.0:
                raise ValueError(f"{name} must be in [-1, 1].")
        for name in ("radial_velocity_km_per_s", "astrometric_radial_velocity_km_per_s"):
            value = getattr(self, name)
            if value is not None and abs(value) >= SPEED_OF_LIGHT_KM_PER_SECOND:
                raise ValueError(f"{name} must have an absolute value below c.")
        if (
            self.radial_velocity_error_km_per_s is not None
            and self.radial_velocity_error_km_per_s < 0
        ):
            raise ValueError("radial_velocity_error_km_per_s cannot be negative.")
        if (
            self.rv_single_outlier_probability is not None
            and not 0 <= self.rv_single_outlier_probability <= 1
        ):
            raise ValueError("rv_single_outlier_probability must be in [0, 1].")
        if self.rv_nb_transits is not None and self.rv_nb_transits < 0:
            raise ValueError("rv_nb_transits cannot be negative.")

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
        """Select the Gaia astrometric RV, else only a systemic-quality measured RV."""
        if self.astrometric_radial_velocity_km_per_s is not None:
            return self.astrometric_radial_velocity_km_per_s
        if self.radial_velocity_km_per_s is None:
            return None
        # Compatibility for old schema-v2/v3 records: no provenance was stored.
        if self.radial_velocity_origin is None and self.has_systemic_rv is None:
            return self.radial_velocity_km_per_s
        if self.rv_invalid_reason not in (None, 0):
            return None
        origin = (self.radial_velocity_origin or "").strip().lower().replace("-", "_")
        if self.has_systemic_rv is True:
            return self.radial_velocity_km_per_s
        if self.has_systemic_rv is False and origin not in {"single_star", "single_source"}:
            return None
        if origin in {"single_star", "single_source"}:
            return self.radial_velocity_km_per_s
        return None

    @property
    def astrometric_covariance(self) -> tuple[tuple[float, ...], ...] | None:
        """Return the 5x5 Gaia covariance in [ra*, dec, parallax, pmra, pmdec] units."""
        errors = [getattr(self, field) for field in ASTROMETRIC_ERROR_FIELDS]
        correlations = [getattr(self, field) for field in ASTROMETRIC_CORRELATION_FIELDS]
        if any(value is None for value in errors + correlations):
            return None
        sigma = np.asarray(errors, dtype=float)
        covariance = np.diag(sigma * sigma)
        for rho, (i, j) in zip(correlations, _CORRELATION_PAIRS, strict=True):
            covariance[i, j] = covariance[j, i] = sigma[i] * sigma[j] * float(rho)
        # Reject materially non-PSD inputs; tolerate tiny floating-point negatives.
        covariance_scale = max(float(np.max(np.diag(covariance))), 1e-30)
        if np.linalg.eigvalsh(covariance).min() < -1e-10 * covariance_scale:
            return None
        return tuple(tuple(float(value) for value in row) for row in covariance)

    @property
    def catalog_coordinates(self) -> EquatorialCoordinate:
        return EquatorialCoordinate(self.right_ascension_degrees / 15.0, self.declination_degrees)

    def coordinates_at(self, observed_at: datetime) -> EquatorialCoordinate:
        """Propagate the barycentric catalog direction to an observation epoch."""
        return self.coordinates_at_tcb_jyear(utc_to_tcb_jyear(observed_at))

    def coordinates_at_tcb_jyear(self, observation_epoch_jyear: float) -> EquatorialCoordinate:
        """Propagate to an already-converted observation epoch in Julian-year TCB."""
        if not math.isfinite(observation_epoch_jyear):
            raise ValueError("observation_epoch_jyear must be finite.")
        if not self.has_full_proper_motion:
            return self.catalog_coordinates
        years = observation_epoch_jyear - self.reference_epoch_jyear
        ra, dec = math.radians(self.right_ascension_degrees), math.radians(self.declination_degrees)
        cos_dec = math.cos(dec)
        direction = (cos_dec * math.cos(ra), cos_dec * math.sin(ra), math.sin(dec))
        east = (-math.sin(ra), math.cos(ra), 0.0)
        north = (-math.sin(dec) * math.cos(ra), -math.sin(dec) * math.sin(ra), cos_dec)
        pmra = self.proper_motion_ra_mas_per_year or 0.0
        pmdec = self.proper_motion_dec_mas_per_year or 0.0
        angular_velocity = tuple(
            MAS_TO_RADIANS * (pmra * east[i] + pmdec * north[i]) for i in range(3)
        )
        if self.parallax_mas is not None and self.parallax_mas > 0:
            distance_pc = 1000.0 / self.parallax_mas
            radial_velocity = self.effective_radial_velocity_km_per_s or 0.0
            doppler = 1.0 / (1.0 - radial_velocity / SPEED_OF_LIGHT_KM_PER_SECOND)
            radial_pc_year = radial_velocity * KM_PER_SECOND_TO_PARSEC_PER_YEAR
            moved = tuple(
                distance_pc * direction[i]
                + years
                * (
                    distance_pc * doppler * angular_velocity[i]
                    + radial_pc_year * doppler * direction[i]
                )
                for i in range(3)
            )
        else:
            angular_rate = math.hypot(pmra, pmdec) * MAS_TO_RADIANS
            if angular_rate == 0:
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
        return EquatorialCoordinate(
            math.degrees(math.atan2(y, x)) % 360.0 / 15.0,
            math.degrees(math.atan2(z, math.hypot(x, y))),
        )

    def propagated_position_uncertainty(
        self, observation_epoch_jyear: float
    ) -> PositionUncertainty | None:
        """Numerically propagate Gaia's 5D covariance into a 2D tangent-plane ellipse.

        The finite-difference Jacobian follows this class's nonlinear space-motion
        model, including parallax and selected radial perspective. This is formal
        catalog covariance only, not a complete apparent-place uncertainty budget.
        """
        covariance = self.astrometric_covariance
        if covariance is None or not self.has_full_proper_motion:
            return None
        steps = np.asarray((0.1, 0.1, 0.01, 0.01, 0.01), dtype=float)
        jacobian = np.zeros((2, 5), dtype=float)
        central = self.coordinates_at_tcb_jyear(observation_epoch_jyear)
        for index, step in enumerate(steps):
            # The propagation model intentionally switches to angular-only motion
            # for non-positive parallax; do not finite-difference across that
            # discontinuity and manufacture a spurious distance sensitivity.
            if index == 2 and (self.parallax_mas is None or self.parallax_mas <= 0):
                continue
            if index == 2 and self.parallax_mas <= step:
                step = self.parallax_mas * 0.25
            plus = self._perturbed_astrometry(index, step)
            minus = self._perturbed_astrometry(index, -step)
            p = plus.coordinates_at_tcb_jyear(observation_epoch_jyear)
            m = minus.coordinates_at_tcb_jyear(observation_epoch_jyear)
            jacobian[:, index] = _tangent_offset_mas(central, p) - _tangent_offset_mas(central, m)
            jacobian[:, index] /= 2.0 * step
        propagated = jacobian @ np.asarray(covariance) @ jacobian.T
        propagated = (propagated + propagated.T) / 2.0
        eigvals, eigvecs = np.linalg.eigh(propagated)
        eigvals = np.maximum(eigvals, 0.0)
        order = np.argsort(eigvals)[::-1]
        major, minor = (math.sqrt(float(eigvals[i])) for i in order)
        vector = eigvecs[:, order[0]]
        angle = math.degrees(math.atan2(float(vector[0]), float(vector[1]))) % 180.0
        matrix = tuple(tuple(float(v) for v in row) for row in propagated)
        return PositionUncertainty(matrix, major, minor, angle)

    def _perturbed_astrometry(self, index: int, delta: float) -> StellarObject:
        values = {
            "right_ascension_degrees": self.right_ascension_degrees,
            "declination_degrees": self.declination_degrees,
            "parallax_mas": self.parallax_mas,
            "proper_motion_ra_mas_per_year": self.proper_motion_ra_mas_per_year,
            "proper_motion_dec_mas_per_year": self.proper_motion_dec_mas_per_year,
        }
        if index in (0, 1):
            ra, dec = (
                math.radians(self.right_ascension_degrees),
                math.radians(self.declination_degrees),
            )
            direction = np.asarray(
                (math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec))
            )
            east = np.asarray((-math.sin(ra), math.cos(ra), 0.0))
            north = np.asarray(
                (-math.sin(dec) * math.cos(ra), -math.sin(dec) * math.sin(ra), math.cos(dec))
            )
            tangent = east if index == 0 else north
            moved = direction + tangent * (delta * MAS_TO_RADIANS)
            moved /= np.linalg.norm(moved)
            values["right_ascension_degrees"] = math.degrees(math.atan2(moved[1], moved[0])) % 360.0
            values["declination_degrees"] = math.degrees(
                math.atan2(moved[2], math.hypot(moved[0], moved[1]))
            )
        elif index == 2:
            values["parallax_mas"] = (self.parallax_mas or 0.0) + delta
        elif index == 3:
            values["proper_motion_ra_mas_per_year"] = self.proper_motion_ra_mas_per_year + delta
        else:
            values["proper_motion_dec_mas_per_year"] = self.proper_motion_dec_mas_per_year + delta
        return _copy_star(self, **values)


# Tangent-plane offsets are east (RA*) and north (Dec), in milliarcseconds.
def _tangent_offset_mas(origin: EquatorialCoordinate, target: EquatorialCoordinate) -> np.ndarray:
    ra0, dec0 = (
        math.radians(origin.right_ascension_hours * 15),
        math.radians(origin.declination_degrees),
    )
    ra1, dec1 = (
        math.radians(target.right_ascension_hours * 15),
        math.radians(target.declination_degrees),
    )
    u = np.asarray((math.cos(dec0) * math.cos(ra0), math.cos(dec0) * math.sin(ra0), math.sin(dec0)))
    east = np.asarray((-math.sin(ra0), math.cos(ra0), 0.0))
    north = np.asarray(
        (-math.sin(dec0) * math.cos(ra0), -math.sin(dec0) * math.sin(ra0), math.cos(dec0))
    )
    v = np.asarray((math.cos(dec1) * math.cos(ra1), math.cos(dec1) * math.sin(ra1), math.sin(dec1)))
    dot = float(np.clip(np.dot(u, v), -1.0, 1.0))
    angle = math.atan2(float(np.linalg.norm(np.cross(u, v))), dot)
    tangent = v - dot * u
    norm = float(np.linalg.norm(tangent))
    if norm:
        tangent *= angle / norm
    return np.asarray((np.dot(tangent, east), np.dot(tangent, north))) / MAS_TO_RADIANS


def _copy_star(star: StellarObject, **changes) -> StellarObject:
    values = {field: getattr(star, field) for field in star.__dataclass_fields__}
    values.update(changes)
    return StellarObject(**values)


class SQLiteStarCatalog:
    """Read-only SQLite catalog with a 3-D unit-sphere R*Tree (schema v2-v4)."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path).expanduser()
        if not self.database_path.is_file():
            raise FileNotFoundError(f"Star catalog database does not exist: {self.database_path}")
        self._columns: set[str] = set()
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
                    "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
                )
            }
            if not {"stars", "star_spatial_index", "catalog_metadata"} <= tables:
                raise ValueError("File is not a supported AstroOverlay stellar catalog.")
            self._columns = {row[1] for row in connection.execute("PRAGMA table_info(stars)")}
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
            if not required <= self._columns:
                raise ValueError(
                    "Catalog schema is outdated. Rebuild it from the Gaia CSV with --replace."
                )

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
                "SELECT * FROM stars WHERE source_id=?", (source_id,)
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
        epoch = utc_to_tcb_jyear(observed_at) if observed_at is not None else None
        ra, dec = (
            center.right_ascension_hours * math.pi / 12,
            math.radians(center.declination_degrees),
        )
        cx, cy, cz = math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)
        with self._connect() as connection:
            # Padding uses the largest absolute RV from either stored Gaia field,
            # deliberately conservative even if provenance later excludes it.
            if {
                "radial_velocity_km_per_s",
                "astrometric_radial_velocity_km_per_s",
            } <= self._columns:
                per_row_max_rv = (
                    "MAX(ABS(COALESCE(astrometric_radial_velocity_km_per_s,0.0)), "
                    "ABS(COALESCE(radial_velocity_km_per_s,0.0)))"
                )
                radial_columns = (
                    f"MAX({per_row_max_rv}), "
                    f"MAX(CASE WHEN parallax>0 THEN {per_row_max_rv}*parallax ELSE 0 END)"
                )
            else:
                radial_columns = "0.0, 0.0"
            aggregate = connection.execute(
                "SELECT MAX(ABS(pmra)),MAX(ABS(pmdec)),MIN(reference_epoch_jyear),"
                f"MAX(reference_epoch_jyear),{radial_columns} FROM stars"
            ).fetchone()
            max_pmra, max_pmdec, min_epoch, max_epoch, max_rv, max_rv_parallax = aggregate
            padding = 0.0
            if (
                epoch is not None
                and min_epoch is not None
                and (max_pmra is not None or max_pmdec is not None)
            ):
                years = max(abs(epoch - float(min_epoch)), abs(epoch - float(max_epoch)))
                radial_fraction = (
                    float(max_rv_parallax or 0) * KM_PER_SECOND_TO_PARSEC_PER_YEAR * years / 1000
                )
                if radial_fraction >= 1:
                    padding = 180.0
                else:
                    speed = float(max_rv or 0)
                    doppler = 1 / (1 - speed / SPEED_OF_LIGHT_KM_PER_SECOND)
                    angular = (
                        math.hypot(float(max_pmra or 0), float(max_pmdec or 0))
                        * MAS_TO_RADIANS
                        * years
                        * doppler
                    )
                    padding = max(
                        math.degrees(angular),
                        math.degrees(math.atan2(angular, 1 - radial_fraction)),
                    )
            search_radius = min(180.0, radius_degrees + padding + 1e-7)
            chord = 2 * math.sin(math.radians(search_radius) / 2)
            rows = connection.execute(
                """SELECT s.* FROM star_spatial_index i JOIN stars s ON s.id=i.id
                WHERE i.min_x<=? AND i.max_x>=?
                AND i.min_y<=? AND i.max_y>=?
                AND i.min_z<=? AND i.max_z>=?""",
                (cx + chord, cx - chord, cy + chord, cy - chord, cz + chord, cz - chord),
            ).fetchall()
        found: list[tuple[float, StellarObject]] = []
        for row in rows:
            item = _row_to_star(row)
            if max_magnitude is not None and (
                item.g_magnitude is None or item.g_magnitude > max_magnitude
            ):
                continue
            pos = (
                item.coordinates_at_tcb_jyear(epoch)
                if epoch is not None
                else item.catalog_coordinates
            )
            pra, pdec = (
                pos.right_ascension_hours * math.pi / 12,
                math.radians(pos.declination_degrees),
            )
            px, py, pz = (
                math.cos(pdec) * math.cos(pra),
                math.cos(pdec) * math.sin(pra),
                math.sin(pdec),
            )
            dot = cx * px + cy * py + cz * pz
            cross = math.sqrt(
                (cy * pz - cz * py) ** 2 + (cz * px - cx * pz) ** 2 + (cx * py - cy * px) ** 2
            )
            separation = math.degrees(math.atan2(cross, max(-1.0, min(1.0, dot))))
            if separation <= radius_degrees:
                found.append((separation, item))
        found.sort(key=lambda pair: (pair[0], pair[1].source_id))
        return [item for _, item in (found if limit is None else found[:limit])]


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
    temporary = Path(name)
    connection: sqlite3.Connection | None = sqlite3.connect(temporary)
    base_columns = [
        "source_id",
        "ra_deg",
        "dec_deg",
        "g_mag",
        "bp_mag",
        "rp_mag",
        "pmra",
        "pmdec",
        "parallax",
        "radial_velocity_km_per_s",
        "astrometric_radial_velocity_km_per_s",
        "ruwe",
        "astrometric_gof_al",
        "astrometric_params",
        "unreliable_astrometry",
        "reference_epoch_jyear",
    ]
    extra_columns = [
        *ASTROMETRIC_ERROR_FIELDS,
        *ASTROMETRIC_CORRELATION_FIELDS,
        "radial_velocity_origin",
        "radial_velocity_error_km_per_s",
        "rv_nb_transits",
        "rv_invalid_reason",
        "rv_single_outlier_probability",
        "has_systemic_rv",
    ]
    definitions = {
        "source_id": "INTEGER NOT NULL UNIQUE",
        "ra_deg": "REAL NOT NULL",
        "dec_deg": "REAL NOT NULL",
        "g_mag": "REAL",
        "bp_mag": "REAL",
        "rp_mag": "REAL",
        "pmra": "REAL",
        "pmdec": "REAL",
        "parallax": "REAL",
        "radial_velocity_km_per_s": "REAL",
        "astrometric_radial_velocity_km_per_s": "REAL",
        "ruwe": "REAL",
        "astrometric_gof_al": "REAL",
        "astrometric_params": "INTEGER",
        "unreliable_astrometry": "INTEGER",
        "reference_epoch_jyear": "REAL NOT NULL",
        **{field: "REAL" for field in ASTROMETRIC_ERROR_FIELDS},
        **{field: "REAL" for field in ASTROMETRIC_CORRELATION_FIELDS},
        "radial_velocity_origin": "TEXT",
        "radial_velocity_error_km_per_s": "REAL",
        "rv_nb_transits": "INTEGER",
        "rv_invalid_reason": "INTEGER",
        "rv_single_outlier_probability": "REAL",
        "has_systemic_rv": "INTEGER",
    }
    try:
        connection.execute(
            "CREATE TABLE stars (id INTEGER PRIMARY KEY, "
            + ",".join(f"{c} {definitions[c]}" for c in base_columns + extra_columns)
            + ")"
        )
        connection.executescript(
            """
            CREATE VIRTUAL TABLE star_spatial_index
            USING rtree(id, min_x, max_x, min_y, max_y, min_z, max_z);

            CREATE TABLE catalog_metadata(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE INDEX stars_source_id_idx ON stars(source_id);
            """
        )
        insert_columns = base_columns + extra_columns
        placeholders = ",".join("?" for _ in insert_columns)
        count = 0
        for item in records:
            ra, dec = (
                math.radians(item.right_ascension_degrees),
                math.radians(item.declination_degrees),
            )
            x, y, z = math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)
            values = [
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
            ]
            values.extend(
                getattr(item, field)
                for field in ASTROMETRIC_ERROR_FIELDS + ASTROMETRIC_CORRELATION_FIELDS
            )
            values.extend(
                (
                    item.radial_velocity_origin,
                    item.radial_velocity_error_km_per_s,
                    item.rv_nb_transits,
                    item.rv_invalid_reason,
                    item.rv_single_outlier_probability,
                    _bool_int(item.has_systemic_rv),
                )
            )
            cursor = connection.execute(
                f"INSERT INTO stars({','.join(insert_columns)}) VALUES({placeholders})", values
            )
            connection.execute(
                "INSERT INTO star_spatial_index VALUES(?,?,?,?,?,?,?)",
                (cursor.lastrowid, x, x, y, y, z, z),
            )
            count += 1
        values = {
            "catalog": "Gaia DR4 gaia_source",
            "schema_version": "4",
            "reference_epoch": "Per-row ref_epoch, Julian year TCB",
            "coordinate_frame": "Gaia-CRF4 / ICRS-aligned",
            **(metadata or {}),
        }
        connection.executemany("INSERT INTO catalog_metadata VALUES(?,?)", sorted(values.items()))
        connection.commit()
        connection.close()
        connection = None
        os.replace(temporary, path)
        return count
    except Exception:
        if connection is not None:
            connection.rollback()
            connection.close()
        temporary.unlink(missing_ok=True)
        raise


def _bool_int(value: bool | None) -> int | None:
    return None if value is None else int(value)


def _row_to_star(row: sqlite3.Row) -> StellarObject:
    keys = set(row.keys())
    values = {
        "source_id": int(row["source_id"]),
        "right_ascension_degrees": float(row["ra_deg"]),
        "declination_degrees": float(row["dec_deg"]),
        "g_magnitude": row["g_mag"],
        "bp_magnitude": row["bp_mag"],
        "rp_magnitude": row["rp_mag"],
        "proper_motion_ra_mas_per_year": row["pmra"],
        "proper_motion_dec_mas_per_year": row["pmdec"],
        "parallax_mas": row["parallax"],
        "radial_velocity_km_per_s": row["radial_velocity_km_per_s"]
        if "radial_velocity_km_per_s" in keys
        else None,
        "astrometric_radial_velocity_km_per_s": row["astrometric_radial_velocity_km_per_s"]
        if "astrometric_radial_velocity_km_per_s" in keys
        else None,
        "ruwe": row["ruwe"],
        "astrometric_gof_al": row["astrometric_gof_al"],
        "astrometric_params": row["astrometric_params"],
        "unreliable_astrometry": None
        if row["unreliable_astrometry"] is None
        else bool(row["unreliable_astrometry"]),
        "reference_epoch_jyear": float(row["reference_epoch_jyear"]),
    }
    for field in ASTROMETRIC_ERROR_FIELDS + ASTROMETRIC_CORRELATION_FIELDS:
        if field in keys:
            values[field] = row[field]
    for field in (
        "radial_velocity_origin",
        "radial_velocity_error_km_per_s",
        "rv_nb_transits",
        "rv_invalid_reason",
        "rv_single_outlier_probability",
    ):
        if field in keys:
            values[field] = row[field]
    if "has_systemic_rv" in keys:
        values["has_systemic_rv"] = (
            None if row["has_systemic_rv"] is None else bool(row["has_systemic_rv"])
        )
    return StellarObject(**values)
