# DDS-REM-003 — plan

Task: [TASK-AUDIT-REMEDIATION-003.md](<TASK-AUDIT-REMEDIATION-003.md>)
Audit: [AUDIT-2026-12-13-FULL.md](<AUDIT-2026-12-13-FULL.md>)

## Status

| ID | Status | Evidence |
|---|---|---|
| ASP-01 ownership shadow | **closed** | unique owner target_platform |
| REL-01 bounded invariant | **closed** | disk spool + one atomic transaction |
| HBT-01 heartbeat | **closed** | `_heartbeat_touch` + test |
| SHT-01 shutdown | **closed** | no early return |
| OBS-01 telemetry shutdown | **closed** | shutdown_event check |
| SEC-01 secure cookie | **closed/template** | loopback proxy in example |
| UI-01 keyboard tabs | **closed** | role/aria/keyboard |
| TST-01 traceability | **closed/ownership** | all tests owned |
| CTX-01 budget/handoff | **closed** | --budget + handoff docs; cached build |
| RUST-01 fmt | **closed** | cargo fmt; sidecar rebuilt |
| REL-02 reproducibility | **open** | still dirty/uncommitted |
| TGT-01 target smoke | **open** | target unreachable; local bundle test added |

## Waves

| Wave | Theme | Aspects |
|---|---|---|
| 0 | invariant/ownership | platform_tooling/database_storage — done |
| 1 | scan/shutdown truth | scan_indexing/async_runtime/observability — done |
| 2 | UI access | ui_experience/web_ui_shell |
| 3 | test/context governance | test_quality/context_strategy |
| 4 | Rust/Zig gates | rust_code_quality/zig_code_quality |
| 5 | release/target | release_deploy/target_platform |

## Acceptance

- [x] heartbeat resilience test;
- [x] shutdown cleanup continues;
- [x] telemetry shutdown;
- [x] unique ownership;
- [ ] relation bounded memory;
- [ ] UI tabs keyboard;
- [ ] test traceability;
- [ ] context budget/handoff;
- [ ] rustfmt/clippy gate;
- [ ] release reproducible;
- [x] target bundle test; [ ] target host smoke.
- [x] event immutability; [x] contract overclaim removed.


## Release 1.4.37

```text
release: f7c4f0c2c4b7e8a1bebb4cea8550f11a1cfb024c3184c6a4fe5790e55ca317a0
sidecar: 58beaf976d88a0152fa5aa4034bbd66ed03db36d35dfad37337ba713de874acb
target bundle: dist/dds-1.4.37-target-deploy.zip (unzip -t OK)
```
