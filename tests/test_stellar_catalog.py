import math
import sqlite3
from datetime import UTC, datetime

import numpy as np
import pytest
from skyfield.api import SSB, load
from skyfield.api import Star as SkyfieldStar

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import (
    SQLiteStarCatalog,
    StellarObject,
    create_catalog_database,
    utc_to_tcb_jyear,
)


def star(source_id, ra, dec, **kwargs):
    return StellarObject(source_id, ra, dec, **kwargs)


def angular_separation_degrees(first, second):
    ra1 = math.radians(first.right_ascension_hours * 15.0)
    dec1 = math.radians(first.declination_degrees)
    ra2 = math.radians(second.right_ascension_hours * 15.0)
    dec2 = math.radians(second.declination_degrees)
    dot = math.sin(dec1) * math.sin(dec2) + math.cos(dec1) * math.cos(dec2) * math.cos(ra1 - ra2)
    return math.degrees(math.acos(max(-1.0, min(1.0, dot))))


def full_covariance_kwargs():
    return {
        "ra_error_mas": 0.2,
        "dec_error_mas": 0.3,
        "parallax_error_mas": 0.1,
        "pmra_error_mas_per_year": 0.4,
        "pmdec_error_mas_per_year": 0.5,
        "ra_dec_corr": 0.1,
        "ra_parallax_corr": 0.05,
        "ra_pmra_corr": -0.1,
        "ra_pmdec_corr": 0.0,
        "dec_parallax_corr": 0.02,
        "dec_pmra_corr": 0.1,
        "dec_pmdec_corr": -0.05,
        "parallax_pmra_corr": 0.03,
        "parallax_pmdec_corr": 0.01,
        "pmra_pmdec_corr": 0.2,
    }


def test_gaia_id_is_release_namespaced():
    assert star(123, 10, 20).object_id == "gaia_dr4:123"


def test_missing_and_partial_proper_motion_do_not_invent_motion():
    observed_at = datetime(2027, 7, 2, 9, tzinfo=UTC)
    missing = star(1, 15, -20)
    partial = star(2, 15, -20, proper_motion_ra_mas_per_year=10.0)
    assert missing.proper_motion_status == "unavailable"
    assert partial.proper_motion_status == "partial"
    assert missing.coordinates_at(observed_at) == missing.catalog_coordinates
    assert partial.coordinates_at(observed_at) == partial.catalog_coordinates


def test_utc_to_tcb_conversion_is_timezone_independent():
    a = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)
    b = datetime.fromisoformat("2026-12-17T10:00:00-08:00")
    assert utc_to_tcb_jyear(a) == pytest.approx(utc_to_tcb_jyear(b), abs=1e-12)


def test_per_record_reference_epoch_controls_proper_motion():
    observed_at = datetime(2027, 7, 2, 9, tzinfo=UTC)
    epoch = utc_to_tcb_jyear(observed_at)
    first = star(
        1,
        10,
        0,
        proper_motion_ra_mas_per_year=360000,
        proper_motion_dec_mas_per_year=0,
        reference_epoch_jyear=epoch - 1,
    )
    second = star(
        2,
        10,
        0,
        proper_motion_ra_mas_per_year=360000,
        proper_motion_dec_mas_per_year=0,
        reference_epoch_jyear=epoch - 2,
    )
    assert (
        second.coordinates_at(observed_at).right_ascension_hours
        > first.coordinates_at(observed_at).right_ascension_hours
    )


def test_proper_motion_wraps_ra_and_handles_poles():
    observed_at = datetime(2027, 7, 2, 9, tzinfo=UTC)
    item = star(
        1, 359.999, 0, proper_motion_ra_mas_per_year=10000, proper_motion_dec_mas_per_year=0
    )
    pole = star(
        2, 120, 89.999, proper_motion_ra_mas_per_year=1000, proper_motion_dec_mas_per_year=-500
    )
    assert 0 <= item.coordinates_at(observed_at).right_ascension_hours < 24
    assert -90 <= pole.coordinates_at(observed_at).declination_degrees <= 90


