# Project Roadmap

## Phase 0 — Foundation

- [x] Establish Python package structure.
- [x] Define camera frame contract.
- [x] Define overlay provider interface.
- [x] Implement RGBA compositing.
- [x] Add initial coordinate model.
- [x] Add astronomical object model.
- [x] Establish configuration schema.
- [x] Add configuration loading and validation.
- [x] Add observer and observation-time models.
- [x] Add camera optics calculations.
- [x] Add calibration state and persistence foundation.
- [x] Add tests and CI.
- [x] Validate the initial foundation locally.
- [x] Review initial architecture.

## Phase 1 — Astronomy foundation

- [x] Evaluate astronomy calculation libraries.
- [x] Select and record the initial production astronomy engine (ADR-0001).
- [ ] Implement and verify the production celestial-position provider.
- [ ] Verify DE440s preparation and offline startup on supported desktop systems.
- [ ] Validate the DE440s-only production configuration on Raspberry Pi 5.
- [ ] Select initial star catalog.
- [ ] Define catalog provenance and licensing.
- [ ] Add catalog lookup and filtering.
- [ ] Establish stable object identifiers.
- [ ] Calculate object visibility for an observer and time.

## Phase 2 — Camera calibration

- [ ] Evaluate plate-solving options.
- [ ] Detect stars in camera frames.
- [ ] Solve camera orientation.
- [ ] Determine image scale and field of view.
- [ ] Account for rotation, crop, and optical configuration.
- [ ] Validate alignment against known observations.
- [ ] Measure solving reliability and performance.
- [ ] Establish calibration invalidation rules.

## Phase 3 — First live sky overlay

- [ ] Render calibrated star positions.
- [ ] Integrate with AstroLab.
- [ ] Add constellation lines.
- [ ] Add constellation names.
- [ ] Add independent overlay-layer controls.
- [ ] Test under actual observing conditions.

## Phase 4 — Solar system objects

- [ ] Integrate production planet positions into overlay layers.
- [ ] Add Moon phase and illumination information.
- [ ] Add object labels.
- [ ] Validate marker alignment.

## Phase 5 — Target acquisition

- [ ] Search catalog by object name or identifier.
- [ ] Select target.
- [ ] Calculate target direction relative to current field.
- [ ] Guide observer toward target.
- [ ] Detect target entering the field of view.
- [ ] Display target information.

## Phase 6 — Deep-sky observing

- [ ] Add deep-sky catalogs.
- [ ] Display target fields and object extents.
- [ ] Add observing notes.
- [ ] Add observation records.

## Phase 7 — Extended integrations

- [ ] Evaluate Universe Explorer integration.
- [ ] Add educational object profiles.
- [ ] Add guided observing sessions.
- [ ] Evaluate additional camera providers.
- [ ] Evaluate optional planetarium and simulation modes.

Phases may overlap when dependencies permit, but calibration and alignment
must be validated before claiming accurate live-sky placement.
