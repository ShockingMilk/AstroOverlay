# AstroOverlay — Project Status

**Last updated:** 2026-12-11  
**Repository:** `ShockingMilk/AstroOverlay`  
**Project stage:** Foundation complete; astronomy-engine evaluation in progress  
**Current milestone:** Expanded astronomy-engine evaluation

---

## 1. Project purpose

AstroOverlay is an independent, camera-first augmented-reality astronomy
application. It calculates astronomical information and renders overlays
onto live telescope camera frames.

The initial integration target is AstroLab running on a Raspberry Pi 5
with a Sony IMX477 camera.

AstroOverlay remains independent of AstroLab and must not take ownership
of camera lifecycle, frame acquisition, or display responsibilities.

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
returns a new frame.

The integration must not claim accurate sky alignment without validated
calibration or plate solving.

## 3. Completed work

### Foundation — complete

- Initial Python package structure.
- Camera-frame abstraction.
- Camera-provider-independent interfaces.
- AstroLab frame adapter foundation.
- Coordinate and celestial-object models.
- Overlay compositing pipeline.
- Configuration models and validation.
- Observer and observing-location models.
- Optics and field-of-view calculations.
- Calibration models and persistence foundation.
- Documentation and automated tests.
- CI foundation.

The user reported 73 tests passing after the initial foundation batches.

### Astronomy-engine evaluation harness — complete

Development-only evaluation tools are located in:

`tools/astronomy-evaluation/`

The harness compares:

- Skyfield
- Astropy
- PyEphem

These libraries are evaluation dependencies only. None has been selected
as an AstroOverlay production dependency.

The harness includes:

- Shared observation inputs.
- Engine adapters.
- Fixed-star reference cases.
- Independent reference calculations.
- Accuracy comparisons.
- Offline checks.
- Performance measurements.
- Memory-allocation measurements.
- JSON evaluation reports.

The harness was pushed to the public GitHub repository.

### Fixed-star evaluation — complete

The user installed and evaluated:

- Skyfield 1.55
- Astropy 8.0.3
- PyEphem 4.2.1

Environment:

- macOS 27.2.1
- Apple arm64
- Python 3.12.16

The Skyfield DE440s ephemeris was explicitly prepared and stored outside
the repository:

`~/.cache/astrooverlay/astronomy-evaluation/de440s.bsp`

All three engines passed all four fixed-star reference cases after the
independent reference calculation was corrected to include IAU 1976
precession from J2000 to mean-of-date.

Maximum reference errors:

| Engine | Maximum error |
| --- | ---: |
| Skyfield | 18.4000 arcsec |
| Astropy | 18.4029 arcsec |
| PyEphem | 18.9351 arcsec |

Maximum pairwise engine separation across the cases was approximately
1.715 arcsec.

All three engines also passed the offline evaluation after the required
data had been prepared.

### Corrected performance benchmark — complete

The timing methodology was corrected so `tracemalloc` does not run during
the timed calculations.

The 1,000-iteration macOS benchmark reported:

| Engine | Mean calculation time | P95 |
| --- | ---: | ---: |
| PyEphem | 2.2508 µs | 2.5830 µs |
| Skyfield | 640.7846 µs | 1,180.8329 µs |
| Astropy | 1,399.3742 µs | 1,464.9160 µs |

Memory values are Python-traced allocations only. They are not total
process memory or RSS measurements.

These results are desktop measurements and must not be treated as
Raspberry Pi performance results.

## 4. Current evaluation conclusions

- All three engines are viable candidates for further evaluation.
- Fixed-star accuracy and cross-engine agreement are excellent for the
  tested cases.
- PyEphem was fastest in the fixed-star benchmark.
- Skyfield had intermediate calculation time.
- Astropy had the highest calculation time of the three.
- All three operated offline under the tested conditions after preparation.
- No production astronomy engine has been selected.

Fixed-star results do not establish planetary accuracy, lunar accuracy,
or complete suitability for production.

## 5. Current milestone — expanded astronomy evaluation

The next evaluation must expand beyond fixed stars.

Required coverage:

1. Sun.
2. Moon.
3. Mercury.
4. Venus.
5. Mars.
6. Jupiter.
7. Saturn.
8. Observer-relative altitude and azimuth.
9. Local sidereal time with clearly defined semantics.
10. Horizon and coordinate boundary cases.
11. Offline evaluation with prepared local data.
12. Comparable performance and memory measurements.

### Independent references

Solar-system reference values must come from an independent source,
not from one of the candidate engines.

The planned reference source is JPL Horizons.

