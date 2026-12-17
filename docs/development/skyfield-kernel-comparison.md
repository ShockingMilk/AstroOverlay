# Skyfield kernel-footprint comparison

This is an isolated, development-only comparison. It does not modify the
existing evaluator, boundary cases, frozen Horizons references, kernel cache,
production code, or dependencies.

## What is compared

Both configurations run the same 56 boundary cases against the same frozen
JPL Horizons references:

1. **Full planetary centers:** DE440s plus the three supplemental excerpts,
   resolving Mars/Jupiter/Saturn to SPK targets 499/599/699.
2. **DE440s-only:** DE440s alone, resolving Mars/Jupiter/Saturn to system
   barycenters 4/5/6.

The DE440s-only adapter verifies the DE440s checksum against the existing
manifest and opens only `de440s.bsp`. It does not load the supplemental files.
The full configuration uses the existing `SkyfieldAdapter`, which verifies
and loads the complete four-file set.

The helper reuses `solar_system.py` for case/reference validation, angular
separation, horizon classification, benchmark measurements, and report
formatting. It does not make network requests.

## Prerequisites

- Run from the AstroOverlay repository root.
- Use the existing astronomy evaluation virtual environment.
- Skyfield and the existing four-kernel cache must already be prepared.
- The 56-case boundary file and its frozen Horizons reference file must exist.

Expected files:

- `tools/astronomy-evaluation/solar-system-boundary-cases.json`
- `~/.cache/astrooverlay/astronomy-evaluation/solar-system-boundary-references.json`
- `~/.cache/astrooverlay/astronomy-evaluation/skyfield-kernels.json`
- `de440s.bsp` and the three supplemental kernel excerpts in that cache.

No kernel download, reference preparation, or cache rewrite is performed.

## Run

First run the focused tests:

```bash
pytest -q tests/test_skyfield_kernel_comparison.py
```

Then run the comparison with 1,000 iterations per case and configuration:

```bash
python tools/astronomy-evaluation/compare_skyfield_kernels.py \
    --iterations 1000 \
    --output "$HOME/astrooverlay-skyfield-kernel-comparison.json"
```

Optional paths can be supplied with `--cases`, `--references`, `--cache-dir`,
and `--evaluator`. The command requires exactly the established 56-case
boundary matrix to prevent accidentally comparing a different test set.

For an explicit offline verification, disable networking at the operating
system or network level before running the comparison. The script itself
contains no network client and uses Skyfield's builtin timescale data.

## Report interpretation

The JSON report includes, for each configuration:

- Pass/fail against each frozen Horizons reference.
- Maximum angular position error and maximum sidereal-time error.
- Per-case mean, median, and p95 calculation time.
- Peak and retained Python-traced allocation.
- Every case's horizon classification.
- SHA-256 hashes of the case file, reference file, and DE440s kernel.
- The kernel filenames and outer-planet SPK target IDs used.

It also reports whether all 56 cases passed in each configuration and
whether the two configurations produced identical geometric horizon
classifications.

The existing 180-arcsecond position and 10-second sidereal tolerances are
screening limits, not final product accuracy guarantees. Python-traced memory
is not total process RSS. This is an astronomy-kernel comparison, not a
camera-to-overlay pipeline benchmark.

## Decision rule

The DE440s-only configuration is a reasonable packaging choice only if:

1. All 56 cases pass the existing Horizons screening tolerances.
2. Horizon classifications match the full-center configuration in all cases.
3. Its maximum position and sidereal errors remain acceptable relative to
   the full-center results and the intended overlay use.
4. The smaller file set and simpler cache/integrity management justify any
   accuracy difference.

Do not describe system barycenters as planetary centers. If the lean
configuration is selected, document the approximation explicitly. If it
fails or introduces unacceptable differences, retain the full planetary-center
configuration.

No production kernel choice is made automatically by this script.
