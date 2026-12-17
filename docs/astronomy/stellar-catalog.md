# Stellar catalog foundation — Gaia DR4

## Selection

AstroOverlay uses Gaia Data Release 4 (DR4) `gaia_source` as its initial
high-precision stellar catalog source. DR4 contains a high-quality main
`gaia_source` subset of approximately two billion sources, while the complete
release contains additional sources and specialized products. The release's
astrometric reference epoch is J2017.5 in TCB.

Official references:

- [Gaia DR4 documentation](https://gea.esac.esa.int/archive/documentation/GDR4/)
- [Gaia Archive](https://gea.esac.esa.int/archive/)
- [Gaia@AIP data access guide](https://gaia.aip.de/cms/services/download/)
- [Gaia@AIP DR4 catalogue overview](https://gaia.aip.de/files/cms/data/catalogues/)

Gaia DR4 is a much larger and richer release than DR3. Do not attempt to
mirror the full release as part of normal AstroOverlay installation. Prepare
purpose-built local extracts for the observing use case and magnitude limit.

## Data licensing and acknowledgement

The official DR4 documentation links to a release-specific data licence and
catalogue DOI. Before distributing a prebuilt catalog extract, check the
current DR4 licence text and required acknowledgement at the official source.
Record the release, query, retrieval date, source file, and acknowledgement
with every generated catalog. Do not infer the licence of DR4 from an older
Gaia release or from the licence of the AstroOverlay software itself.

## First implementation scope

This implementation provides:

- A catalog-independent `StellarObject` model with stable IDs of the form
  `gaia_dr4:<source_id>`.
- Preservation of Gaia astrometry, photometry, quality indicators, and source
  flags where supplied by the export.
- A local SQLite catalog with a three-dimensional unit-vector R*Tree spatial
  index. This allows cone searches without a heavyweight astronomy database
  dependency. It is an initial local index, not a replacement for Gaia's
  HEALPix-tessellated bulk products.
- Exact great-circle filtering after the R*Tree candidate search.
- Proper-motion propagation using Gaia's `pmra` (the RA component including
  cos(dec)) and `pmdec` values. The implementation uses a tangent-plane
  unit-vector update, which behaves at the celestial poles and across RA zero.
- CSV and gzip-CSV ingestion. No network access or automatic download occurs.

The importer deliberately preserves quality flags rather than silently
excluding sources. Application-level quality policy can be tuned and tested
later for visual overlays and plate solving.

## Current astrometric limitations

The first proper-motion propagation applies the two catalog proper-motion
components. Measured parallaxes are retained as published, including negative
measurements that can occur from astrometric noise. It does not yet apply parallax/topocentric displacement, radial
velocity perspective effects, acceleration/non-single-star solutions,
uncertainty propagation, or a complete TCB time-scale conversion. The
observation interval currently uses UTC elapsed Julian years as a close
engineering approximation to TCB for this initial display/catalog-query
layer. This must not be treated as a precision astrometric solution for
plate-solving validation. Those effects will be addressed before the catalog
is used as the sole astrometric reference for precision camera calibration.

A source without both proper-motion components is returned at its catalog
coordinates. Missing proper motion is not interpreted as zero motion for a
precision solution; the record retains the missing values so callers can
identify it.

## Preparing a pilot extract

Use the Gaia Archive ADQL interface or Gaia@AIP to query the `gaiadr4.gaia_source`
table. Start with a modest all-sky bright-star pilot (for example, G <= 12)
before choosing a deeper magnitude limit. A suitable export contains these
columns:

```sql
SELECT
    source_id,
    ra,
    dec,
    pmra,
    pmdec,
    parallax,
    phot_g_mean_mag,
    phot_bp_mean_mag,
    phot_rp_mean_mag,
    ruwe,
    astrometric_params_solved,
    duplicated_source,
    unreliable_astrometry
FROM gaiadr4.gaia_source
WHERE phot_g_mean_mag <= 12
  AND ra IS NOT NULL
  AND dec IS NOT NULL
```

Export the result as CSV. The query is a starting point; review the DR4 data
model and known-issues documentation before adopting a production quality
filter. Do not add a blanket RUWE or astrometric-solution filter without
measuring its effect on completeness, especially for bright stars, crowded
fields, binaries, and specialized DR4 source solutions.

Import the downloaded file locally:

```bash
astrooverlay-catalog import-gaia-dr4-csv gaia-dr4-bright.csv \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite" \
    --query-file gaia-dr4-bright.adql
```

The importer records the source file SHA-256 and, when supplied, the exact ADQL
query text in the generated catalog metadata. The importer refuses to overwrite
an existing database. Use `--replace`
only when intentionally rebuilding it:

```bash
astrooverlay-catalog import-gaia-dr4-csv gaia-dr4-bright.csv \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite" --replace
```

Inspect the catalog:

```bash
astrooverlay-catalog verify \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite"
```

Query a 2-degree cone centered at RA 5.5 hours, Dec +22 degrees:

```bash
astrooverlay-catalog cone \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite" \
    --ra-hours 5.5 --dec-degrees 22 --radius-degrees 2 \
    --max-magnitude 12 --limit 200
```

Catalog files are user-prepared data and must not be committed to the source
repository. Keep the original downloaded export and its query details so the
SQLite catalog can be reproduced.

## Next work

1. Validate a real Gaia DR4 pilot export against the live archive schema.
2. Benchmark SQLite build size, import time, cone-query latency, and memory.
3. Add explicit magnitude/quality policies and sky-region bulk preparation.
4. Evaluate HEALPix/Parquet tile ingestion for larger catalogs while retaining
   the local query interface.
5. Add parallax and full time-scale-aware astrometry before plate-solving use.
6. Cross-identify bright stars with Tycho-2 and external astrometric references.
