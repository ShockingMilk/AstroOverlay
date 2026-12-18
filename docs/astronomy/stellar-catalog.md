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
photometry, proper motions, parallax, radial velocity, Gaia's
`rv_used_in_astrometry`, `ruwe`, `astrometric_gof_al`, `astrometric_params`,
`unreliable_astrometry`, and each row's `ref_epoch`.

The importer accepts the radial-velocity columns when present but remains
compatible with earlier CSV exports that omit them. Schema version 3 stores
both radial-velocity values. Existing schema-version-2 catalogs remain readable;
they simply have no radial-velocity values. Existing regional G14/G16/G18
databases do not need to be rebuilt.

Gaia DR4 distinguishes two radial-velocity fields:

- `rv_used_in_astrometry` is the radial velocity Gaia used in its astrometric
  solution when accounting for perspective acceleration.
- `radial_velocity` is the published spectroscopic radial velocity.

Propagation prefers `rv_used_in_astrometry`, falling back to `radial_velocity`
when the astrometric value is absent. Both source values are retained so the
choice remains inspectable. Radial velocities are not treated as equally
reliable for every source; downstream quality policy should consider Gaia's
radial-velocity origin, validity, uncertainty, and solution type.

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

## Space-motion propagation

When both Gaia proper-motion components are present, AstroOverlay propagates
the catalog direction from its per-source TCB reference epoch to the requested
observation epoch.

- Proper motion in RA is Gaia's `pmra = mu_alpha*cos(dec)`, in mas/year.
- Proper motion in declination is `pmdec`, in mas/year.
- For positive parallax, the propagation uses a finite-distance Cartesian
  position and velocity. A radial velocity, when available, contributes the
  line-of-sight velocity and perspective acceleration.
- `rv_used_in_astrometry` takes precedence over `radial_velocity`.
- For missing, zero, or negative parallax, propagation falls back to angular
  proper motion. Radial velocity cannot provide a distance by itself and is
  not used in that fallback.
- If either proper-motion component is missing, AstroOverlay leaves the
  catalog position unchanged rather than silently treating an unknown
  component as zero. The record reports whether proper motion is full, partial,
  or unavailable.

The propagated result is a barycentric astrometric direction. It is not yet a
topocentric apparent direction: observer parallax, annual aberration, light
deflection, atmospheric refraction, and camera/telescope pointing are separate
transformations. In particular, the catalog propagation must not be mistaken
for plate solving or a calibrated camera pointing solution.

The spatial-query R*Tree padding accounts conservatively for the maximum
catalog proper motion and radial perspective displacement before exact
propagated-position filtering. Query results remain sorted by angular
separation and stable source ID.

## Gaia Archive pilot query

For new extracts, include both radial-velocity columns when available:

```sql
SELECT
    source_id,
    ref_epoch,
    ra,
    dec,
    pmra,
    pmdec,
    parallax,
    radial_velocity,
    rv_used_in_astrometry,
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
```

The radial-velocity columns are optional at import time. Preserve the exact
ADQL query with each export. Avoid `ORDER BY random_index` for large archive
queries because sorting the full release can exceed TAP execution limits.

Export as CSV and import:

```bash
astrooverlay-catalog import-gaia-dr4-csv gaia-dr4-bright.csv \
    "$HOME/.cache/astrooverlay/catalogs/gaia-dr4-bright.sqlite" \
    --query-file gaia-dr4-bright.adql
```

The importer requires `source_id`, `ref_epoch`, `ra`, and `dec`; the epoch is
read per row, not supplied as a global override. It records the source SHA-256
and query text when provided. Existing databases are not overwritten unless
`--replace` is explicitly passed.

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

## Known limitations

- Positive parallax is used as a distance estimate; its uncertainty is not
  propagated and low-significance parallaxes can yield poor distances.
- Radial-velocity uncertainty and source-specific validity/origin flags are
  retained only partially; the values should not be treated as uniformly
  precise.
- Non-single-star orbital motion, acceleration solutions beyond the linear
  space-motion model, perspective acceleration already encoded in the Gaia
  solution, and covariance propagation need additional treatment.
- Negative parallaxes are preserved but cannot define a physical distance.
- Proper-motion propagation does not apply the observer's annual parallax,
  aberration, light deflection, or atmospheric refraction.

## Next work

1. Validate propagated positions against independent astrometric references,
   including high-proper-motion stars and long time baselines.
2. Add covariance/uncertainty-aware position estimates and radial-velocity
   quality policies.
3. Cross-identify bright stars with Tycho-2 and external references.
4. Evaluate HEALPix/Parquet tiles for larger catalogs.
5. Integrate propagation with observer-specific apparent-place calculations
   and the later plate-solving/camera calibration pipeline.
