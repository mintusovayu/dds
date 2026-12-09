# ADR-040: Runtime paths and trusted read-only junctions

## Context

The target library contains PlotFiles directories that are junctions
or symlinks outside the nominal `rd_directory`.  Strict realpath
containment correctly blocks arbitrary symlink escape, but also blocks
legitimate read-only corpus paths such as
`3D Модели\...\PlotFiles\...`.

## Decision

- Absolute document paths are accepted only when their real path is
  inside `rd_directory`.
- Relative paths continue to reject `..` and realpath escape.
- A narrow, explicit exception is available through
  `DDS_RD_TRUSTED_PREFIXES` (semicolon-separated logical prefixes).
  A path is accepted only when:
  - its logical path is under `rd_directory`;
  - its prefix is explicitly listed;
  - the lexical target exists.
- Rejected paths are logged as `path_outside_rd`; accepted exceptions
  are logged as `path_trusted_junction`.
- The target deploy sets `DDS_RD_TRUSTED_PREFIXES=3D Модели`.

## Consequences

- The target can render PlotFiles PDFs without weakening general
  path traversal protection.
- Any new junction requires an explicit deploy configuration change.
- Tests cover absolute-inside, outside, and trusted-prefix cases.

## Verification

- `tests/test_documents_helpers.py` path tests;
- full `pytest tests`.
