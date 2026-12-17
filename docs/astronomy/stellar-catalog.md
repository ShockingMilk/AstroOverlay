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

## Implemented data

The local SQLite catalog retains stable IDs (`gaia_dr4:<source_id>`), positions,
photometry, proper motions, parallax, `ruwe`, `astrometric_gof_al`,
`astrometric_params`, `unreliable_astrometry`, and each row's `ref_epoch`.
Quality flags are preserved rather than silently filtering sources.
`unreliable_astrometry` may be null or true for sources that remain useful;
do not blanket-exclude it. RUWE is retained but should not be treated as the
only quality statistic.

The database uses a 3-D unit-vector R*Tree for candidate selection followed by
exact great-circle filtering. CSV and gzip CSV imports are offline; there is no
automatic download.

## Time scale

Gaia `ref_epoch` is a Julian year on TCB, not UTC. Observation datetimes are
converted with Skyfield's bundled time-scale data from UTC to TDB, then to TCB
using the IAU-defined relation:

`TDB = TCB - LB * (JD_TCB - T0) * 86400 + TDB0`

where `LB = 1.550519768e-8`, `T0 = 2443144.5003725`, and
`TDB0 = -6.55e-5 seconds`. This is local and does not download time data.

Proper motion currently uses `pmra` (including cos(dec)) and `pmdec` with a
spherical tangent update. Parallax/topocentric displacement, radial-velocity
perspective effects, acceleration/non-single-star solutions, and uncertainty
propagation are not yet applied. This is not yet the sole astrometric reference
for precision plate-solving validation.

## Gaia Archive pilot query

Start with a small bright-star pilot. This query uses valid DR4 column names,
includes the per-source reference epoch, and requests a representative sample:

```sql
SELECT TOP 1000
    source_id,
    ref_epoch,
    ra,
    dec,
    pmra,
    pmdec,
    parallax,
    phot_g_mean_mag,
    phot_bp_mean_mag,
    phot_rp_mean_mag,
    ruwe,
    astrometric_gof_al,
    astrometric_params,
    unreliable_astrometry
FROM gaiadr4.gaia_source
WHERE phot_g_mean_mag <= 12
  AND ra IS NOT NULL
  AND dec IS NOT NULL
ORDER BY random_index
```

After validating the export and estimating size, remove `TOP 1000` for the
larger extract. Do not add blanket quality filters without measuring their
effect on completeness, especially for bright stars, crowded fields, binaries,
and specialized source solutions.

Export as CSV and import:

```bash
astrooverlay-catalog import-gaia-dr4-csv gaia-dr4-bright.csv \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite" \
    --query-file gaia-dr4-bright.adql
```

The importer requires `source_id`, `ref_epoch`, `ra`, and `dec`; the epoch is
read per row, not supplied as a global override. It records the source SHA-256
and query text when provided. Existing databases are not overwritten unless
`--replace` is explicitly passed. If you created a database with the earlier
experimental schema, rebuild it from the original CSV with `--replace`.

Verify and query:

```bash
astrooverlay-catalog verify "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite"

astrooverlay-catalog cone "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite" \
    --ra-hours 5.5 --dec-degrees 22 --radius-degrees 2 \
    --max-magnitude 12 --limit 200
```

Before distributing prebuilt extracts, check the current DR4-specific licence
and acknowledgement requirements. Preserve the source export and ADQL query;
catalog data should not be committed to the source repository.

## Next work

1. Validate a real DR4 pilot export against the live archive.
2. Benchmark import time, database size, query latency, and memory.
3. Add explicit magnitude/quality policies and regional bulk preparation.
4. Evaluate HEALPix/Parquet tiles for larger catalogs.
5. Add full space-motion and uncertainty handling before plate-solving use.
6. Cross-identify bright stars with Tycho-2 and external references.