def test_positive_parallax_and_radial_velocity_model_perspective_motion():
    observed_at = datetime(2117, 7, 2, 9, tzinfo=UTC)
    epoch = utc_to_tcb_jyear(observed_at) - 100
    common = {
        "proper_motion_ra_mas_per_year": 1000.0,
        "proper_motion_dec_mas_per_year": 0.0,
        "parallax_mas": 1000.0,
        "reference_epoch_jyear": epoch,
    }
    receding = star(1, 10, 0, radial_velocity_km_per_s=1000.0, **common)
    approaching = star(2, 10, 0, radial_velocity_km_per_s=-1000.0, **common)
    no_rv = star(3, 10, 0, **common)
    shifts = [
        angular_separation_degrees(x.catalog_coordinates, x.coordinates_at(observed_at))
        for x in (receding, no_rv, approaching)
    ]
    assert shifts[0] < shifts[1] < shifts[2]


def test_propagation_matches_independent_skyfield_reference():
    observed_at = datetime(2027, 7, 2, 9, tzinfo=UTC)
    item = star(
        9001,
        120.5,
        -22.3,
        proper_motion_ra_mas_per_year=1250.0,
        proper_motion_dec_mas_per_year=-340.0,
        parallax_mas=1000.0,
        radial_velocity_km_per_s=-50.0,
        reference_epoch_jyear=2017.5,
    )
    actual = item.coordinates_at(observed_at)
    timescale = load.timescale(builtin=True)
    target_time = timescale.from_datetime(observed_at)
    tcb_jd = 2451545.0 + (2017.5 - 2000.0) * 365.25
    tdb_jd = tcb_jd - 1.550519768e-8 * (tcb_jd - 2443144.5003725) - 6.55e-5 / 86400.0
    reference = SkyfieldStar(
        ra_hours=120.5 / 15,
        dec_degrees=-22.3,
        ra_mas_per_year=1250,
        dec_mas_per_year=-340,
        parallax_mas=1000,
        radial_km_per_s=-50,
        epoch=tdb_jd,
    )
    reference_position = SSB.at(target_time).observe(reference)
    ref_ra, ref_dec, _ = reference_position.radec()
    expected = EquatorialCoordinate(ref_ra.hours, ref_dec.degrees)
    assert angular_separation_degrees(actual, expected) * 3600 < 0.01


def test_preconverted_epoch_matches_datetime_propagation():
    item = star(
        99,
        12,
        -4,
        proper_motion_ra_mas_per_year=125,
        proper_motion_dec_mas_per_year=-80,
        parallax_mas=12,
        radial_velocity_km_per_s=24,
    )
    observed = datetime(2026, 12, 17, 0, 0, tzinfo=UTC)
    direct = item.coordinates_at(observed)
    converted = item.coordinates_at_tcb_jyear(utc_to_tcb_jyear(observed))
    assert converted.right_ascension_hours == pytest.approx(direct.right_ascension_hours, abs=1e-12)
    assert converted.declination_degrees == pytest.approx(direct.declination_degrees, abs=1e-12)


def test_covariance_matrix_is_symmetric_and_positive_semidefinite():
    item = star(1, 42, 23, **full_covariance_kwargs())
    covariance = np.asarray(item.astrometric_covariance)
    assert covariance.shape == (5, 5)
    assert np.allclose(covariance, covariance.T)
    assert np.linalg.eigvalsh(covariance).min() >= -1e-12


def test_incomplete_covariance_is_unavailable_not_zero_filled():
    values = full_covariance_kwargs()
    values.pop("ra_pmdec_corr")
    item = star(1, 42, 23, **values)
    assert item.astrometric_covariance is None
    assert item.propagated_position_uncertainty(2027.5) is None


def test_covariance_propagates_to_long_baseline_and_wraps_ra():
    item = star(
        1,
        359.999,
        89.99,
        proper_motion_ra_mas_per_year=1500,
        proper_motion_dec_mas_per_year=-600,
        parallax_mas=10,
        radial_velocity_km_per_s=80,
        **full_covariance_kwargs(),
    )
    near = item.propagated_position_uncertainty(2018.5)
    far = item.propagated_position_uncertainty(2117.5)
    assert near is not None and far is not None
    assert far.major_axis_mas > near.major_axis_mas
    assert 0 <= far.position_angle_degrees < 180
    assert far.minor_axis_mas >= 0


def test_covariance_without_positive_parallax_avoids_distance_discontinuity():
    item = star(
        1,
        10,
        20,
        proper_motion_ra_mas_per_year=100,
        proper_motion_dec_mas_per_year=50,
        parallax_mas=-0.2,
        **full_covariance_kwargs(),
    )
    result = item.propagated_position_uncertainty(2027.5)
    assert result is not None
    assert math.isfinite(result.major_axis_mas)


