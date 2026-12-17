import gzip

import pytest

from astro_overlay.gaia_dr4 import import_gaia_dr4_csv
from astro_overlay.stellar_catalog import SQLiteStarCatalog

CSV = (
    "source_id,ra,dec,pmra,pmdec,parallax,phot_g_mean_mag,phot_bp_mean_mag,"
    "phot_rp_mean_mag,ruwe,astrometric_params_solved,duplicated_source,"
    "unreliable_astrometry\n"
    "123,10.0,20.0,12.5,-3.0,1.2,5.1,5.4,4.8,1.02,31,false,false\n"
    "456,11.0,-5.0,,,,12.0,,,,,,\n"
)


def test_import_gaia_csv_creates_queryable_offline_database(tmp_path) -> None:
    source = tmp_path / "gaia.csv"
    source.write_text(CSV, encoding="utf-8")
    database = tmp_path / "catalog.sqlite"
    report = import_gaia_dr4_csv(source, database)
    catalog = SQLiteStarCatalog(database)
    assert report.imported_rows == 2
    assert catalog.star_count == 2
    star = catalog.get(123)
    assert star is not None
    assert star.object_id == "gaia_dr4:123"
    assert star.proper_motion_ra_mas_per_year == 12.5
    assert catalog.metadata["source_release"] == "Gaia DR4"
    assert len(catalog.metadata["source_sha256"]) == 64


def test_import_supports_gzip_csv(tmp_path) -> None:
    source = tmp_path / "gaia.csv.gz"
    with gzip.open(source, "wt", encoding="utf-8") as stream:
        stream.write(CSV)
    report = import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")
    assert report.imported_rows == 2


def test_import_requires_gaia_identity_and_coordinates(tmp_path) -> None:
    source = tmp_path / "bad.csv"
    source.write_text("source_id,ra\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required columns"):
        import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")


def test_import_rejects_invalid_rows_with_line_number(tmp_path) -> None:
    source = tmp_path / "bad.csv"
    source.write_text("source_id,ra,dec\n1,not-a-number,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")


def test_existing_catalog_is_not_overwritten_without_explicit_flag(tmp_path) -> None:
    source = tmp_path / "gaia.csv"
    source.write_text(CSV, encoding="utf-8")
    database = tmp_path / "catalog.sqlite"
    import_gaia_dr4_csv(source, database)
    with pytest.raises(FileExistsError):
        import_gaia_dr4_csv(source, database)


def test_import_can_replace_catalog_when_explicitly_requested(tmp_path) -> None:
    source = tmp_path / "gaia.csv"
    source.write_text(CSV, encoding="utf-8")
    database = tmp_path / "catalog.sqlite"
    import_gaia_dr4_csv(source, database)
    report = import_gaia_dr4_csv(source, database, replace=True)
    assert report.imported_rows == 2
