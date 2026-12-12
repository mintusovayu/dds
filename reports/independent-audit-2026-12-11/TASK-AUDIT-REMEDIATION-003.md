# DDS-REM-003 — remediation of independent audit 2026-12-13

```yaml
id: DDS-REM-003
type: epic
status: ready
priority: P0
source: reports/independent-audit-2026-12-11/AUDIT-2026-12-13-FULL.md
aspects: 32
```

## 1. Scope

Fix defects found by independent audit of all 32 aspects:

- runtime: heartbeat, relation memory, shutdown, telemetry, auth/security;
- governance: aspect ownership, behavior invariants, test traceability;
- UI: keyboard tabs/cache-busting;
- toolchain: rustfmt, Rust/Zig traceability;
- release/target: reproducible archive, target bundle test;
- context: budget/handoff.

Target deploy/smoke is external; local target bundle only.

## 2. Defect register

| ID | Defect | Aspect | P |
|---|---|---|---|
| HBT-01 | heartbeat loop has no try/except; transient DB error kills scan | scan_indexing | P1 |
| REL-01 | relation rebuild buffers whole corpus; bounded invariant false | database_storage | P1 |
| SHT-01 | shutdown early-return skips DB/event/lease cleanup | async_runtime | P1 |
| OBS-01 | telemetry SSE ignores shutdown event | observability | P2 |
| SEC-01 | Secure cookie not set behind TLS proxy with empty trusted_proxies | security_surface | P2 |
| UI-01 | tabs are mouse-only divs; no role/aria/keyboard | ui_experience | P1 |
| UI-02 | theme CSS not cache-busted first load | web_ui_shell | P2 |
| ASP-01 | duplicate ownership rules; target_platform owns 0 files | platform_tooling | P1 |
| INV-01 | stale/duplicate invariants (bounded relation, telemetry, heartbeat) | database_storage/observability | P1 |
| TST-01 | test traceability invariant not implemented; 98 tests unclaimed | test_quality | P1 |
| CTX-01 | no budget/handoff; context pack unverified | context_strategy | P1 |
| RUST-01 | cargo fmt --check fails | rust_code_quality | P1 |
| RUST-02 | clippy/tests not in CI; false traceability | rust_code_quality | P2 |
| ZIG-01 | zig wrapper hardcoded path; version not checked | zig_code_quality | P2 |
| REL-02 | release not reproducible from git; uncommitted governance | release_deploy | P1 |
| TGT-01 | target bundle not tested; version examples stale | target_platform | P2 |

## 3. Waves

| Wave | Theme | Aspects |
|---|---|---|
| 0 | invariants/ownership | platform_tooling, database_storage |
| 1 | scan/shutdown truth | scan_indexing, async_runtime, observability |
| 2 | UI access | ui_experience, web_ui_shell |
| 3 | test/context governance | test_quality, context_strategy |
| 4 | Rust/Zig gates | rust_code_quality, zig_code_quality |
| 5 | release/target | release_deploy, target_platform |

## 4. P0/P1 acceptance

- [ ] heartbeat survives transient errors; test fails before fix;
- [ ] relation invariant matches implementation; memory bounded or documented;
- [ ] shutdown closes resources or explicitly aborts with reason;
- [ ] aspect ownership has unique primary owner;
- [ ] behavior entrypoints validated;
- [ ] test traceability scanner/test;
- [ ] context budget/handoff;
- [ ] rustfmt clean;
- [ ] release from committed HEAD; target bundle test;
- [ ] full pytest/static/doc gates.

## 5. Evidence

`reports/independent-audit-2026-12-11/AUDIT-2026-12-13-FULL.md`
and per-wave logs.


## Execution status 2026-12-13

Closed:

- ownership shadow / target scope;
- heartbeat resilience;
- shutdown cleanup continuation;
- telemetry shutdown check;
- UI tab keyboard/aria;
- rustfmt + sidecar rebuild;
- context budget/handoff;
- test-file ownership traceability;
- release 1.4.37 + target bundle.

Open:

- relation rebuild: **closed** (disk spool).
- release reproducibility (changes uncommitted);
- target host deploy/smoke;
- target bundle automated test;
- residual behavior overclaims (`contract-symmetry`, `event-immutable`).

Evidence: `AUDIT-2026-12-13-FULL.md`, `PLAN-REM-003.md`.
