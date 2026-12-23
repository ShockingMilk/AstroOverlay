import math
from datetime import UTC, datetime

import pytest
from skyfield.api import SSB, load
from skyfield.api import Star as SkyfieldStar

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import (
    StellarObject,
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
    observed_at = datetime(2027, 7, 2, 9, 0, tzinfo=UTC)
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

    assert second.coordinates_at(observed_at).right_ascension_hours > (
        first.coordinates_at(observed_at).right_ascension_hours
    )


def test_proper_motion_wraps_ra_and_handles_poles():
    observed_at = datetime(2027, 7, 2, 9, tzinfo=UTC)
    item = star(
        1,
        359.999,
        0,
        proper_motion_ra_mas_per_year=10000,
        proper_motion_dec_mas_per_year=0,
    )
    pole = star(
        2,
        120,
        89.999,
        proper_motion_ra_mas_per_year=1000,
        proper_motion_dec_mas_per_year=-500,
    )

    assert 0 <= item.coordinates_at(observed_at).right_ascension_hours < 24
    assert -90 <= pole.coordinates_at(observed_at).declination_degrees <= 90


def test_positive_parallax_and_radial_velocity_model_perspective_motion():
    observed_at = datetime(2117, 7, 2, 9, tzinfo=UTC)
    epoch = utc_to_tcb_jyear(observed_at) - 100.0
    common = {
        "proper_motion_ra_mas_per_year": 1000.0,
        "proper_motion_dec_mas_per_year": 0.0,
        "parallax_mas": 1000.0,
        "reference_epoch_jyear": epoch,
    }
    receding = star(1, 10, 0, radial_velocity_km_per_s=1000.0, **common)
    approaching = star(2, 10, 0, radial_velocity_km_per_s=-1000.0, **common)
    no_radial_velocity = star(3, 10, 0, **common)

    receding_shift = angular_separation_degrees(
        receding.catalog_coordinates, receding.coordinates_at(observed_at)
    )
    approaching_shift = angular_separation_degrees(
        approaching.catalog_coordinates, approaching.coordinates_at(observed_at)
    )
    transverse_shift = angular_separation_degrees(
        no_radial_velocity.catalog_coordinates,
        no_radial_velocity.coordinates_at(observed_at),
    )

    assert receding_shift < transverse_shift < approaching_shift


def test_propagation_matches_independent_skyfield_reference():
    observed_at = datetime(2027, 7, 2, 9, tzinfo=UTC)
    reference_epoch = 2017.5
    item = star(
        9001,
        120.5,
        -22.3,
        proper_motion_ra_mas_per_year=1250.0,
        proper_motion_dec_mas_per_year=-340.0,
        parallax_mas=1000.0,
        radial_velocity_km_per_s=-50.0,
        reference_epoch_jyear=reference_epoch,
    )
    actual = item.coordinates_at(observed_at)

    # Skyfield's public Star/SSB path is an independent reference. An SSB
    # observer has no barycentric light-time difference, so evaluate it at the
    # requested epoch directly. Do not add the star's full distance light time:
    # that would advance the reference by several years.
    timescale = load.timescale(builtin=True)
    target_time = timescale.from_datetime(observed_at)
    tcb_epoch_jd = 2451545.0 + (reference_epoch - 2000.0) * 365.25
    tdb_epoch_jd = (
        tcb_epoch_jd - 1.550519768e-8 * (tcb_epoch_jd - 2443144.5003725) - 6.55e-5 / 86400.0
    )
    reference_star = SkyfieldStar(
        ra_hours=item.right_ascension_degrees / 15.0,
        dec_degrees=item.declination_degrees,
        ra_mas_per_year=item.proper_motion_ra_mas_per_year,
        dec_mas_per_year=item.proper_motion_dec_mas_per_year,
        parallax_mas=item.parallax_mas,
        radial_km_per_s=item.effective_radial_velocity_km_per_s,
        epoch=tdb_epoch_jd,
    )
    reference_position = SSB.at(target_time).observe(reference_star)
    reference_ra, reference_dec, _ = reference_position.radec()
    expected = EquatorialCoordinate(reference_ra.hours, reference_dec.degrees)

    separation_arcseconds = angular_separation_degrees(actual, expected) * 3600.0
    assert separation_arcseconds < 0.01


def test_preconverted_epoch_matches_datetime_propagation():
    item = star(
        99,
        12.0,
        -4.0,
        proper_motion_ra_mas_per_year=125.0,
        proper_motion_dec_mas_per_year=-80.0,
        parallax_mas=12.0,
        radial_velocity_km_per_s=24.0,
    )

    epoch = utc_to_tcb_jyear(datetime(2026, 12, 17, 0, 0, tzinfo=UTC))

    direct = item.coordinates_at(datetime(2026, 12, 17, 0, 0, tzinfo=UTC))
    preconverted = item.coordinates_at_tcb_jyear(epoch)

    assert preconverted.right_ascension_hours == pytest.approx(
        direct.right_ascension_hours,
        abs=1e-12,
    )
    assert preconverted.declination_degrees == pytest.approx(
        direct.declination_degrees,
        abs=1e-12,
    )
