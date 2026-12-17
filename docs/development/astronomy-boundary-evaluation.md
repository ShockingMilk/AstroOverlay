# AstroOverlay boundary-condition evaluation

This is a development-only extension to the solar-system engine evaluation.
It does not change production code or dependencies.

## Generate deterministic boundary cases

Run from the repository root with the astronomy evaluation environment active
and the existing local Skyfield kernel cache prepared:

```bash
python tools/astronomy-evaluation/prepare_boundary_cases.py
```

The helper uses the existing Skyfield adapter to find:
- Solar positions at -0.05° and +0.05° altitude near a horizon crossing.
- A solar position within 1° of the zenith.
- A solar position within 2° of north, exercising azimuth wraparound.
- Tromsø and Longyearbyen high-latitude observations.
- Samples one day plus one hour inside both ends of the covered date range.

It creates `tools/astronomy-evaluation/solar-system-boundary-cases.json`.
Each discovered observer timestamp is crossed with all seven bodies, producing
a shared test matrix for PyEphem, Skyfield, and Astropy. Candidate discovery is
offline; it makes no Horizons requests.

If the output already exists, use `--overwrite` intentionally.

## Prepare independent references

This operation contacts JPL Horizons and should be run separately:

```bash
python tools/astronomy-evaluation/solar_system.py prepare \
    --cases tools/astronomy-evaluation/solar-system-boundary-cases.json \
    --output "$HOME/.cache/astrooverlay/astronomy-evaluation/solar-system-boundary-references.json"
```

## Evaluate all engines

Use a small iteration count because this is a correctness suite, not a performance
benchmark:

```bash
python tools/astronomy-evaluation/solar_system.py run \
    --cases tools/astronomy-evaluation/solar-system-boundary-cases.json \
    --references "$HOME/.cache/astrooverlay/astronomy-evaluation/solar-system-boundary-references.json" \
    --iterations 1 \
    --output "$HOME/astrooverlay-boundary-evaluation.json"
```

Run each engine independently if desired by adding `--engine skyfield`,
`--engine astropy`, or `--engine pyephem`.

## Interpretation

- The frozen Horizons file is the independent positional and sidereal reference.
- The existing 180-arcsecond and 10-second tolerances remain screening limits;
  passing them does not establish final application accuracy.
- Horizon cases should land on opposite sides of the geometric horizon.
- The zenith case tests coordinate behavior where azimuth becomes ill-conditioned.
- The north-azimuth case tests circular wraparound; compare angular separation,
  never raw subtraction of azimuth values.
- High-latitude cases test observer geometry and visibility classification.
- Coverage samples remain inside the one-day safety margin used by the existing
  kernel-preparation workflow, avoiding interpolation at SPK segment endpoints
  while still exercising dates near both ends of the prepared coverage.
- The seven-body Cartesian matrix means non-Sun bodies are also evaluated at
  the boundary-focused observer times. Their positions are useful general
  regression cases, but the labels describe the Sun-selected geometry.

The helper writes a candidate case file only. It does not modify the existing
case file, kernel cache, references, production dependencies, or application.