def test_radial_velocity_provenance_controls_measured_rv_fallback():
    base = {"radial_velocity_km_per_s": 35.0}
    assert star(1, 10, 20, **base).effective_radial_velocity_km_per_s == 35.0  # legacy
    assert (
        star(
            2, 10, 20, **base, radial_velocity_origin="single_star"
        ).effective_radial_velocity_km_per_s
        == 35.0
    )
    assert (
        star(
            3, 10, 20, **base, radial_velocity_origin="non_single_star"
        ).effective_radial_velocity_km_per_s
        is None
    )
    assert (
        star(
            4, 10, 20, **base, radial_velocity_origin="non_single_star", has_systemic_rv=True
        ).effective_radial_velocity_km_per_s
        == 35.0
    )
    assert (
        star(
            5, 10, 20, **base, radial_velocity_origin="single_star", rv_invalid_reason=2
        ).effective_radial_velocity_km_per_s
        is None
    )


def test_astrometric_rv_takes_precedence_over_measured_rv():
    item = star(
        1,
        10,
        20,
        radial_velocity_km_per_s=35,
        astrometric_radial_velocity_km_per_s=-12,
        radial_velocity_origin="non_single_star",
        rv_invalid_reason=3,
    )
    assert item.effective_radial_velocity_km_per_s == -12


def _make_legacy_database(path, version):
    connection = sqlite3.connect(path)

    rv_columns = (
        ", radial_velocity_km_per_s REAL, astrometric_radial_velocity_km_per_s REAL"
        if version >= 3
        else ""
    )

    rv_insert_columns = (
        ",radial_velocity_km_per_s,astrometric_radial_velocity_km_per_s" if version >= 3 else ""
    )

    rv_insert_values = ",24.5,22.1" if version >= 3 else ""

    connection.executescript(
        f"""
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
            parallax REAL
            {rv_columns},
            ruwe REAL,
            astrometric_gof_al REAL,
            astrometric_params INTEGER,
            unreliable_astrometry INTEGER,
            reference_epoch_jyear REAL NOT NULL
        );

        CREATE VIRTUAL TABLE star_spatial_index
        USING rtree(id, min_x, max_x, min_y, max_y, min_z, max_z);

        CREATE TABLE catalog_metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        INSERT INTO stars (
            source_id,
            ra_deg,
            dec_deg,
            reference_epoch_jyear
            {rv_insert_columns}
        )
        VALUES (
            123,
            10,
            20,
            2017.5
            {rv_insert_values}
        );

        INSERT INTO star_spatial_index
        VALUES (1, 0.9, 0.9, 0.1, 0.1, 0.3, 0.3);

        INSERT INTO catalog_metadata
        VALUES ('schema_version', '{version}');
        """
    )

    connection.commit()
    connection.close()


@pytest.mark.parametrize("version", [2, 3])
def test_old_schema_catalogs_remain_readable(tmp_path, version):
    path = tmp_path / f"v{version}.sqlite"
    _make_legacy_database(path, version)
    loaded = SQLiteStarCatalog(path).get(123)
    assert loaded is not None
    if version == 2:
        assert loaded.radial_velocity_km_per_s is None
    else:
        assert loaded.effective_radial_velocity_km_per_s == 22.1


def test_schema_v4_persists_covariance_and_rv_provenance(tmp_path):
    item = star(
        1,
        10,
        20,
        proper_motion_ra_mas_per_year=12,
        proper_motion_dec_mas_per_year=5,
        radial_velocity_km_per_s=30,
        radial_velocity_origin="non_single_star",
        has_systemic_rv=True,
        rv_nb_transits=12,
        **full_covariance_kwargs(),
    )
    path = tmp_path / "catalog.sqlite"
    assert create_catalog_database(path, [item]) == 1
    catalog = SQLiteStarCatalog(path)
    loaded = catalog.get(1)
    assert catalog.metadata["schema_version"] == "4"
    assert loaded.astrometric_covariance == item.astrometric_covariance
    assert loaded.radial_velocity_origin == "non_single_star"
    assert loaded.effective_radial_velocity_km_per_s == 30
    assert loaded.rv_nb_transits == 12
