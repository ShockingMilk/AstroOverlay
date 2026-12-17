# AstroOverlay — Project Status

**Last updated:** 2026-12-17  
**Repository:** `ShockingMilk/AstroOverlay`  
**Project stage:** Astronomy foundation; production provider implementation in progress  
**Current milestone:** Skyfield / DE440s production provider

---

## 1. Project purpose

AstroOverlay is an independent, camera-first augmented-reality astronomy
application. It calculates astronomical information and renders overlays
onto live telescope camera frames. The initial integration target is AstroLab
running on a Raspberry Pi 5 with a Sony IMX477 camera.

AstroOverlay remains independent of AstroLab and must not take ownership of
camera lifecycle, frame acquisition, or display responsibilities.

## 2. Current architecture boundaries

### AstroLab responsibilities

- Camera initialization and lifecycle.
- Picamera2 integration.
- Frame acquisition.
- Tkinter event loop and application UI.
- Preview presentation and display.

### AstroOverlay responsibilities

- Astronomy calculations.
- Catalog and celestial-object models.
- Coordinate transformations.
- Calibration and plate-solving integration.
- Object tracking and target acquisition.
- Overlay generation and compositing.

AstroOverlay must not modify the original camera frame. Its compositor
returns a new frame. The integration must not claim accurate sky alignment
without validated calibration or plate solving.

## 3. Completed foundation

- Initial Python package structure.
- Camera-frame abstraction and provider-independent interfaces.
- AstroLab frame adapter foundation.
- Coordinate and celestial-object models.
- Overlay compositing pipeline.
- Configuration models and validation.
- Observer and observing-context models.
- Optics and field-of-view calculations.
- Calibration models and persistence foundation.
- Documentation, automated tests, and CI foundation.

The user reported 73 tests passing after the initial foundation batches.

## 4. Astronomy-engine evaluation — complete

Development-only evaluation tools remain in `tools/astronomy-evaluation/`.
They compare Skyfield 1.55, Astropy 8.0.3, and PyEphem 4.2.1 against frozen
JPL Horizons observer-table references. Evaluation dependencies remain
separate from production runtime dependencies except that the selected
Skyfield engine is now being added as a production dependency.

### Full solar-system evaluation

The evaluation covered Sun, Moon, Mercury, Venus, Mars, Jupiter, and Saturn
for three observer/time cases, plus a separate 56-case boundary suite.
All three engines passed the 21 solar-system reference cases on desktop and
Raspberry Pi. All three also passed all 56 boundary cases.

Raspberry Pi 5 full benchmark (three rounds, 1,000 iterations per case):

| Engine | Mean calculation time | Maximum position error | Maximum sidereal error |
| --- | ---: | ---: | ---: |
| PyEphem 4.2.1 | 36.62 µs | 49.083″ | 0.1232 s |
| Skyfield 1.55 | 3,461.42 µs | 47.568″ | 0.1923 s |
| Astropy 8.0.3 | 14,576.20 µs | 77.059″ | 0.0690 s |

The benchmark measured astronomy calculations, not the complete camera-to-
overlay pipeline, plate solving, or rendering. Python-traced allocation
measurements are not total process RSS.

### Boundary and kernel comparison

All engines passed 56/56 boundary cases. Skyfield's maximum position error
was 49.614 arcseconds and maximum sidereal error was 0.2049 seconds. All
horizon classifications matched the frozen Horizons references.

The Mac 56-case comparison of the full planetary-center kernel set and
DE440s-only configuration found both passed all cases with matching horizon
classifications. The maximum positional difference was approximately
0.0482 arcseconds and the DE440s-only configuration was approximately
1.41 times faster overall.

The center-versus-barycenter diagnostic measured maximum differences of
0.000 arcseconds for Mars, 0.033 arcseconds for Jupiter, and 0.036 arcseconds
for Saturn across the three original observer/time cases. These results
support the visual-overlay tradeoff but do not establish a universal bound.

## 5. Accepted architecture decision

ADR-0001 selects Skyfield 1.55 and the JPL DE440s ephemeris as the initial
production configuration.

Production target IDs:

| Body | DE440s ID | Semantics |
| --- | ---: | --- |
| Sun | 10 | Sun center |
| Moon | 301 | Moon center |
| Mercury | 199 | Mercury center |
| Venus | 299 | Venus center |
| Mars | 4 | Mars-system barycenter |
| Jupiter | 5 | Jupiter-system barycenter |
| Saturn | 6 | Saturn-system barycenter |
| Earth observer | 399 | Earth center |

The production cache contains only `de440s.bsp` and its integrity manifest.
The supplementary planetary-center kernels remain available to the
unchanged evaluation harness and are not production runtime requirements.

## 6. Current production implementation batch

The current implementation batch introduces:

- Provider-independent solar-system body and position models.
- A Skyfield provider using topocentric apparent coordinates.
- DE440s explicit preparation and SHA-256 manifest validation.
- Offline-only provider initialization; no runtime download fallback.
- A console command to prepare or verify the local ephemeris.
- ADR-0001 and production provider documentation.
- Tests for data validation, body target semantics, and provider behavior.

This batch is not complete until applied to the local checkout and tested.
The Raspberry Pi validation of the exact DE440s-only production configuration
is deferred until the hardware is available. The Pi's full-kernel benchmark
does not count as verification of the lean production configuration.

## 7. Remaining work

### Astronomy foundation

- [ ] Apply and test the production provider batch.
- [ ] Verify desktop offline operation with networking disabled.
- [ ] Validate the DE440s-only provider on Raspberry Pi 5.
- [ ] Select a star catalog and document its provenance/licensing.
- [ ] Implement catalog lookup and filtering.
- [ ] Add object visibility calculations.
- [ ] Define and test coordinate transformation boundaries.

### Calibration and overlays

- [ ] Evaluate plate-solving options.
- [ ] Detect stars and solve camera orientation.
- [ ] Validate image scale, field of view, crop, and rotation.
- [ ] Render calibrated star positions.
- [ ] Add constellations and labels.
- [ ] Integrate with AstroLab and validate actual observing performance.

### Later application work

- [ ] Solar-system overlay layers and Moon phase.
- [ ] Target acquisition and field-of-view detection.
- [ ] Deep-sky catalogs and observing records.
- [ ] Optional educational and Universe Explorer integration.

## 8. Important constraints

- Python minimum version: 3.11.
- NumPy requirement: `>=1.26,<3.0`.
- Skyfield is the selected production astronomy engine.
- Keep Astropy and PyEphem as evaluation-only dependencies for now.
- Keep the application local-first and offline-capable.
- Do not require an internet connection for normal observing.
- Do not commit large ephemeris or catalog datasets.
- Do not hard-code private infrastructure or personal details.
- Do not claim camera alignment before calibration is validated.
- Keep the original camera frame unmodified.
- Preserve modular, responsibility-based architecture.

## 9. Repository and workflow rules

The GitHub repository is the durable project source of truth. Before
changing code, inspect the current branch, working tree, recent commits,
project documentation, shared `ShockingMilk/project-foundation` standards,
implementation, and tests.

Do not assume the local checkout matches GitHub. Do not overwrite uncommitted
work. Do not commit or push without explicit user approval. The user prefers
complete file contents, coherent batches, and exact test commands.

**This document must be updated at the end of each meaningful milestone.**
