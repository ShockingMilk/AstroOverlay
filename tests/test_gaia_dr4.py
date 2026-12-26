import gzip

import pytest

from astro_overlay.gaia_dr4 import import_gaia_dr4_csv
from astro_overlay.stellar_catalog import SQLiteStarCatalog

CSV = (
    "source_id,ref_epoch,ra,dec,pmra,pmdec,parallax,radial_velocity,"
    "rv_used_in_astrometry,phot_g_mean_mag,phot_bp_mean_mag,phot_rp_mean_mag,"
    "ruwe,astrometric_gof_al,astrometric_params,unreliable_astrometry,"
    "ra_error,dec_error,parallax_error,pmra_error,pmdec_error,"
    "ra_dec_corr,ra_parallax_corr,ra_pmra_corr,ra_pmdec_corr,"
    "dec_parallax_corr,dec_pmra_corr,dec_pmdec_corr,"
    "parallax_pmra_corr,parallax_pmdec_corr,pmra_pmdec_corr,"
    "radial_velocity_origin,radial_velocity_error,rv_nb_transits,"
    "rv_invalid_reason,rv_single_outlier_probability,has_systemic_rv\n"
    "123,2017.5,10,20,12.5,-3,1.2,24.5,22.1,5.1,5.4,4.8,1.02,2.1,31,false,"
    "0.1,0.2,0.3,0.4,0.5,0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.1,0.2,0.3,"
    "single_star,1.2,8,0,0.01,true\n"
    "456,2017.25,11,-5,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,\n"
)


def test_import_preserves_gaia_dr4_fields_and_per_row_epoch(tmp_path):
    source = tmp_path / "gaia.csv"
    source.write_text(CSV, encoding="utf-8")
    report = import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")
    catalog = SQLiteStarCatalog(report.database_path)

    assert report.imported_rows == 2
    first = catalog.get(123)
    second = catalog.get(456)
    assert first.object_id == "gaia_dr4:123"
    assert first.proper_motion_ra_mas_per_year == 12.5
    assert first.astrometric_params == 31
    assert first.astrometric_gof_al == 2.1
    assert first.radial_velocity_km_per_s == 24.5
    assert first.astrometric_radial_velocity_km_per_s == 22.1
    assert first.effective_radial_velocity_km_per_s == 22.1
    assert first.ra_error_mas == 0.1
    assert first.pmdec_error_mas_per_year == 0.5
    assert first.ra_dec_corr == 0.1
    assert first.pmra_pmdec_corr == 0.3
    assert first.radial_velocity_origin == "single_star"
    assert first.radial_velocity_error_km_per_s == 1.2
    assert first.rv_nb_transits == 8
    assert first.rv_invalid_reason == 0
    assert first.rv_single_outlier_probability == 0.01
    assert first.has_systemic_rv is True
    assert second.reference_epoch_jyear == 2017.25
    assert second.radial_velocity_km_per_s is None
    assert len(catalog.metadata["source_sha256"]) == 64
    assert catalog.metadata["schema_version"] == "4"


def test_import_accepts_gzip_csv(tmp_path):
    source = tmp_path / "gaia.csv.gz"
    with gzip.open(source, "wt", encoding="utf-8") as stream:
        stream.write(CSV)
    report = import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")
    assert report.imported_rows == 2


def test_import_remains_compatible_with_old_exports_without_optional_columns(tmp_path):
    source = tmp_path / "older-gaia.csv"
    source.write_text(
        "source_id,ref_epoch,ra,dec,pmra,pmdec,parallax\n123,2017.5,10,20,12.5,-3,1.2\n",
        encoding="utf-8",
    )
    report = import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")
    loaded = SQLiteStarCatalog(report.database_path).get(123)
    assert loaded.radial_velocity_km_per_s is None
    assert loaded.astrometric_radial_velocity_km_per_s is None
    assert loaded.astrometric_covariance is None


def test_import_requires_ref_epoch(tmp_path):
    source = tmp_path / "bad.csv"
    source.write_text("source_id,ra,dec\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required columns"):
        import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")


def test_invalid_rows_report_line_number(tmp_path):
    source = tmp_path / "bad.csv"
    source.write_text("source_id,ref_epoch,ra,dec\n1,2017.5,bad,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")


def test_invalid_radial_velocity_reports_line_number(tmp_path):
    source = tmp_path / "bad-rv.csv"
    source.write_text(
        "source_id,ref_epoch,ra,dec,radial_velocity\n1,2017.5,10,20,400000\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="line 2"):
        import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")


def test_invalid_covariance_correlation_reports_line_number(tmp_path):
    source = tmp_path / "bad-cov.csv"
    source.write_text(
        "source_id,ref_epoch,ra,dec,ra_dec_corr\n1,2017.5,10,20,1.5\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="line 2"):
        import_gaia_dr4_csv(source, tmp_path / "catalog.sqlite")


def test_existing_catalog_not_overwritten_without_replace(tmp_path):
    source = tmp_path / "gaia.csv"
    source.write_text(CSV, encoding="utf-8")
    database = tmp_path / "catalog.sqlite"
    import_gaia_dr4_csv(source, database)
    with pytest.raises(FileExistsError):
        import_gaia_dr4_csv(source, database)


def test_explicit_replace_rebuilds_catalog(tmp_path):
    source = tmp_path / "gaia.csv"
    source.write_text(CSV, encoding="utf-8")
    database = tmp_path / "catalog.sqlite"
    import_gaia_dr4_csv(source, database)
    assert import_gaia_dr4_csv(source, database, replace=True).imported_rows == 2
