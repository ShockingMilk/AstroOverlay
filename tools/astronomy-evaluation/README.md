# Astronomy Engine Evaluation

This is a development harness for comparing astronomy engines against
independent JPL Horizons references. It remains deliberately separate from
the production package and preserves the full planetary-center evaluation
configuration used to make the production decision.

## Requirements

- Python 3.11 or newer.
- A virtual environment.
- Internet access for installing packages.
- Internet access only for explicit ephemeris or JPL Horizons preparation.

Install the evaluation dependencies:

```bash
python -m pip install -r tools/astronomy-evaluation/requirements-evaluation.txt
```

Skyfield is also a production runtime dependency. Astropy, PyEphem, and the
additional evaluation tooling remain development-only dependencies.

## Original fixed-star evaluation

The original fixed-star harness uses its own reference and preparation
workflow. Its existing Skyfield data preparation command is:

```bash
python tools/astronomy-evaluation/run_evaluation.py \
    --prepare-skyfield-data
```

The fixed-star evaluation cache is outside the repository:

```text
~/.cache/astrooverlay/astronomy-evaluation/
```

The expanded solar-system evaluation has a separate preparation command
because it requires additional JPL planetary-center kernels. Do not assume
the fixed-star preparation command prepares those additional files.

## Expanded solar-system evaluation

The solar-system evaluation is implemented separately in
`tools/astronomy-evaluation/solar_system.py`.

It covers:

- Sun and Moon.
- Mercury, Venus, Mars, Jupiter, and Saturn.
- Multiple observer locations, including high-latitude cases.
- Topocentric apparent azimuth and elevation.
- Local apparent sidereal time.
- Geometric horizon classification.
- Independent JPL Horizons reference comparisons.
- Calculation timing and Python-traced memory allocation.

### Prepare Skyfield evaluation kernels

The expanded evaluation deliberately preserves the JPL Horizons planetary
center target IDs:

- Sun: `10`
- Moon: `301`
- Mercury: `199`
- Venus: `299`
- Mars: `499`
- Jupiter: `599`
- Saturn: `699`

DE440s contains the Sun, Moon, Mercury, Venus, and the Mars/Jupiter/Saturn
system barycenters. It does not contain planetary centers `499`, `599`, and
`699`. The evaluation therefore supplements DE440s with planetary-center
excerpts so that it can compare like target semantics with Horizons.

While online, run:

```bash
python tools/astronomy-evaluation/solar_system.py prepare-skyfield-data
```

This prepares or validates the following files in the evaluation cache:

```text
~/.cache/astrooverlay/astronomy-evaluation/
    de440s.bsp
    mars-2026.bsp
    jupiter-2026.bsp
    saturn-2026.bsp
    skyfield-kernels.json
```

The three planetary-center files are date-limited excerpts from the official
JPL satellite ephemeris kernels `mar099.bsp`, `jup365.bsp`, and `sat441l.bsp`.
The excerpt window is derived from configured case timestamps, with a one-day
margin on either side.

If the four kernel files already exist, the command validates their target
coverage and records a local manifest. This supports adopting files prepared
manually using the documented JPL `jplephem excerpt` workflow. If a valid
manifest already exists and covers the configured cases, preparation is
idempotent and does not download the files again.

To explicitly refresh the complete kernel set:

```bash
python tools/astronomy-evaluation/solar_system.py prepare-skyfield-data \
    --overwrite
```

The manifest records source URLs, target IDs, date coverage, preparation time,
and SHA-256 checksums. The checksums detect local changes; they are not digital
signatures and do not independently authenticate the downloaded source.

The kernel files and manifest remain outside the repository. Do not commit
them to Git.

### Prepare JPL Horizons references

This is a separate, explicit online operation:

```bash
python tools/astronomy-evaluation/solar_system.py prepare
```

The default reference file is:

```text
~/.cache/astrooverlay/astronomy-evaluation/solar-system-references.json
```

The preparation operation records:

- JPL Horizons source.
- Query parameters for every case.
- Observer coordinates and elevation.
- UTC observation timestamps.
- Airless apparent AZ/EL convention.
- Local apparent sidereal time.
- Raw Horizons result text.
- Preparation timestamp.

The command refuses to overwrite an existing reference dataset unless
`--overwrite` is supplied. Do not commit the generated reference file to Git.

### Run the expanded evaluation

After the kernel set and Horizons references have been prepared:

```bash
python tools/astronomy-evaluation/solar_system.py run
```

Run one engine:

```bash
python tools/astronomy-evaluation/solar_system.py run --engine skyfield
python tools/astronomy-evaluation/solar_system.py run --engine astropy
python tools/astronomy-evaluation/solar_system.py run --engine pyephem
```

Increase the number of timed calculations and save a report:

