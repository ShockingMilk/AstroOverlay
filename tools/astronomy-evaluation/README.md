# Astronomy Engine Evaluation

This is a temporary development harness for comparing Skyfield, Astropy,
and PyEphem before selecting AstroOverlay's astronomy provider.

It is deliberately separate from the production package. Evaluation-only
packages and generated ephemeris/reference files are not production runtime
dependencies and must not be committed to Git.

## Requirements

- Python 3.11 or newer.
- A virtual environment.
- Internet access for installing packages.
- Internet access only for explicit ephemeris or JPL Horizons preparation.

## Install the evaluation dependencies

From the AstroOverlay repository root:

```bash
python -m pip install -r tools/astronomy-evaluation/requirements-evaluation.txt
```

These packages are not added to AstroOverlay's runtime dependencies.

## Original fixed-star evaluation

The original fixed-star harness uses its own reference and preparation
workflow. Its existing Skyfield data preparation command is:

```bash
python tools/astronomy-evaluation/run_evaluation.py \
    --prepare-skyfield-data
```

The DE440s file is stored outside the repository:

```text
~/.cache/astrooverlay/astronomy-evaluation/de440s.bsp
```

The expanded solar-system evaluation below has a separate preparation command
because it requires additional JPL planetary-center kernels. Do not assume the
fixed-star preparation command prepares those additional files.

## Expanded solar-system evaluation

The solar-system evaluation is implemented separately in
`tools/astronomy-evaluation/solar_system.py`.

It covers:

- Sun and Moon.
- Mercury, Venus, Mars, Jupiter, and Saturn.
- Multiple observer locations, including a high-latitude case.
- Topocentric apparent azimuth and elevation.
- Local apparent sidereal time.
- Geometric horizon classification.
- Independent JPL Horizons reference comparisons.
- Calculation timing and Python-traced memory allocation.

### Prepare Skyfield kernels

The expanded evaluation preserves the JPL Horizons target IDs for the
planetary centers:

- Sun: `10`
- Moon: `301`
- Mercury: `199`
- Venus: `299`
- Mars: `499`
- Jupiter: `599`
- Saturn: `699`

DE440s contains the Sun, Moon, Mercury, Venus, and the Mars/Jupiter/Saturn
system barycenters. It does not contain the planetary centers `499`, `599`,
and `699`. The barycenters (`4`, `5`, and `6`) are not substitutes for those
centers.

While online, run:

```bash
python tools/astronomy-evaluation/solar_system.py prepare-skyfield-data
```

This prepares or validates the following files in the external cache directory:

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
The excerpt window is derived from the configured case timestamps, with a
one-day margin on either side.

If the four kernel files already exist, the command validates their target
coverage and records a local manifest. This supports adopting files that were
prepared manually using the documented JPL `jplephem excerpt` workflow. If a
valid manifest already exists and covers the configured cases, preparation is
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

- Skyfield loads the local DE440s file and the three local planetary-center
  excerpts. The kernel manifest and SHA-256 values are checked before use.
- Astropy has automatic IERS downloads disabled and uses the local DE440s file.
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
screening thresholds. They must be reviewed against actual results and the
intended production accuracy requirements. The Python memory measurements
are not process RSS measurements and do not include native allocations that
`tracemalloc` cannot observe.

### Important engine differences and open validation

- **Skyfield** uses DE440s plus the three supplemental planetary-center
  excerpts. Its target IDs are validated against the Horizons IDs before the
  run begins.
- **Astropy** is explicitly configured to use the local DE440s file; its
  built-in solar-system ephemeris is not silently substituted. Its resolution
  of Mars, Jupiter, and Saturn currently needs a separate planetary-center
  semantics review. Until that is resolved, those Astropy comparisons should
  be treated as provisional rather than assumed equivalent to Horizons IDs
  `499`, `599`, and `699`.
- **PyEphem** uses its own built-in planetary routines. Its results are
  compared against the same independent Horizons references, but its
  underlying ephemeris is not the DE440s kernel.

Differences are recorded rather than hidden. No library is selected solely
because it is fastest.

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

After the desktop comparison, run the same evaluation on the Raspberry Pi 5.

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

## Decision policy

No library is selected solely because it is fastest. The selected engine must:

1. Pass the shared reference cases.
2. Operate without network access after preparation.
3. Install on the supported Python versions and target hardware.
4. Have acceptable licensing and maintenance characteristics.
5. Support the coordinate and ephemeris features AstroOverlay needs.

The final decision will be documented before the chosen library is added to
AstroOverlay's production dependencies.
