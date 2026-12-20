# Gaia DR4 radial-velocity evaluation

## Purpose

This evaluation measures two separate things:

1. Whether AstroOverlay's finite-distance stellar propagation agrees with an
   independent Skyfield `Star`/SSB calculation for real Gaia DR4 sources.
2. How much radial velocity changes propagated directions and whether the
   schema-v3 catalogs change local cone-query latency relative to the original
   catalogs without radial velocity.

It is an offline research tool. It does not modify catalogs or production
behavior, download data, or make Raspberry Pi performance claims.

## Inputs

The tool expects the 12 schema-v3 databases created from the audited regional
exports:

```text
~/.cache/astrooverlay/catalogs/regional-rv-v3/
  g14/{galactic-center,galactic-anticenter,north-pole,south-pole}.sqlite
  g16/{galactic-center,galactic-anticenter,north-pole,south-pole}.sqlite
  g18/{galactic-center,galactic-anticenter,north-pole,south-pole}.sqlite
```

It also needs the original non-RV baseline catalogs. By default it searches
`~/.cache/astrooverlay/catalogs` for exactly one non-RV SQLite database whose
path includes the magnitude tier (`g14`, `g16`, or `g18`) and whose filename
includes the region name. If the original databases are stored elsewhere, use
`--baseline-root`. The tool deliberately fails on missing or ambiguous matches
rather than silently comparing the wrong databases.

## Run

From the repository root with the project virtual environment active:

```bash
python scripts/evaluate-gaia-rv.py
```

Optional controls:

```bash
python scripts/evaluate-gaia-rv.py \
  --baseline-root "$HOME/.cache/astrooverlay/catalogs" \
  --rv-root "$HOME/.cache/astrooverlay/catalogs/regional-rv-v3" \
  --observed-at "2026-12-17T00:00:00Z" \
  --samples-per-rv-path 100 \
  --warmups 2 \
  --runs 15 \
  --output-dir gaia-dr4-rv-evaluation
```

The default observation epoch is fixed to make repeated runs comparable.
Change it explicitly when evaluating a different epoch.

## Propagation validation

For each schema-v3 catalog, the script selects deterministic high-proper-motion
samples with both proper-motion components, positive parallax, and an effective
radial velocity. It separately samples:

- sources with `rv_used_in_astrometry`, which takes precedence;
- sources using `radial_velocity` as the fallback.

Each AstroOverlay position is compared with an independently constructed
Skyfield `Star` observed from the Solar System barycenter at the requested
observation time. The report records angular separation in arcseconds.

For each sampled source, it also calculates the angular difference between
propagation with the effective radial velocity and propagation after both
radial-velocity fields are removed. This isolates the model's RV contribution
for that source and time baseline.

This is a numerical cross-check of the implemented rectilinear space-motion
model, not a claim that Gaia's published astrometry is exact. It does not
include Gaia covariance, radial-velocity uncertainty, binary orbital motion,
observer parallax, aberration, light deflection, refraction, or camera pointing.

## Query benchmark

For each magnitude tier and region, the script benchmarks both the original
baseline catalog and its schema-v3 counterpart using the same center and radii:

- 0.05 degrees
- 0.25 degrees
- 0.50 degrees

It measures both catalog-epoch queries (`observed_at=None`) and propagated
queries at the fixed observation epoch. The default is two warmups and 15
timed runs. The output contains median, p95, maximum, and match count.

The script requires paired catalogs to have equal source counts. Query result
counts are recorded independently because radial velocity can legitimately
move a source across a cone boundary at the chosen epoch.

All timings are local warm-cache measurements on the machine where the script
runs. The previous M1 baseline remains the comparison point; these results do
not establish Raspberry Pi performance.

## Outputs

The output directory contains:

- `summary.json`: configuration, paired database metadata, overall propagation
  statistics, and benchmark row count.
- `propagation-samples.csv`: one row per sampled source, including both Gaia
  radial-velocity values, selected RV path, Skyfield residual, and RV/no-RV
  angular contribution.
- `query-benchmarks.csv`: per-dataset, per-catalog, per-mode, per-radius timing
  results.

Keep the reports alongside the source CSVs, ADQL, audit report, and source
hashes. Do not commit generated SQLite databases or machine-specific benchmark
outputs unless deliberately publishing a reproducible evaluation artifact.

## Interpreting results

- A small Skyfield residual demonstrates agreement between the two numerical
  implementations for the sampled inputs; it does not establish Gaia source
  quality.
- RV contribution depends on distance, radial velocity, transverse motion, and
  time baseline. Many stars will show a very small angular change over a short
  baseline.
- A performance difference between baseline and schema v3 may include SQL
  aggregate overhead and the extra propagation calculations. Compare matching
  region, radius, epoch mode, and run configuration.
- Review maximum errors and individual CSV rows, not only aggregate medians.
  Investigate outliers before treating a global tolerance as acceptable.
