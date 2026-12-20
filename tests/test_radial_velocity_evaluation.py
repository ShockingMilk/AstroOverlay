import math
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from skyfield.api import SSB, load
from skyfield.api import Star as SkyfieldStar

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import (
    J2000_JD,
    JULIAN_YEAR_DAYS,
    TCB_LB,
    TCB_T0_JD,
    TDB0_SECONDS,
    SQLiteStarCatalog,
    StellarObject,
    create_catalog_database,
    utc_to_tcb_jyear,
)


def separation_arcseconds(first, second):
    def vector(value):
        ra = math.radians(value.right_ascension_hours * 15.0)
        dec = math.radians(value.declination_degrees)
        return (
            math.cos(dec) * math.cos(ra),
            math.cos(dec) * math.sin(ra),
            math.sin(dec),
        )

    a = vector(first)
    b = vector(second)
    dot = sum(a[i] * b[i] for i in range(3))
    cross = math.sqrt(
        (a[1] * b[2] - a[2] * b[1]) ** 2
        + (a[2] * b[0] - a[0] * b[2]) ** 2
        + (a[0] * b[1] - a[1] * b[0]) ** 2
    )
    return math.degrees(math.atan2(cross, max(-1.0, min(1.0, dot)))) * 3600.0


def independent_skyfield_position(item, observed_at):
    jd_tcb = J2000_JD + (item.reference_epoch_jyear - 2000.0) * JULIAN_YEAR_DAYS
    jd_tdb = jd_tcb - TCB_LB * (jd_tcb - TCB_T0_JD) + TDB0_SECONDS / 86400.0
    timescale = load.timescale(builtin=True)
    target_time = timescale.from_datetime(observed_at)
    reference = SkyfieldStar(
        ra_hours=item.right_ascension_degrees / 15.0,
        dec_degrees=item.declination_degrees,
        ra_mas_per_year=item.proper_motion_ra_mas_per_year,
        dec_mas_per_year=item.proper_motion_dec_mas_per_year,
        parallax_mas=item.parallax_mas,
        radial_km_per_s=item.effective_radial_velocity_km_per_s,
        epoch=jd_tdb,
    )
    position = SSB.at(target_time).observe(reference)
    ra, dec, _ = position.radec()
    return EquatorialCoordinate(ra.hours, dec.degrees)


@pytest.mark.parametrize(
    "ra,dec,pmra,pmdec,parallax,radial_velocity,rv_used",
    [
        (120.5, -22.3, 1250.0, -340.0, 1000.0, -50.0, None),
        (266.1, -28.9, -850.0, 620.0, 25.0, 110.0, 105.0),
        (86.2, 28.7, 450.0, -900.0, 8.0, -72.0, -68.0),
        (12.4, -27.2, 120.0, 80.0, 2.5, 33.0, None),
    ],
)
def test_realistic_space_motion_model_matches_skyfield_reference(
    ra, dec, pmra, pmdec, parallax, radial_velocity, rv_used
):
    observed_at = datetime(2027, 7, 2, 9, tzinfo=UTC)
    item = StellarObject(
        source_id=10001,
        right_ascension_degrees=ra,
        declination_degrees=dec,
        proper_motion_ra_mas_per_year=pmra,
        proper_motion_dec_mas_per_year=pmdec,
        parallax_mas=parallax,
        radial_velocity_km_per_s=radial_velocity,
        astrometric_radial_velocity_km_per_s=rv_used,
        reference_epoch_jyear=2017.5,
    )
    actual = item.coordinates_at(observed_at)
    expected = independent_skyfield_position(item, observed_at)
    assert separation_arcseconds(actual, expected) < 0.02


def test_astrometric_radial_velocity_takes_precedence_in_reference():
    item = StellarObject(
        source_id=10002,
        right_ascension_degrees=120,
        declination_degrees=30,
        proper_motion_ra_mas_per_year=500,
        proper_motion_dec_mas_per_year=-200,
        parallax_mas=10,
        radial_velocity_km_per_s=80,
        astrometric_radial_velocity_km_per_s=-40,
    )
    assert item.effective_radial_velocity_km_per_s == -40


def test_radial_velocity_changes_finite_distance_propagation():
    observed_at = datetime(2127, 7, 2, 9, tzinfo=UTC)
    item = StellarObject(
        source_id=10003,
        right_ascension_degrees=10,
        declination_degrees=20,
        proper_motion_ra_mas_per_year=1500,
        proper_motion_dec_mas_per_year=400,
        parallax_mas=100,
        radial_velocity_km_per_s=500,
        reference_epoch_jyear=utc_to_tcb_jyear(observed_at) - 100,
    )
    without_rv = replace(item, radial_velocity_km_per_s=None)
    assert (
        separation_arcseconds(
            item.coordinates_at(observed_at),
            without_rv.coordinates_at(observed_at),
        )
        > 0
    )


@pytest.mark.parametrize("radial_velocity", [1200.0, -1200.0])
def test_rv_aware_cone_query_does_not_miss_propagated_source(tmp_path, radial_velocity):
    observed_at = datetime(2117, 7, 2, 9, tzinfo=UTC)
    item = StellarObject(
        source_id=10004,
        right_ascension_degrees=10.0,
        declination_degrees=15.0,
        proper_motion_ra_mas_per_year=2500.0,
        proper_motion_dec_mas_per_year=-1100.0,
        parallax_mas=1000.0,
        radial_velocity_km_per_s=radial_velocity,
        reference_epoch_jyear=utc_to_tcb_jyear(observed_at) - 100.0,
    )
    database = tmp_path / "rv-cone.sqlite"
    create_catalog_database(database, [item])
    catalog = SQLiteStarCatalog(database)
    propagated = item.coordinates_at(observed_at)

    matches = catalog.query_cone(
        propagated,
        0.00001,
        observed_at=observed_at,
    )
    assert [match.source_id for match in matches] == [item.source_id]
