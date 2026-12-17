import sqlite3
from datetime import UTC, datetime

import pytest

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import (
    SQLiteStarCatalog,
    StellarObject,
    create_catalog_database,
    utc_to_tcb_jyear,
)


def star(source_id, ra, dec, **kwargs):
    return StellarObject(source_id, ra, dec, **kwargs)


def test_gaia_id_is_release_namespaced():
    assert star(123, 10, 20).object_id == "gaia_dr4:123"


def test_missing_proper_motion_returns_catalog_position():
    item = star(1, 15, -20)
    assert item.coordinates_at(datetime.now(UTC)) == item.catalog_coordinates


def test_utc_to_tcb_conversion_is_timezone_independent():
    a = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)
    b = datetime.fromisoformat("2026-12-17T10:00:00-08:00")
    assert utc_to_tcb_jyear(a) == pytest.approx(utc_to_tcb_jyear(b), abs=1e-12)


def test_per_record_reference_epoch_controls_proper_motion():
    at = datetime(2027, 7, 2, 9, 0, tzinfo=UTC)
    epoch = utc_to_tcb_jyear(at)
    a = star(
        1,
        10,
        0,
        proper_motion_ra_mas_per_year=360000,
        proper_motion_dec_mas_per_year=0,
        reference_epoch_jyear=epoch - 1,
    )
    b = star(
        2,
        10,
        0,
        proper_motion_ra_mas_per_year=360000,
        proper_motion_dec_mas_per_year=0,
        reference_epoch_jyear=epoch - 2,
    )
    assert b.coordinates_at(at).right_ascension_hours > a.coordinates_at(at).right_ascension_hours


def test_proper_motion_wraps_ra_and_handles_poles():
    item = star(
        1, 359.999, 0, proper_motion_ra_mas_per_year=10000, proper_motion_dec_mas_per_year=0
    )
    at = datetime(2027, 7, 2, 9, tzinfo=UTC)
    assert 0 <= item.coordinates_at(at).right_ascension_hours < 24
    pole = star(
        2, 120, 89.999, proper_motion_ra_mas_per_year=1000, proper_motion_dec_mas_per_year=-500
    )
    assert -90 <= pole.coordinates_at(at).declination_degrees <= 90


@pytest.mark.parametrize(("sid", "ra", "dec"), [(0, 0, 0), (1, 360, 0), (1, 0, 91)])
def test_invalid_coordinates_rejected(sid, ra, dec):
    with pytest.raises(ValueError):
        star(sid, ra, dec)


def test_negative_parallax_is_preserved():
    assert star(1, 10, 20, parallax_mas=-0.2).parallax_mas == -0.2


def test_cone_query_filters_distance_and_magnitude(tmp_path):
    path = tmp_path / "stars.sqlite"
    create_catalog_database(
        path,
        [
            star(1, 10, 20, g_magnitude=4),
            star(2, 10.1, 20, g_magnitude=8),
            star(3, 11, 20, g_magnitude=2),
        ],
    )
    result = SQLiteStarCatalog(path).query_cone(
        EquatorialCoordinate(10 / 15, 20), 0.2, max_magnitude=5
    )
    assert [s.source_id for s in result] == [1]


def test_cone_query_handles_ra_zero(tmp_path):
    path = tmp_path / "stars.sqlite"
    create_catalog_database(path, [star(1, 359.99, 0), star(2, 0.01, 0), star(3, 1, 0)])
    result = SQLiteStarCatalog(path).query_cone(EquatorialCoordinate(0, 0), 0.03)
    assert {s.source_id for s in result} == {1, 2}


def test_propagated_cone_query_includes_moved_star(tmp_path):
    path = tmp_path / "stars.sqlite"
    item = star(1, 10, 0, proper_motion_ra_mas_per_year=360000, proper_motion_dec_mas_per_year=0)
    create_catalog_database(path, [item])
    at = datetime(2018, 7, 2, 9, tzinfo=UTC)
    result = SQLiteStarCatalog(path).query_cone(item.coordinates_at(at), 0.01, observed_at=at)
    assert [s.source_id for s in result] == [1]


def test_metadata_and_fields_round_trip(tmp_path):
    path = tmp_path / "stars.sqlite"
    item = star(
        1,
        10,
        20,
        astrometric_params=31,
        astrometric_gof_al=2.4,
        unreliable_astrometry=True,
        reference_epoch_jyear=2017.25,
    )
    create_catalog_database(path, [item], metadata={"query": "pilot"})
    catalog = SQLiteStarCatalog(path)
    assert catalog.metadata["query"] == "pilot"
    loaded = catalog.get(1)
    assert loaded.astrometric_params == 31
    assert loaded.astrometric_gof_al == 2.4
    assert loaded.unreliable_astrometry is True
    assert loaded.reference_epoch_jyear == 2017.25


def test_duplicate_ids_rejected_and_failed_replace_is_atomic(tmp_path):
    path = tmp_path / "stars.sqlite"
    create_catalog_database(path, [star(1, 10, 20)])
    with pytest.raises(sqlite3.IntegrityError):
        create_catalog_database(path, [star(2, 11, 20), star(2, 12, 20)], replace=True)
    assert SQLiteStarCatalog(path).get(1) is not None


def test_legacy_schema_requires_rebuild(tmp_path):
    path = tmp_path / "legacy.sqlite"
    c = sqlite3.connect(path)
    c.executescript("""CREATE TABLE stars(id INTEGER PRIMARY KEY,source_id INTEGER);
      CREATE VIRTUAL TABLE star_spatial_index USING rtree(id,min_x,max_x,min_y,max_y,min_z,max_z);
      CREATE TABLE catalog_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);""")
    c.close()
    with pytest.raises(ValueError, match="outdated"):
        SQLiteStarCatalog(path)
