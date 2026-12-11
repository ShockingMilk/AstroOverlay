# Astronomy Engine Evaluation

This is a temporary development harness for comparing Skyfield, Astropy,
and PyEphem before selecting AstroOverlay's astronomy provider.

It is deliberately separate from the production package.

## Requirements

- Python 3.11 or newer.
- A virtual environment.
- Internet access for installing packages.
- Internet access only when explicitly preparing the Skyfield ephemeris.

## Install the evaluation dependencies

From the AstroOverlay repository root:

```bash
python -m pip install -r tools/astronomy-evaluation/requirements-evaluation.txt
```

These packages are not added to AstroOverlay's runtime dependencies.

## Prepare Skyfield data

Skyfield needs a JPL planetary ephemeris to calculate a topocentric position
for an observer on Earth.

The evaluation uses DE440s. The data file is stored outside the repository:

```text
~/.cache/astrooverlay/astronomy-evaluation/de440s.bsp
```

While connected to the internet, run:

```bash
python tools/astronomy-evaluation/run_evaluation.py \
    --prepare-skyfield-data
```

This is the only harness operation that intentionally downloads data.

The ephemeris file is not committed to Git.

## Run the evaluation

Run all installed engines:

```bash
python tools/astronomy-evaluation/run_evaluation.py
```

Run one engine:

```bash
python tools/astronomy-evaluation/run_evaluation.py --engine skyfield
python tools/astronomy-evaluation/run_evaluation.py --engine astropy
python tools/astronomy-evaluation/run_evaluation.py --engine pyephem
```

Increase the number of timed calculations:

```bash
python tools/astronomy-evaluation/run_evaluation.py --iterations 1000
```

Save the report:

```bash
python tools/astronomy-evaluation/run_evaluation.py \
    --iterations 1000 \
    --output "$HOME/astrooverlay-astronomy-evaluation.json"
```

## Offline behavior

The harness itself does not request network access during an evaluation run.

- Skyfield uses a local DE440s file and its built-in time tables.
- Astropy has automatic IERS downloads disabled.
- PyEphem uses its installed calculation routines.

To verify actual offline operation, prepare the required packages and
Skyfield data first, then disable network access at the operating-system or
network level before running the evaluation.

A missing Skyfield ephemeris is reported as an unavailable engine. The
harness will not silently download it.

## What is measured

For each engine and test case, the report includes:

- Calculated altitude.
- Calculated azimuth.
- Angular difference from the independent reference.
- Mean calculation time.
- Median calculation time.
- 95th percentile calculation time.
- Peak Python-traced memory allocation.

The memory measurement is Python allocation tracing, not total process
resident memory. Raspberry Pi evaluation should additionally record system
memory and CPU usage.

## Reference calculation limitations

The independent reference uses a conventional Greenwich Mean Sidereal Time
approximation and a spherical coordinate conversion.

It does not model:

- Proper motion.
- Precession.
- Nutation.
- Aberration.
- Polar motion.
- Atmospheric refraction.

The initial tolerance is three arcminutes. This is a screening threshold,
not a statement of the accuracy AstroOverlay will eventually require.

All engines receive the same fixed catalog coordinates and timestamps.
Atmospheric refraction is disabled for the comparison.

## Important scope limitation

This first evaluation pass compares fixed-star coordinate transformations
and observer-relative altitude/azimuth calculations.

It does not yet select a production ephemeris policy, validate planetary
positions, test lunar phases, or establish camera alignment.

Those are separate validation requirements before production integration.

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

No library is selected solely because it is fastest.

The selected engine must:

1. Pass the shared reference cases.
2. Operate without network access after preparation.
3. Install on the supported Python versions and target hardware.
4. Have acceptable licensing and maintenance characteristics.
5. Support the coordinate and ephemeris features AstroOverlay needs.

The final decision will be documented before the chosen library is added
to AstroOverlay's production dependencies.
