# Visible-Star Cache Benchmark

## Purpose

This benchmark evaluates the adaptive visible-star runtime strategy against
fresh SQLite Gaia DR4 catalog queries. It compares repeated candidate
propagation with exact per-update spatial-index queries and verifies that both
produce identical visible-star IDs and ordering.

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
catalog_dir="$HOME/.cache/astrooverlay/catalogs/regional-g18"

python benchmarks/visible_star_cache_benchmark.py \
    --catalog "galactic-center=$catalog_dir/galactic-center-g18.sqlite" \
    --catalog "galactic-anticenter=$catalog_dir/galactic-anticenter-g18.sqlite" \
    --catalog "north-pole=$catalog_dir/north-pole-g18.sqlite" \
    --catalog "south-pole=$catalog_dir/south-pole-g18.sqlite" \
    --output benchmark-results/visible-star-cache-adaptive.json
```

The benchmark defaults to 50 measured iterations, 5 warmup iterations, and a
maximum of 1,500 retained candidates. The threshold can be varied with
`--max-cached-candidates` to evaluate another crossover point.

For a quicker preliminary run:

```bash
catalog_dir="$HOME/.cache/astrooverlay/catalogs/regional-g18"

python benchmarks/visible_star_cache_benchmark.py \
    --catalog "galactic-center=$catalog_dir/galactic-center-g18.sqlite" \
    --catalog "galactic-anticenter=$catalog_dir/galactic-anticenter-g18.sqlite" \
    --catalog "north-pole=$catalog_dir/north-pole-g18.sqlite" \
    --catalog "south-pole=$catalog_dir/south-pole-g18.sqlite" \
    --repeats 10 \
    --warmups 2 \
    --output benchmark-results/visible-star-cache-adaptive-pilot.json
```

To compare thresholds without changing source code, rerun with values such as
`--max-cached-candidates 750` or `--max-cached-candidates 2500`, writing each
report to a distinct output path.

## Test matrix

Each catalog is evaluated at:

- Field radii: 0.05°, 0.10°, 0.20°
- Magnitude limits: G12, G14, G16, G18

The benchmark uses:

- 0.25° candidate margin
- 3600-second maximum age
- 0.5 pointing-shift fraction
- Configurable maximum retained candidate count (default 1,500)

The longer cache age isolates candidate reuse from routine time-based
strategy refreshes. It is a benchmark setting, not a recommended production
setting.

## Measurements

### Timing

The report records initial adaptive update time, fresh query time, and mean,
median, p95, minimum, and maximum repeated-update timings. It also records
forced strategy-refresh time and mean fresh-query-to-adaptive speedup.

### Strategy and candidate efficiency

Each case records the selected strategy and strategy counts during measured
iterations:

- `cached_candidates`: retain and propagate the margin-query candidate set.
- `direct_query`: issue an exact-cone catalog query on every update.

Candidate counts are reported for both strategies. In direct mode they are
from the most recent margin strategy-selection query and are not retained in
memory. Visible-star counts are reported separately.

### Memory

Python allocation measurements are collected with `tracemalloc`. These
figures represent Python-tracked allocations, not total process RSS or SQLite
operating-system page-cache memory. The report includes the selected memory
strategy and candidate count.

### Correctness

Every adaptive result is compared with a fresh catalog query at the same
center, radius, magnitude limit, and observation timestamp. Comparisons check
the ordered Gaia source IDs, not merely the count.

A separate pointing movement check verifies that the strategy-selection
refresh occurs when movement exceeds the configured hysteresis threshold.
Any mismatch terminates the benchmark with an error.

## Interpretation

The 1,500-candidate default is a starting point derived from the current
four-region G18 pilot. It is not a guarantee that one strategy wins on every
machine or catalog. Evaluate timing alongside candidate count, field density,
magnitude limit, refresh frequency, and memory.

The initial strategy-selection update includes a margin query and, when direct
mode is selected, an exact query. That startup cost is reported separately
from repeated-update timings. Direct mode then performs only the exact query
on each ordinary update.

Do not change production defaults solely from one benchmark run. Compare
multiple thresholds on the target Mac and Raspberry Pi hardware before
finalizing runtime tuning.

## Output

The benchmark writes a JSON report containing machine and Python information,
catalog paths/counts/metadata, configuration, per-case strategy selection,
timing distributions, candidate and visible-star counts, memory measurements,
and correctness verification. Keep benchmark reports as evaluation artifacts;
they should not be committed automatically.