```bash
python tools/astronomy-evaluation/solar_system.py run \
    --iterations 1000 \
    --output "$HOME/astrooverlay-solar-system-evaluation.json"
```

### Offline operation

The `run` command reads only the frozen local Horizons reference file and
local ephemeris data. It does not call JPL Horizons or download missing data.

- Skyfield loads the local DE440s file and three local planetary-center
  excerpts. The kernel manifest and SHA-256 values are checked before use.
- Astropy has automatic IERS downloads disabled and uses the local DE440s file
  with explicit SPK segment chains.
- PyEphem uses its installed calculation routines.

A missing kernel, missing target, or checksum mismatch is reported rather than
silently triggering a download. To verify actual offline operation, prepare
all required files first, then disable network access at the operating-system
or network level before running.

### Coordinate conventions and limitations

The independent solar-system reference uses JPL Horizons observer-table
quantities:

- Quantity 4: apparent azimuth and elevation.
- Quantity 7: local apparent sidereal time.
- `APPARENT=AIRLESS`: atmospheric refraction disabled.
- `CENTER=coord`: geodetic topocentric observer.
- `TIME_TYPE=UT`: UTC-based input/output time convention.

Azimuth is clockwise from geographic north. Elevation is relative to the
local geometric horizon.

Local apparent sidereal time is not local mean sidereal time. They must not
be treated as interchangeable. Horizon classification is only a geometric
altitude comparison; it does not establish practical visibility or
observability.

The three-minute positional and ten-second sidereal tolerances are initial
screening thresholds. They are not a final product accuracy specification.
The Python memory measurements are not process RSS measurements and do not
include native allocations that `tracemalloc` cannot observe.

## Evaluation results and production decision

The full solar-system evaluation covered 21 cases. All three engines passed
all desktop and Raspberry Pi cases. All three also passed the 56-case boundary
suite, including horizon, near-zenith, azimuth-wrap, and high-latitude cases.

The Raspberry Pi 5 full benchmark used three rounds of 1,000 calculations per
case. Average calculation times were approximately:

| Engine | Mean calculation time |
| --- | ---: |
| PyEphem 4.2.1 | 36.62 µs |
| Skyfield 1.55 | 3,461.42 µs |
| Astropy 8.0.3 | 14,576.20 µs |

PyEphem was fastest, but engine selection also considered maintenance,
features, coordinate support, and the intended project scope. The accepted
production decision is **Skyfield 1.55 with DE440s only**, recorded in
[ADR-0001](../../docs/architecture/decisions/0001-skyfield-and-de440s.md).

The Mac 56-case comparison found the DE440s-only configuration passed all
cases with the same horizon classifications as the full planetary-center
configuration. Maximum positional difference between configurations was
approximately 0.0482 arcseconds; DE440s-only was approximately 1.41 times
faster overall. The tested center-versus-barycenter differences for Mars,
Jupiter, and Saturn were at most 0.036 arcseconds across the original three
observer/time cases. These are measured results, not a universal error bound.

### Keep evaluation and production caches separate

The evaluation harness continues to use its full planetary-center kernel set
so the Horizons comparison remains reproducible:

```text
~/.cache/astrooverlay/astronomy-evaluation/
```

The production provider uses only DE440s and its own manifest:

```text
~/.cache/astrooverlay/ephemeris/
```

Do not copy the evaluation manifest into the production cache or treat the
evaluation's supplementary kernels as production dependencies. Production
data preparation and provider usage are documented in
[`docs/astronomy/skyfield-provider.md`](../../docs/astronomy/skyfield-provider.md).

The exact DE440s-only production provider has not yet been validated on the
Raspberry Pi 5. The Pi benchmark above used the full supplementary-kernel
configuration; it must not be reported as a completed Pi test of the lean
production configuration.

## Fixed-star reference limitations

The original fixed-star evaluation uses a conventional Greenwich Mean
Sidereal Time approximation and a spherical coordinate conversion. It does
not model proper motion, precession, nutation, aberration, polar motion, or
atmospheric refraction. Its initial tolerance is a screening threshold, not a
statement of the accuracy AstroOverlay will eventually require.

The expanded solar-system evaluation uses the independent JPL Horizons
observer-table references described above; do not apply the fixed-star
reference description to the solar-system results.

## Raspberry Pi evaluation

Record:

- Raspberry Pi model and operating-system version.
- Python version and architecture.
- Installed astronomy library versions.
- Mean and p95 calculation times.
- Peak Python-traced allocation.
- System memory use.
- Whether the run completed with networking disabled.

Do not compare Mac and Raspberry Pi timing as if they were equivalent
hardware benchmarks. The useful comparison is the relative behavior of the
libraries on each machine.

## Evaluation policy

The evaluation harness is retained as reproducible engineering evidence.
Its full-center kernel setup is intentionally distinct from the production
DE440s-only configuration. Do not delete or silently simplify the harness as
part of production implementation work.
