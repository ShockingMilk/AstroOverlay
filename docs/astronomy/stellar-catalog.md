# Stellar catalog foundation — Gaia DR4

## Source and selection

AstroOverlay uses Gaia DR4 `gaia_source` as its initial high-precision stellar
catalog. Its astrometric reference epoch is J2017.5 TCB. The official DR4 schema
is authoritative for available fields:

- [Gaia DR4 documentation](https://gea.esac.esa.int/archive/documentation/GDR4/)
- [Gaia Archive](https://gea.esac.esa.int/archive/)
- [IAU 2006 Resolution B3](https://www.iau.org/static/resolutions/IAU2006_Resol3.pdf)

Do not mirror the entire release during normal installation. Prepare local
extracts sized for the observing use case.

## Stored data and SQLite schema

The local catalog retains stable IDs (`gaia_dr4:<source_id>`), positions,
photometry, proper motions, parallax, both Gaia radial-velocity values, astrometric
quality fields, and each row's `ref_epoch`. Schema v4 additionally stores all
five astrometric standard errors and ten correlation coefficients, plus the
radial-velocity origin, formal error, transit count, invalid-reason flag,
single-source outlier probability, and `has_systemic_rv`.

New imports create schema v4. Existing schema-v2 and schema-v3 databases remain
readable without rebuilding; fields not present in those databases load as
`None`. Schema v2 has no radial-velocity columns. Schema v3 stores
`radial_velocity` and `rv_used_in_astrometry`. Existing regional G14/G16/G18
catalogs do not need to be rebuilt just to remain usable.

The importer accepts CSV and gzip CSV, is offline, and never downloads catalog
data automatically. It records the source SHA-256 and optional ADQL query text.

## Astrometric covariance

Gaia's five formal standard errors are imported as:

- `ra_error` (the uncertainty in alpha-star, i.e. RA multiplied by cos(dec));
- `dec_error`;
- `parallax_error`;
- `pmra_error`;
- `pmdec_error`.

The ten pairwise correlations are imported without replacing missing values
with zero. A complete covariance is constructed in the parameter order
`[alpha*, delta, parallax, pmra, pmdec]`, with units `[mas, mas, mas,
mas/year, mas/year]`. Its off-diagonal terms are
`cov(i,j) = sigma(i) * sigma(j) * correlation(i,j)`. If any standard error or
correlation is absent, or the resulting matrix is materially non-positive
semidefinite, the covariance is reported as unavailable.

`StellarObject.propagated_position_uncertainty(epoch)` numerically evaluates
the Jacobian of the existing space-motion propagation and computes
`C_position = J C_astrometry J^T`. It returns the 2×2 east/north tangent-plane
covariance in mas² and the one-sigma major/minor axes and position angle. The
calculation uses tangent-plane perturbations for RA* and declination, so RA
wrap and polar coordinate singularities are handled geometrically. For a
non-positive parallax, the current position model uses angular-only propagation;
the parallax derivative is therefore set to zero rather than finite-differencing
across the model's positive-parallax boundary.

This is a formal propagated catalog covariance, not a complete uncertainty
budget. It does not include Gaia spatial systematics, uncertainty in the radial
velocity used by the propagation, uncertainty/model inadequacy in the adopted
linear space-motion model, unresolved orbital motion, observer parallax,
aberration, light deflection, refraction, or camera/plate-solve uncertainty.
The uncertainty calculation is explicit/on-demand; it is not performed for
every star during normal catalog queries.

## Radial-velocity provenance policy

Gaia's two radial-velocity fields have different meanings:

- `rv_used_in_astrometry` is the radial velocity Gaia used in its astrometric
  solution when accounting for perspective acceleration. It takes precedence
  for propagation when present.
- `radial_velocity` is the published spectroscopic radial velocity. It is used
  as a fallback only when provenance supports a systemic interpretation:
  a `single_star` origin, or an explicit `has_systemic_rv=true`. A nonzero
  `rv_invalid_reason` excludes this fallback. A non-single-star/variable result
  without an explicit systemic-RV indication is not treated as systemic.

Schema-v2/v3 records have no provenance fields. To preserve existing behavior,
the measured-RV fallback remains enabled for those legacy records; its
provenance should be regarded as unknown. The importer preserves RV error,
transit count, invalid reason, and outlier probability for future quality
policies. This release does not invent hard cutoffs for those metrics and does
not silently filter stars based on them.

## Quality flags

Quality fields are retained rather than used as blanket exclusions.
`unreliable_astrometry` may be null or true for sources that remain useful;
do not blanket-exclude it. RUWE is retained but should not be treated as the
only quality statistic. `astrometric_gof_al`, `astrometric_params`, and the
full covariance should be considered together when downstream selection rules
are developed.

## Time scale and propagation

Gaia `ref_epoch` is a Julian year on TCB, not UTC. Observation datetimes are
converted with Skyfield's bundled time-scale data from UTC to TDB, then to TCB
using the IAU-defined relation:

`TDB = TCB - LB * (JD_TCB - T0) * 86400 + TDB0`

where `LB = 1.550519768e-8`, `T0 = 2443144.5003725`, and
`TDB0 = -6.55e-5 seconds`. This is local and does not download time data.

When both Gaia proper-motion components are present, AstroOverlay propagates
the catalog direction from its per-source TCB reference epoch to the requested
epoch. Proper motion in RA is Gaia's `pmra = mu_alpha*cos(dec)`, in mas/year;
`pmdec` is in mas/year. For positive parallax, propagation uses a finite-distance
Cartesian position and velocity, including perspective effects from an eligible
radial velocity. For missing, zero, or negative parallax, it falls back to
angular proper motion. If either proper-motion component is missing, the catalog
position is left unchanged rather than silently treating an unknown component
as zero.

The propagated result is a barycentric astrometric direction, not a topocentric
apparent direction. Observer parallax, annual aberration, light deflection,
atmospheric refraction, and camera/telescope pointing are separate layers.
Catalog propagation must not be mistaken for plate solving or a calibrated
camera pointing solution.

The spatial-query R*Tree padding accounts for maximum proper motion and a
conservative radial-perspective envelope before exact propagated-position
filtering. RV padding uses the maximum magnitude of either stored Gaia RV field,
even if provenance policy later excludes that RV from the actual propagation.
Query results are sorted by angular separation and stable source ID.

## Gaia Archive pilot query

For new extracts, include the following columns when available:

```sql
SELECT
    source_id, ref_epoch, ra, dec, pmra, pmdec, parallax,
    ra_error, dec_error, parallax_error, pmra_error, pmdec_error,
    ra_dec_corr, ra_parallax_corr, ra_pmra_corr, ra_pmdec_corr,
    dec_parallax_corr, dec_pmra_corr, dec_pmdec_corr,
    parallax_pmra_corr, parallax_pmdec_corr, pmra_pmdec_corr,
    radial_velocity, rv_used_in_astrometry, radial_velocity_origin,
    radial_velocity_error, rv_nb_transits, rv_invalid_reason,
    rv_single_outlier_probability, has_systemic_rv,
    phot_g_mean_mag, phot_bp_mean_mag, phot_rp_mean_mag,
    ruwe, astrometric_gof_al, astrometric_params, unreliable_astrometry
FROM gaiadr4.gaia_source
WHERE phot_g_mean_mag <= 12
  AND ra IS NOT NULL
  AND dec IS NOT NULL
```

Optional columns may be absent from older or reduced exports; the importer
leaves absent values null. Preserve the exact ADQL query with each export.
Avoid `ORDER BY random_index` for large archive queries because sorting the full
release can exceed TAP execution limits.

Export as CSV and import:

```bash
astrooverlay-catalog import-gaia-dr4-csv gaia-dr4-bright.csv \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite" \
    --query-file gaia-dr4-bright.adql
```

Verify and query:

```bash
astrooverlay-catalog verify \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite"

astrooverlay-catalog cone \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite" \
    --ra-hours 5.5 --dec-degrees 22 --radius-degrees 2 \
    --max-magnitude 12 --limit 200
```

Before distributing prebuilt extracts, check the current DR4-specific licence
and acknowledgement requirements. Preserve the source export and ADQL query;
catalog data should not be committed to the source repository.

## Remaining limitations and follow-on work

- Parallax uncertainty is included in the formal covariance only when a complete
  covariance is available; the nonlinear propagation model still uses the
  catalog parallax as its nominal distance. Low-significance or negative
  parallaxes remain problematic distance estimates.
- Radial-velocity uncertainty and quality metadata are preserved, but their
  uncertainty is not yet propagated into the position covariance.
- Non-single-star orbital motion and acceleration solutions beyond the current
  linear space-motion model are not modeled.
- The propagated result is not observer-specific apparent place.
- Tycho-2 cross-identification, HEALPix/Parquet tiling, and integration with
  plate-solving/camera calibration remain separate future batches.
