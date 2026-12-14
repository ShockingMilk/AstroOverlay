# AstroOverlay — Continuation Guide

This document explains how to continue AstroOverlay work safely across
ChatGPT conversations and context-window changes.

## 1. Source of truth

The GitHub repository is the durable source of truth.

Conversation summaries and remembered context are supplementary. They
must never override the actual repository, tests, or user-approved
architecture decisions.

Repository:

`https://github.com/ShockingMilk/AstroOverlay`

Shared engineering standards:

`https://github.com/ShockingMilk/project-foundation`

## 2. Required reading when starting a new conversation

Before proposing implementation changes, read:

1. `README.md`
2. `docs/development/project-status.md`
3. `docs/development/continuation-guide.md`
4. `docs/architecture/decisions/README.md`
5. `docs/vision-and-scope.md`
6. `docs/architecture.md`
7. `docs/development.md`
8. `docs/project-roadmap.md`
9. `tools/astronomy-evaluation/README.md`

Read the relevant source files, tests, configuration, and documentation
for the milestone being continued.

Review the shared `project-foundation` standards repository.

If a referenced file does not exist, do not assume its contents.
Report that it is missing and continue with the available evidence.

## 3. Verify repository state

If the user is working locally, request or inspect the following output
before making changes:

```bash
git status --short
git branch --show-current
git log -5 --oneline
```

Inspect the repository structure:

```bash
find src tests tools docs -maxdepth 4 -type f | sort
```

Inspect project configuration:

```bash
cat pyproject.toml
```

Check the current test suite:

```bash
python -m pytest
```

Run quality checks when appropriate:

```bash
ruff check .
ruff format --check .
```

Do not assume the working tree is clean.

Do not assume the local checkout is identical to GitHub.

Do not overwrite, discard, or reset user changes.

If local state and GitHub state differ, identify the difference before
continuing.

## 4. Working style

The user prefers:

- Complete file contents in chat for local implementation.
- Coherent batches of related files.
- Clear explanations of what each batch changes.
- Exact commands for installing, testing, and verifying changes.
- Explicit status updates describing completed work and remaining work.
- Local-first, offline-capable solutions.
- Minimal recurring costs and user-controlled storage.
- Modular, maintainable, provider-independent architecture.

Do not make repository edits, commits, or pushes without explicit approval.

Do not switch to an automated repository-editing workflow unless the
user requests it.

When providing replacement files, provide complete contents rather than
ambiguous fragments unless the user specifically requests a patch.

## 5. Milestone workflow

For each milestone:

1. Identify the exact goal.
2. Inspect the existing implementation.
3. Identify constraints and dependencies.
4. Explain the proposed approach.
5. Deliver a coherent implementation batch.
6. Provide complete file contents.
7. Provide exact test and verification commands.
8. Review the user's test results.
9. Fix failures before declaring the milestone complete.
10. Update `project-status.md`.
11. Update architecture decision records when decisions are made.
12. Provide a handoff summary if the conversation is ending.

Do not mark work complete because code was proposed or generated.
Completion requires the user's implementation and appropriate verification.

## 6. Test and verification reporting

Record:

- Exact command executed.
- Test count and result.
- Warnings.
- Platform and Python version when relevant.
- Any tests not run.
- Any known limitations.
- Whether the result was tested locally or only reviewed.

Distinguish clearly between:

- Implemented.
- Locally tested.
- CI tested.
- Reviewed but not tested.
- Planned.
- Blocked.
- Deferred.

Never describe unverified platform support as tested.

## 7. Astronomy evaluation safeguards

The current evaluation compares Skyfield, Astropy, and PyEphem.

Do not add one of these libraries to production dependencies until
the expanded evaluation and architecture review are complete.

The existing fixed-star tests are a baseline, not proof of complete
astronomical accuracy.

The next evaluation must include solar-system objects and independent
reference values.

Use JPL Horizons as the planned independent reference source for the
expanded solar-system cases.

Reference data must be frozen locally with complete provenance.
Evaluation must not silently access the network.

Keep these concepts distinct:

- Geometric position.
- Apparent position.
- Atmospheric refraction.
- Geometric horizon visibility.
- Practical observability.
- Camera-to-sky alignment.

A calculated celestial position is not automatically a valid camera
overlay. Accurate camera projection requires validated calibration
or plate solving.

## 8. Data and storage safeguards

- Keep large ephemeris and catalog data outside Git.
- Make downloads explicit.
- Document dataset size and storage location.
- Support offline operation after data preparation.
- Avoid silently retaining unnecessary datasets.
- Document data licensing independently from software licensing.

## 9. Architecture decision records

When a significant architecture decision is approved:

1. Create an ADR in `docs/architecture/decisions/`.
2. Assign the next available sequential number.
3. Record the context and problem.
4. Record the decision and alternatives.
5. Explain consequences and tradeoffs.
6. Record the approval status.
7. Update the ADR index.

Do not turn an unapproved suggestion into an accepted decision.

## 10. End-of-conversation handoff

Before ending a substantial work session, update the project documents.

The handoff must include:

- Milestone worked on.
- Completed implementation.
- Files added, changed, or removed.
- Exact test commands and results.
- Warnings and known failures.
- Decisions approved.
- Decisions still pending.
- Commit and push status.
- Remaining work.
- Exact next task.
- Files expected to be involved in the next task.

Provide a ready-to-copy introduction for the next conversation.

Do not mark incomplete work as complete merely to make the handoff
look cleaner.

## 11. New conversation behavior

The next conversation should:

1. Read the project documents.
2. Inspect the repository and working tree.
3. Reconcile the repository with the status document.
4. Identify the current milestone.
5. Confirm the next task.
6. Continue without unnecessarily repeating completed work.

If the status document conflicts with the actual repository, the
repository and verified test results take precedence. Update the
documentation to reconcile the discrepancy.