Reference preparation must be explicit. Store the resulting reference
dataset locally with provenance, including:

- Source and query settings.
- Observation timestamps.
- Observer coordinates and elevation.
- Coordinate frame and reference system.
- Time-scale conventions.
- Atmospheric/refraction settings.
- Units and reference tolerances.

Do not silently download reference data during evaluation.

Do not manufacture reference coordinates or use a candidate engine as
the independent authority.

### Comparison conventions

The expanded evaluation must establish consistent conventions for:

- UTC input timestamps.
- Topocentric observer location.
- Apparent versus geometric coordinates.
- Atmospheric refraction disabled for airless comparisons.
- Local apparent versus local mean sidereal time.
- Azimuth convention and normalization.
- Altitude convention.
- Coordinate frames and epochs.

If a candidate engine cannot reproduce the selected convention, document
the limitation rather than silently comparing unlike quantities.

### Horizon classification

Horizon visibility is a geometric altitude comparison against a
configurable threshold.

It is not equivalent to practical observability.

Actual observing conditions can also depend on daylight, atmospheric
conditions, obstructions, equipment, and other factors.

### Boundary cases

Include tests for:

- Objects above the horizon.
- Objects below the horizon.
- Objects close to the horizon.
- Objects close to the zenith.
- Azimuth wraparound near 0°/360°.
- High latitudes and varied observer locations.
- Time and date boundaries where relevant.

## 6. Remaining work

### Evaluation work

- [ ] Implement solar-system reference preparation.
- [ ] Record JPL Horizons query provenance.
- [ ] Add solar-system reference cases.
- [ ] Extend the common adapter interface as needed.
- [ ] Add Sun, Moon, and planet calculations.
- [ ] Add local sidereal-time comparisons.
- [ ] Add horizon and boundary tests.
- [ ] Add independent-reference accuracy checks.
- [ ] Preserve offline operation.
- [ ] Update evaluation reports and documentation.
- [ ] Run all evaluation engines on macOS.
- [ ] Review failures and discrepancies.

### Raspberry Pi validation

- [ ] Run the expanded evaluation on Raspberry Pi 5.
- [ ] Record OS, Python version, architecture, and library versions.
- [ ] Record timing and memory measurements.
- [ ] Verify offline operation.
- [ ] Compare relative engine behavior on the Pi.

### Architecture and production decisions

- [ ] Review astronomy-library maintenance and compatibility.
- [ ] Review library licenses.
- [ ] Review ephemeris and catalog data licensing.
- [ ] Decide production astronomy engine.
- [ ] Document the decision as an ADR.
- [ ] Add production dependencies only after approval.
- [ ] Integrate the selected engine behind provider-independent interfaces.

### Subsequent application work

- [ ] Catalog implementation and licensing review.
- [ ] Coordinate-frame and transformation design.
- [ ] Calibration workflow.
- [ ] Plate-solving evaluation and integration.
- [ ] Camera-to-sky projection.
- [ ] Object tracking and target acquisition.
- [ ] AstroLab integration.
- [ ] Live Raspberry Pi performance and usability testing.

## 7. Important constraints

- Python minimum version: 3.11.
- NumPy requirement: `>=1.26,<3.0`.
- Keep astronomy evaluation dependencies out of production dependencies.
- Preserve camera-provider independence.
- Keep the application local-first and offline-capable.
- Do not require an internet connection for normal observing.
- Do not commit large ephemeris or catalog datasets.
- Do not hard-code private infrastructure or personal details.
- Do not claim camera alignment before calibration is validated.
- Keep the original camera frame unmodified.
- Preserve modular, responsibility-based architecture.

## 8. Repository and workflow rules

The GitHub repository is the durable project source of truth.

Before changing code:

1. Inspect the current branch and working tree.
2. Inspect recent commits.
3. Read this status document.
4. Read the continuation guide.
5. Read relevant architecture and decision documents.
6. Review `ShockingMilk/project-foundation`.
7. Inspect the actual implementation and tests.
8. Confirm the proposed work against the current code.

Do not assume that a previous conversation's proposed code was added.

Do not overwrite uncommitted work.

Do not commit or push without explicit user approval.

The user prefers complete file contents in chat for local implementation
and testing.

## 9. Latest known project position

The fixed-star evaluation harness has been pushed to GitHub.

The user has completed connected and offline fixed-star evaluation on
macOS. All three engines passed the tested cases.

The next task is the expanded solar-system and observer-relative
evaluation. No production engine decision has been made.

**This document must be updated at the end of each meaningful milestone.**
