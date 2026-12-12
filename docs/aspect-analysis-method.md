# Aspect analysis method

## Why aspects

Modules are organised by layer; incidents cross layers.  A **DDS aspect** is
a vertical, closed-world slice with one primary owner, entrypoints,
invariants, state machines, tests and a declared influence boundary.

The method answers four questions for any subsystem:

1. What can start it?
2. What files and data does it touch?
3. What states/events/locks can it create?
4. What else can it influence, and what evidence proves the slice is complete?

## Catalog

Source of truth: `architecture/aspects.yaml`.

Each aspect declares:

```yaml
- id: backup_restore
  title: Database backup and restore
  summary: ...
  entrypoints: [file.py::symbol, http route]
  files: [glob...]                 # review slice, may overlap
  tests: [glob...]
  invariants:
    - id: maintenance-exclusive
      statement: ...
      checks: [tests/...]
  states:
    - id: maintenance
      states: [idle, backup, restore]
      transitions: [...]
      checks: [tests/...]
  depends_on: [...]                # semantic dependency
  influences: [...]                # exact imported/owned aspects not in depends_on
```

`ownership` is separate from `files`:

- every scoped runtime file has **exactly one primary owner**;
- the first matching ownership rule wins;
- `default` is `platform_shared`;
- `files` is the review slice and may intentionally overlap.

Thus overlap cannot hide ownership, while import influence is still explicit.

## Commands

```bash
# completeness gate: ownership, entrypoints, invariants, tests, states,
# dependencies and influence declarations
python tools/check_aspects.py --check

# list aspects
python tools/check_aspects.py --list

# complete slice with files, tests, invariants, states, boundary imports
python tools/check_aspects.py --aspect backup_restore

# machine-readable for a report/diff
python tools/check_aspects.py --aspect backup_restore --json
```

Quality runner includes the `aspects` gate.

## Review protocol

For one aspect, in this order:

1. **Catalog check** — `--check` must pass.
2. **Entrypoint sweep** — inspect every declared entrypoint and follow
   the call graph inward until every external import hits a declared
   influence/dependency.
3. **File closure** — review every file in `files`; do not review
   unrelated files “by memory”.
4. **State sweep** — for every state machine: initial state, all
   transitions, terminal states, concurrent commands, stale/recovery
   paths, and the test that proves each transition.
5. **Data/write sweep** — DB reads/writes, transactions/locks, atomic
   replace, fsync, retry, rollback and sidecar files.
6. **Event/telemetry sweep** — emitted/consumed events, SSE, progress,
   logs and what the operator can see.
7. **Failure sweep** — errors, timeouts, cancellation, partial failure
   and fail-closed authorization.
8. **Boundary sweep** — compare `external_aspects` from the report with
   `depends_on`/`influences`; add missing influence declarations before
   merging.
9. **Evidence** — record tests/commands in the change report.

An aspect review is not complete while the report has
`Undeclared external aspects`.

## Change rule

Every change that touches runtime code must:

1. update the owner/aspect catalog if a new file or boundary appears;
2. add or update at least one invariant and its check;
3. run `python tools/check_aspects.py --aspect <id> --json`;
4. run the aspect tests plus the full suite;
5. mention the aspect id in the commit/report.

If a file genuinely belongs to two aspects, keep it in both `files`
slices but assign one primary owner.  Cross-aspect behaviour is captured
in `depends_on`/`influences`, never hidden by a broad glob.

## State-machine inventory

State machines are declared per aspect, not inferred:

- startup lifecycle;
- supervisor lifecycle;
- maintenance commands (`idle/backup/restore`, mutually exclusive);
- scan (`idle/running/stopping/completed/cancelled/failed/interrupted`).

A state transition without a declared check is a catalog error.  Dynamic
state machines added in code must be added to the catalog in the same
change.

## Limits and guards

- The tool analyses static Python imports; dynamic imports, subprocess
  protocols and UI event flows are reviewed manually through entrypoints.
- `files` globs are a review index, not proof of runtime reachability.
- The ownership map prevents unowned files; it does not replace the
  architecture import-linter.
- `--check` fails on unowned files, missing entrypoints/tests/invariants,
  invalid transitions, unknown dependencies and undeclared influences.

## Adding an aspect

1. Create the vertical slice (entrypoints + files + tests).
2. Add the primary ownership rule(s) before broad fallback rules.
3. Add invariants and state checks.
4. Add `depends_on` for semantic dependencies and `influences` for other
   imported owners.
5. Run `--check` until it is green.
6. Add the aspect id to the PR/report.
