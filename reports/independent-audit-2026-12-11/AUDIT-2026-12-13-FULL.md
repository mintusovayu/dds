# Independent audit — all 32 aspects (2026-12-13)

## Verdict

**AMBER.** Runtime core is green, but governance contracts still
overclaim in several places. No new critical data-loss bug was found in
the executed suites; several P1/P2 contract/traceability defects remain.

## Health evidence

```text
aspects: 32/32
behavior: 32/32
full pytest: 1875 passed, 4 skipped, 8 warnings
coverage: 80.36% line / 68.72% branch
ruff: PASS
mypy: 396 files PASS
lint-imports: 5/5
docs consistency: PASS
markdown: 436 files PASS
```

## P1 findings

| ID | Finding | Aspect |
|---|---|---|
| HBT-01 | heartbeat loop had no try/except; transient DB error killed scan | scan_indexing |
| REL-01 | relation rebuild buffers whole corpus; bounded invariant was false (**fixed: disk spool**) | database_storage |
| SHT-01 | shutdown early-return skipped DB/event/lease cleanup on registry timeout | async_runtime |
| SEC-01 | Secure cookie not set behind TLS proxy when trusted_proxies empty | security_surface |
| UI-01 | tabs are mouse-only divs; no role/aria/keyboard | ui_experience |
| ASP-01 | duplicate ownership rules; target_platform owned 0 files | platform_tooling |
| TST-01 | test traceability invariant false; 98 test modules unconsumed by aspects | test_quality |
| CTX-01 | no token budget/handoff; 3/32 packs only verified | context_strategy |
| RUST-01 | `cargo fmt --check` fails | rust_code_quality |
| REL-02 | release not reproducible from git; governance uncommitted | release_deploy |

## P2 findings

- observability telemetry SSE ignored shutdown event;
- `telemetry-stops`, `heartbeat-resilient`, `bounded-relation-batch`,
  `contract-symmetry`, `event-immutable` were overclaimed;
- broken behavior command entrypoints (`DatabaseManager.initialize`,
  `IIndexWriter` path, `app_factory.create_app`);
- auth change-password session revoke now present; docs overclaim;
- UI theme CSS not cache-busted on first load;
- Zig wrapper hardcodes `/home/amin/workspace/dds`; version not checked;
- target bundle test added; target smoke open;
- event immutability test added; `contract-symmetry` overclaim removed.
- context budget test 4.5 s after cache; no `--budget`/`--max-files`;
- 256/504 non-test files multi-owned; 100 overlap pairs;
- RUST-02 false traceability (clippy not in CI; 31 Rust tests exist).

## Aspect verdicts

| Verdict | Aspects |
|---|---|
| PASS | dwg_viewer, dwg_quality, documents_preview, database_queries, backup_restore, supervisor_control, network_transport, usage_scenarios |
| WARN | architecture_unification, domain_contracts, platform_shared, search_retrieval, startup_lifecycle, concurrency_locks, auth_access, security_surface, async_runtime, feedback_observability, web_ui_shell, ui_experience, ui_optimization, release_deploy, target_platform, platform_tooling, rust_code_quality, zig_code_quality, test_quality, aspect_interaction, context_strategy |
| FAIL | database_storage (bounded regression), scan_indexing (heartbeat), observability (telemetry shutdown) |

## Fixes applied during remediation

- HBT-01 heartbeat resilience.
- SHT-01 shutdown cleanup.
- OBS-01 telemetry shutdown check.
- ASP-01 ownership shadow; target script in scope.
- REL-01 fixed: disk spool + one atomic transaction; bounded invariant restored.
- UI-01 tabs now role/tabindex/aria + keyboard activation.
- RUST-01 `cargo fmt` applied; sidecar rebuilt.
- CTX-01 `--budget`, handoff section.
- TST-01 all test files owned by an aspect.
- SEC-01 config example trusts loopback proxy for Secure cookie.
- release 1.4.37 + target bundle rebuilt.

## Fixes applied during audit

- ASP-01 ownership shadow removed; target script now in scope.
- REL-01 stale `bounded-relation-batch` invariant removed (memory risk
  remains open, tracked).
- HBT-01 heartbeat `_heartbeat_touch` swallows transient errors; test.
- SHT-01 shutdown no longer returns early.
- OBS-01 telemetry SSE checks shutdown event.
- async contract wording corrected.

## Remaining

REL-01 closed, UI keyboard, SEC-01 (template), RUST-01, REL-02,
TST-01, CTX-01, target smoke.

Evidence: `pytest-audit3.log`, `coverage-audit3.json`,
subagent reports in this directory.
