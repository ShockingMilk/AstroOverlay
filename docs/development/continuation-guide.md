# AstroOverlay — Continuation Guide

This document explains how to continue AstroOverlay work safely across
conversations and context-window changes.

## 1. Source of truth

The GitHub repository is the durable project source of truth:

`https://github.com/ShockingMilk/AstroOverlay`

Shared engineering standards:

`https://github.com/ShockingMilk/project-foundation`

Conversation summaries and remembered context are supplementary. They must
never override the actual repository, tests, or user-approved decisions.

## 2. Required reading

At the start of a new work session, read:

1. `README.md`
2. `docs/development/project-status.md`
3. `docs/development/continuation-guide.md`
4. `docs/architecture/decisions/README.md`
5. `docs/vision-and-scope.md`
6. `docs/architecture.md`
7. `docs/development.md`
8. `docs/project-roadmap.md`
9. `tools/astronomy-evaluation/README.md`
10. Relevant implementation, tests, and the applicable ADR.

Review the shared `project-foundation` standards, especially repository
organization, documentation, testing, and security guidance. If a referenced
file does not exist, report that fact rather than assuming its contents.

## 3. Verify repository state

Before implementation, inspect the local checkout:

```bash
git status --short
git branch --show-current
git log -5 --oneline
find src tests tools docs -maxdepth 4 -type f | sort
python -m pytest
```

Run quality checks when appropriate:

```bash
ruff check .
ruff format --check .
```

Do not assume the working tree is clean or that the local checkout is
identical to GitHub. Do not overwrite, discard, or reset user changes.

## 4. Working style

The user prefers:

- Complete file contents for local implementation and testing.
- Coherent batches of related files.
- Clear explanations of changes and exact verification commands.
- Local-first, offline-capable solutions and no unnecessary recurring costs.
- Modular, maintainable, provider-independent architecture.
- Review gates for consequential operations.

Do not make repository edits, commits, or pushes without explicit approval.
Do not switch to an automated repository-editing workflow unless requested.
Do not declare a milestone complete merely because code was proposed.

## 5. Current astronomy decision

ADR-0001 selects Skyfield 1.55 with JPL DE440s as the initial production
configuration. The production kernel uses target IDs 4, 5, and 6 for the
Mars-, Jupiter-, and Saturn-system barycenters. These are not planetary
centers. Production uses only `de440s.bsp`; supplementary planetary-center
kernels remain part of the evaluation harness.

Ephemeris preparation is explicit. Normal application startup and astronomy
calculation must be offline-only and must never download missing data. The
kernel and manifest belong in a per-user cache, not in Git. See
`docs/astronomy/skyfield-provider.md` and ADR-0001.

Pi validation of the DE440s-only production configuration remains deferred.
The earlier Pi benchmark used the full supplementary-kernel configuration;
do not report it as a completed lean-kernel Pi test.

## 6. Astronomy evaluation safeguards

The evaluation harness compares Skyfield, Astropy, and PyEphem against frozen
JPL Horizons references. Keep the harness and its reference provenance
intact. Evaluation commands must not silently access the network; reference
and kernel preparation are explicit operations.

Keep these concepts distinct:

- Geometric and apparent position.
- Topocentric and geocentric coordinates.
- Atmospheric refraction and airless altitude.
- Geometric horizon visibility and practical observability.
- Planetary center and planetary-system barycenter.
- Calculated celestial position and camera-to-sky alignment.

A calculated position does not establish where the telescope camera is
pointing. Calibration or plate solving must be validated before accurate
camera overlays are claimed.

## 7. Milestone workflow

For each milestone:

1. Identify the exact goal.
2. Inspect current implementation and tests.
3. Confirm architecture and dependency constraints.
4. Explain the approach.
5. Deliver a coherent implementation batch with complete files.
6. Provide exact installation, test, and verification commands.
7. Review user test results and fix failures.
8. Update project status, roadmap, and ADRs as appropriate.
9. Record platform, Python version, test count, warnings, and untested areas.

Distinguish implemented, locally tested, CI tested, reviewed but not tested,
planned, blocked, and deferred work. Never describe unverified platform
support as tested.

## 8. Handoff checklist

At the end of a meaningful session, record:

- Current branch and commit, if known.
- Working-tree state, if known.
- Files changed and their purpose.
- Exact tests and quality checks executed.
- Test count and result.
- Platform and Python version.
- Remaining failures, risks, and deferred validation.
- The next concrete milestone.
