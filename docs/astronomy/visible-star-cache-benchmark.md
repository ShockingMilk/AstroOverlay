# Visible-Star Cache Benchmark

## Purpose

This benchmark evaluates the runtime visible-star cache against fresh
SQLite Gaia DR4 catalog queries.

It measures whether retaining candidate stars and propagating their
coordinates between updates provides a meaningful performance improvement.

The benchmark does not modify production catalog databases or production
cache configuration.

## Requirements

- AstroOverlay development environment
- Python 3.11 or newer
- Existing Gaia DR4 SQLite catalogs
- G18 regional catalogs recommended

No additional Python dependencies are required.

## Catalog regions

The benchmark recognizes:

| Name | Center RA | Center Dec |
| --- | ---: | ---: |
| galactic-center | 266.4051° | -28.9362° |
| galactic-anticenter | 86.4040° | +28.9362° |
| north-pole | 192.8595° | +27.1283° |
| south-pole | 12.8595° | -27.1283° |

## Run

From the AstroOverlay repository root:

```bash
python benchmarks/visible_star_cache_benchmark.py \
    --catalog galactic-center="$HOME/.cache/astrooverlay/catalogs/regional-g18/galactic-center.sqlite" \
    --catalog galactic-anticenter="$HOME/.cache/astrooverlay/catalogs/regional-g18/galactic-anticenter.sqlite" \
    --catalog north-pole="$HOME/.cache/astrooverlay/catalogs/regional-g18/north-pole.sqlite" \
    --catalog south-pole="$HOME/.cache/astrooverlay/catalogs/regional-g18/south-pole.sqlite"
```

The benchmark defaults to 50 measured iterations and 5 warmup iterations.

For a quicker preliminary run:

```bash
python benchmarks/visible_star_cache_benchmark.py \
    --catalog galactic-center="$HOME/.cache/astrooverlay/catalogs/regional-g18/galactic-center.sqlite" \
    --catalog galactic-anticenter="$HOME/.cache/astrooverlay/catalogs/regional-g18/galactic-anticenter.sqlite" \
    --catalog north-pole="$HOME/.cache/astrooverlay/catalogs/regional-g18/north-pole.sqlite" \
    --catalog south-pole="$HOME/.cache/astrooverlay/catalogs/regional-g18/south-pole.sqlite" \
    --repeats 10 \
    --warmups 2 \
    --output benchmark-results/visible-star-cache-pilot.json
```

## Test matrix

Each catalog is evaluated at:

- Field radii: 0.05°, 0.10°, 0.20°
- Magnitude limits: G12, G14, G16, G18

The cache uses:

- 0.25° candidate margin
- 3600-second maximum age for the benchmark
- 0.5 pointing-shift fraction

The longer cache age isolates candidate reuse from routine time-based
refreshes. It is a benchmark setting, not a recommended production setting.

## Measurements

### Timing

The report records:

- Initial cache population time
- Initial fresh query time
- Cached update mean, median, p95, minimum and maximum
- Fresh query mean, median, p95, minimum and maximum
- Mean fresh-query-to-cache speedup
- Forced pointing-refresh time

### Candidate efficiency

The report records:

- Mean and maximum candidate count
- Mean and maximum visible-star count

### Memory

Python allocation measurements are collected with `tracemalloc`.

These figures represent Python-tracked allocations, not total process RSS
or SQLite operating-system page-cache memory.

### Correctness

Every cached result is compared with a fresh catalog query at the same
center, radius, magnitude limit and observation timestamp.

A mismatch terminates the benchmark with an error.

A separate pointing movement check verifies that the cache refreshes
when movement exceeds its configured hysteresis threshold.

## Interpretation

A cached update should generally be faster than a fresh SQLite query,
especially in dense fields.

However, speedup must be considered alongside:

- Candidate count
- Field density
- Magnitude limit
- Refresh frequency
- Memory usage
- Result consistency

A large candidate cache can reduce database activity while increasing
per-update propagation and sorting costs.

Do not change production cache defaults solely from one benchmark result.

## Output

The benchmark writes a JSON report containing:

- Machine and Python information
- Catalog paths, counts and metadata
- Benchmark configuration
- Individual case results
- Timing distributions
- Candidate and visible-star counts
- Memory measurements
- Correctness verification

Keep benchmark reports as evaluation artifacts. They should not be
committed automatically.
