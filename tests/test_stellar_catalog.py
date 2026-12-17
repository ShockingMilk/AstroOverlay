import sqlite3
from datetime import UTC, datetime

import pytest

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import (
    GAIA_DR4_REFERENCE_EPOCH_UTC,
    SQLiteStarCatalog,
    StellarObject,
    create_catalog_database,
)


def make_star(source_id: int, ra: float, dec: float, **kwargs: object) -> StellarObject:
    return StellarObject(source_id, ra, dec, **kwargs)


def test_gaia_object_has_stable_namespaced_identifier() -> None:
    star = make_star(123456789, 10.0, 20.0)
    assert star.object_id == "gaia_dr4:123456789"


def test_catalog_epoch_coordinates_are_returned_without_proper_motion() -> None:
    star = make_star(1, 15.0, -20.0)
    assert star.coordinates_at(datetime.now(UTC)) == star.catalog_coordinates


def test_proper_motion_is_applied_and_ra_wraps() -> None:
    star = make_star(
        1,
        359.999,
        0.0,
        proper_motion_ra_mas_per_year=10000.0,
        proper_motion_dec_mas_per_year=0.0,
    )
    later = datetime(2027, 7, 2, 9, 0, tzinfo=UTC)
    coordinate = star.coordinates_at(later)
    assert 0.0 <= coordinate.right_ascension_hours < 24.0
    assert 0.01 < coordinate.right_ascension_hours * 15.0 < 0.03


def test_proper_motion_is_stable_near_celestial_pole() -> None:
    star = make_star(
        1,
        120.0,
        89.999,
        proper_motion_ra_mas_per_year=1000.0,
        proper_motion_dec_mas_per_year=-500.0,
    )
    coordinate = star.coordinates_at(datetime(2027, 7, 2, 9, 0, tzinfo=UTC))
    assert -90.0 <= coordinate.declination_degrees <= 90.0


@pytest.mark.parametrize(
    ("source_id", "ra", "dec"),
    [(0, 0.0, 0.0), (1, 360.0, 0.0), (1, 0.0, 90.1)],
)
def test_invalid_stellar_records_are_rejected(source_id: int, ra: float, dec: float) -> None:
    with pytest.raises(ValueError):
        make_star(source_id, ra, dec)


def test_negative_measured_parallax_is_preserved() -> None:
    star = make_star(1, 10.0, 20.0, parallax_mas=-0.2)
    assert star.parallax_mas == -0.2


def test_sqlite_catalog_cone_query_filters_exact_separation_and_magnitude(tmp_path) -> None:
    path = tmp_path / "stars.sqlite"
    create_catalog_database(
        path,
        [
            make_star(1, 10.0, 20.0, g_magnitude=4.0),
            make_star(2, 10.1, 20.0, g_magnitude=8.0),
            make_star(3, 11.0, 20.0, g_magnitude=2.0),
        ],
    )
    catalog = SQLiteStarCatalog(path)
    matches = catalog.query_cone(
        EquatorialCoordinate(10.0 / 15.0, 20.0),
        0.2,
        max_magnitude=5.0,
    )
    assert [star.source_id for star in matches] == [1]
    assert catalog.star_count == 3


def test_catalog_cone_query_handles_ra_zero_wrap(tmp_path) -> None:
    path = tmp_path / "stars.sqlite"
    create_catalog_database(
        path,
        [make_star(1, 359.99, 0.0), make_star(2, 0.01, 0.0), make_star(3, 1.0, 0.0)],
    )
    catalog = SQLiteStarCatalog(path)
    matches = catalog.query_cone(EquatorialCoordinate(0.0, 0.0), 0.03)
    assert {star.source_id for star in matches} == {1, 2}


def test_catalog_query_propagates_before_exact_cone_filter(tmp_path) -> None:
    path = tmp_path / "stars.sqlite"
    star = make_star(
        1,
        10.0,
        0.0,
        proper_motion_ra_mas_per_year=360000.0,
        proper_motion_dec_mas_per_year=0.0,
    )
    create_catalog_database(path, [star])
    catalog = SQLiteStarCatalog(path)
    observed_at = datetime(2018, 7, 2, 9, 0, tzinfo=UTC)
    expected = star.coordinates_at(observed_at)
    matches = catalog.query_cone(expected, 0.01, observed_at=observed_at)
    assert [item.source_id for item in matches] == [1]


def test_catalog_metadata_is_preserved(tmp_path) -> None:
    path = tmp_path / "stars.sqlite"
    create_catalog_database(path, [make_star(1, 10.0, 20.0)], metadata={"query": "pilot"})
    assert SQLiteStarCatalog(path).metadata["query"] == "pilot"


def test_duplicate_source_ids_are_rejected(tmp_path) -> None:
    path = tmp_path / "stars.sqlite"
    with pytest.raises(sqlite3.IntegrityError):
        create_catalog_database(path, [make_star(1, 10.0, 20.0), make_star(1, 11.0, 20.0)])


def test_reference_epoch_constant_is_aware() -> None:
    assert GAIA_DR4_REFERENCE_EPOCH_UTC.tzinfo is UTC


def test_failed_replacement_preserves_existing_catalog(tmp_path) -> None:
    path = tmp_path / "stars.sqlite"
    create_catalog_database(path, [make_star(1, 10.0, 20.0)])

    def invalid_records():
        yield make_star(2, 11.0, 20.0)
        yield make_star(2, 12.0, 20.0)

    with pytest.raises(sqlite3.IntegrityError):
        create_catalog_database(path, invalid_records(), replace=True)
    assert SQLiteStarCatalog(path).get(1) is not None
    assert SQLiteStarCatalog(path).get(2) is None
