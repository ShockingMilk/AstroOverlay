# ADR-0001: Select Skyfield with the DE440s ephemeris

- Status: Accepted
- Date: 2026-12-17
- Decision owners: Project owner

## Context

AstroOverlay needs a maintained, cross-platform astronomy engine that can
calculate observer-relative positions for the Sun, Moon, and visible planets
on a Raspberry Pi 5 while supporting local-first, offline observing.

The evaluation compared Skyfield 1.55, Astropy 8.0.3, and PyEphem 4.2.1
against frozen JPL Horizons observer-table references. It covered seven solar
system bodies, three observer locations, and a separate 56-case boundary
suite. It also compared the complete planetary-center kernel set with a lean
DE440s-only configuration.

The reference tolerance of 180 arcseconds and sidereal-time tolerance of ten
seconds were screening thresholds for this evaluation. They are not a final
product accuracy specification.

## Decision

Select **Skyfield 1.55** as the initial production astronomy engine and
**JPL DE440s** as its sole production planetary ephemeris.

Use these DE440s target IDs:

| Body | Target ID | Meaning |
| --- | ---: | --- |
| Sun | 10 | Sun center |
| Moon | 301 | Moon center |
| Mercury | 199 | Mercury center |
| Venus | 299 | Venus center |
| Mars | 4 | Mars-system barycenter |
| Jupiter | 5 | Jupiter-system barycenter |
| Saturn | 6 | Saturn-system barycenter |
| Earth observer | 399 | Earth center |

Mars, Jupiter, and Saturn are intentionally represented by their system
barycenters in the production DE440s-only configuration. The provider and
user-facing documentation must not describe these as planetary centers.

DE440s is prepared explicitly into a per-user cache. Normal application
startup and astronomy calculations must never download ephemeris data.

## Alternatives considered

### PyEphem 4.2.1

PyEphem was the fastest candidate in the measured workloads and passed all
reference and boundary cases. It was not selected because its own project
documentation characterizes it as receiving critical bug fixes rather than
major new development and recommends Skyfield for new projects. Its older
underlying methods are a less attractive foundation for the planned scope.

### Astropy 8.0.3

Astropy passed all tested reference and boundary cases and provides a broad
scientific-coordinate and time ecosystem. It was substantially slower in the
measured workloads and is not selected as the sole production ephemeris
provider. It remains a candidate supporting library for future WCS,
coordinate, or plate-solving integration where its broader capabilities are
useful.

### Skyfield with supplementary planetary-center kernels

The evaluation also tested DE440s plus date-limited Mars, Jupiter, and Saturn
planetary-center excerpts. This remains useful as a high-fidelity evaluation
configuration, but it adds files, cache-management complexity, and coverage
constraints for a very small positional difference in the tested cases.

## Evidence

### Full solar-system evaluation

All three engines passed all 21 desktop reference cases and all 21 Raspberry
Pi smoke cases. The full Pi benchmark used three rounds of 1,000 calculations
per case and produced 189,000 calculations per engine.

| Raspberry Pi 5 measurement | PyEphem | Skyfield | Astropy |
| --- | ---: | ---: | ---: |
| Mean calculation time | 36.62 µs | 3,461.42 µs | 14,576.20 µs |
| Maximum position error | 49.083″ | 47.568″ | 77.059″ |
| Maximum sidereal error | 0.1232 s | 0.1923 s | 0.0690 s |

The timing comparison measures astronomy calculations, not the complete
camera-to-overlay pipeline, plate solving, or rendering.

### Boundary evaluation

All three engines passed all 56 boundary cases. Skyfield's maximum position
error was 49.614 arcseconds and its maximum sidereal error was 0.2049 seconds.
All horizon classifications matched the frozen Horizons references,
including near-horizon, near-zenith, azimuth-wrap, and high-latitude cases.

### DE440s-only versus full planetary-center kernels

On the 56-case Mac comparison, both Skyfield configurations passed all cases
and produced identical horizon classifications. Their maximum position and
sidereal errors were the same to the report's displayed precision. The
maximum positional difference between the configurations was approximately
0.0482 arcseconds; the lean configuration was approximately 1.41 times
faster overall.

A separate center-versus-barycenter diagnostic found maximum differences of
0.000 arcseconds for Mars, 0.033 arcseconds for Jupiter, and 0.036 arcseconds
for Saturn across the three original observer/time cases. These results
support the visual-overlay choice but do not establish a universal bound for
all dates and observing conditions.

## Consequences

- Skyfield becomes a production runtime dependency.
- Production data distribution requires only one JPL kernel file.
- The kernel and checksum manifest live outside the repository.
- Data preparation is explicit; provider initialization is offline-only.
- Missing, corrupt, or incomplete local data must produce a clear error.
- Mars, Jupiter, and Saturn positions use system barycenters, with the
  semantics visible in API documentation and result metadata/docs.
- The evaluation harness and its supplementary-kernel workflows remain
  available; this decision does not delete or rewrite evaluation evidence.
- The production provider remains independent of AstroLab and camera code.
- Raspberry Pi validation of the exact production DE440s-only provider is
  deferred until hardware access is available. The Pi benchmark validated
  Skyfield with the full kernel set, while the 56-case lean-kernel comparison
  was run on macOS. The lean Pi configuration must not be marked Pi-verified.

## Verification

- Run the unit suite and quality checks on the development Mac.
- Verify prepared-kernel checksum and required target IDs before provider use.
- Run the provider with networking disabled after preparing the cache.
- Compare representative positions against the frozen Horizons dataset.
- When the Raspberry Pi is available, repeat the DE440s-only verification
  and record platform, Python, Skyfield, and kernel details.
- Validate accuracy requirements again when camera calibration and actual
  overlay alignment are implemented.

## References

- `tools/astronomy-evaluation/README.md`
- `docs/development/astronomy-boundary-evaluation.md`
- `docs/development/skyfield-kernel-comparison.md`
- `docs/astronomy/skyfield-provider.md`
- JPL DE440s: https://ssd.jpl.nasa.gov/planets/eph_export.html
- Skyfield documentation: https://rhodesmill.org/skyfield/
