# AstroOverlay — Architecture Decision Records

This directory contains significant, approved architecture decisions
for AstroOverlay.

An Architecture Decision Record (ADR) captures the context, alternatives,
decision, and consequences of an important technical choice.

## Decision status

- **Proposed:** Under consideration; not approved.
- **Accepted:** Approved and intended to guide implementation.
- **Superseded:** Replaced by a later decision.
- **Deprecated:** No longer recommended.

A discussion or recommendation in a ChatGPT conversation is not an
accepted architecture decision until the user approves it.

## Decision index

No formal ADRs have been recorded in this directory yet.

The following decisions and design constraints are already established
in project documentation and conversation history. They should be
converted into individual ADRs when appropriate, without changing
their approved meaning.

| Topic | Current decision or constraint | Status |
| --- | --- | --- |
| Project responsibility | AstroOverlay owns astronomy processing and overlay generation; AstroLab owns camera lifecycle and display | Established |
| Camera integration | Use provider-independent frame interfaces and an AstroLab adapter | Established |
| Frame handling | Never modify the original camera frame; return a composited frame | Established |
| Calibration | Do not claim accurate camera-to-sky alignment without validated calibration or plate solving | Established |
| Offline operation | Local-first and offline observing are core requirements | Established |
| Astronomy engine | Compare Skyfield, Astropy, and PyEphem before selecting a production engine | Evaluation in progress |
| Ephemeris data | Prepare required data explicitly and keep large datasets outside Git | Established constraint |
| Catalog licensing | Review catalog and data licensing separately from software licensing | Pending review |
| Camera orientation | AstroLab's validated orientation is 180 degrees; verify whether incoming frames are already rotated before applying transformations | Integration verification required |

## ADR naming

Use sequential numbering:

```text
0001-decision-title.md
0002-decision-title.md
0003-decision-title.md
```

Use lowercase kebab-case titles.

Do not reuse an ADR number.

## ADR template

```markdown
# ADR-NNNN: Decision title

- Status: Proposed | Accepted | Superseded | Deprecated
- Date: YYYY-MM-DD
- Decision owners: Project owner

## Context

What problem or architectural question requires a decision?

## Decision

What was decided?

## Alternatives considered

What reasonable alternatives were evaluated?

## Consequences

What are the benefits, costs, tradeoffs, and constraints?

## Verification

How will the decision be validated?

## References

Relevant project documentation, research, and implementation.
```

## Decision rules

1. Record only meaningful architectural decisions.
2. Keep implementation details in normal technical documentation.
3. Preserve the reasoning behind decisions.
4. Record unresolved questions rather than guessing.
5. Update this index whenever an ADR is added or its status changes.
6. When a decision changes, supersede the old ADR rather than silently
   rewriting project history.
