# DDS-REM-001 — устранение дефектов аудита по аспектам

```yaml
id: DDS-REM-001
type: epic
status: in_progress
priority: P0-first
owner: unassigned
lead_aspect: security_surface + backup_restore
release_start: 1.4.19
source_audit: reports/independent-audit-2026-12-11/FULL-AUDIT-ASPECTS.md
plan: reports/independent-audit-2026-12-11/REMEDIATION-PLAN-ASPECTS.md
```

## 1. Цель задачи

Устранить дефекты, выявленные полным аудитом, **по аспектам**, с
сохранением traceability:

```text
дефект → lead aspect → invariant/transition/lock/event
→ reproduction test → fix → aspect/behavior gates
→ full pytest → review → release → target verify
```

Результат:

- P0 закрыты и выпущены;
- P1 закрыты по волнам;
- P2 либо закрыты, либо переведены в отдельный backlog с решением;
- 25/25 behavior contracts синхронизированы с кодом;
- полный прогон и target deploy подтверждены.

## 2. Scope

Входит:

- P0: `SEC-01`, `BKP-01`;
- P1: scan/indexing, SSE, FTS/DB, security/UX, transport/async, DWG;
- P2: индексы, пулы, N+1, a11y, CSRF/PBKDF2 — отдельной волной;
- обновление behavior contracts и regression tests;
- release/target artifacts по каждой волне.

Не входит:

- новые пользовательские функции;
- переписывание DWG 3D backend;
- удаление toolchains/testdata;
- косметический редизайн UI;
- cleanup рабочего каталога;
- несвязанный рефакторинг.

## 3. Аспекты и ответственность

| Аспект | Роль в задаче | Волны |
|---|---|---|
| `security_surface` | lead P0/P1 security, XSS, headers, no-store | 1, 2, 4, 5 |
| `backup_restore` | lead P0 WAL/SHM, backup atomic, lock identity | 0, 1, 3 |
| `concurrency_locks` | supporting/lead lock identity, lease | 1, 2, 3 |
| `scan_indexing` | lead scan heartbeat/terminal/CAS/cancel | 2 |
| `network_transport` | lead SSE truth, timeouts, DdsApi | 2, 5 |
| `feedback_observability` | supporting operation feedback/terminal UI | 2, 5 |
| `search_retrieval` | lead FTS title/parity/filter dedup | 3 |
| `database_queries` | lead migration/query parity/indexes | 3, 7 |
| `database_storage` | supporting relation batch/schema | 3, 7 |
| `auth_access` | supporting/lead brute-force/session | 4 |
| `ui_experience` | supporting/lead XSS surface, a11y, admin UI | 4, 7 |
| `usage_scenarios` | supporting admin/user journeys | 1, 4 |
| `supervisor_control` | lead retry/proxy/headers | 4, 5 |
| `async_runtime` | lead blocking/timeouts/cancel | 5 |
| `dwg_viewer` | lead color_gray/cache/truncation | 6 |
| `dwg_quality` | lead limits/SHX/sidecar completeness | 6 |
| `release_deploy` | lead release/target/secret scripts | all |
| `platform_tooling` | gates/evidence | all |
| `architecture_unification` | boundary review | all |

Правило: **один lead aspect = один writer**. Supporting-аспекты
ревьюят и добавляют проверки, но не пишут параллельно в те же файлы.

## 4. Входные артефакты

- [FULL-AUDIT-ASPECTS.md](<FULL-AUDIT-ASPECTS.md>)
- [REMEDIATION-PLAN-ASPECTS.md](<REMEDIATION-PLAN-ASPECTS.md>)
- [aspects.yaml](<../../architecture/aspects.yaml>)
- [behavior contracts](<../../architecture/behavior>)
- `config.json`, `config.json.example` — без вывода секретов;
- `tools/agent_context.py`, `tools/check_aspects.py`,
  `tools/check_behavior.py`;
- `AGENTS.md`, `docs/aspect-agent-protocol.md`.

## 5. Разбиение на подзадачи

| ID | Подзадача | Lead aspects | Выход |
|---|---|---|---|
| DDS-REM-001.0 | Containment + baseline | security_surface, backup_restore | риск остановлен |
| DDS-REM-001.1 | P0 hotfix | backup_restore, security_surface | release 1.4.19 |
| DDS-REM-001.2 | Scan truth | scan_indexing, concurrency_locks, network_transport | release 1.4.20 |
| DDS-REM-001.3 | Data truth | search_retrieval, database_queries, database_storage | release 1.4.21 |
| DDS-REM-001.4 | Security/UX | security_surface, auth_access, ui_experience, usage_scenarios | release 1.4.22 |
| DDS-REM-001.5 | Transport/async | network_transport, async_runtime, supervisor_control | release 1.4.23 |
| DDS-REM-001.6 | DWG quality | dwg_viewer, dwg_quality, documents_preview | release 1.4.24 |
| DDS-REM-001.7 | P2 debt | database_queries, platform_shared, ui_experience | release 1.4.25 или отдельный backlog |

Релизы — плановые; версия фиксируется при старте волны.

## 6. DDS-REM-001.1 — первый исполняемый инкремент

### 6.1 BKP-01: restore сохраняет WAL/SHM

**Lead:** `backup_restore`  
**Support:** `concurrency_locks`, `startup_lifecycle`

Файлы:

```text
dds_core/infrastructure/database_recovery.py
dds_core/infrastructure/maintenance_lock.py
dds_web/routers/database.py
```

Contract changes:

```yaml
invariants:
  - id: restore-sidecar-preservation
    statement: "WAL/SHM повреждённой БД сохраняются до replace"
    enforcement: preserve_sidecars
    tests: [tests/test_restore_preserves_wal.py]

  - id: maintenance-lock-identity
    statement: "release только владельцем; stale не снимает живой lock"
    enforcement: lock_token
    tests: [tests/test_maintenance_lock_identity.py]
```

Acceptance:

- [ ] main + `-wal` + `-shm` в preservation-set;
- [ ] fsync до `os.replace`;
- [ ] stale-lock не удаляет живой lock;
- [ ] release проверяет owner;
- [ ] failed restore не оставляет `.restore.*`;
- [ ] full pytest green.

Tests:

```text
tests/test_restore_preserves_wal.py
tests/test_restore_atomic.py
tests/test_db_recovery.py
tests/test_maintenance_lock_identity.py
```

### 6.2 SEC-01: admin не входит по IP

**Lead:** `security_surface`  
**Support:** `auth_access`, `usage_scenarios`

Файлы:

```text
dds_web/auto_login.py
dds_web/security.py
config.json.example
docs/security.md
tests/test_auto_login_security.py
```

Contract change:

```yaml
conditions:
  - id: login.policy
    table:
      - {ip: mapped, password: valid, role: admin, result: deny-step-up}
```

Acceptance:

- [ ] admin убран из `ip_user_map`;
- [ ] admin без пароля/step-up не получает сессию;
- [ ] обычный пользователь не видит admin controls;
- [ ] docs описывают риск и настройку;
- [ ] login/logout/redirect tests green.

### 6.3 Release 1.4.19

- [x] версия в `pyproject.toml` и `config.py`;
- [x] full pytest;
- [x] ruff/mypy/lint-imports;
- [x] aspects/behavior gates;
- [x] release build/verify;
- [ ] target deploy + smoke;
- [ ] evidence в `reports/independent-audit-2026-12-11/`.

## 7. Acceptance criteria эпика

### P0

- [x] SEC-01 закрыт;
- [x] BKP-01 закрыт;
- [ ] release 1.4.19 проверен на target (target недоступен).

### P1

- [x] scan heartbeat/terminal/CAS/cancel/SSE;
- [x] FTS title preservation, module dedup;
- [x] lock identity and backup WAL preservation; relation batch + backup artifact still open;
- [ ] XSS, brute-force, client IP, supervisor headers/no-store;
- [x] proxy timeout, retry, DdsApi timeout; async cancellation still open;
- [x] DWG color_gray; limits/truncation/cache/sidecar still open.

### Качество

- [ ] 25/25 behavior contracts passing;
- [ ] 0 unowned runtime files;
- [ ] full pytest green;
- [ ] coverage не ниже 80.40/68.73;
- [ ] target smoke green;
- [ ] docs/ADR обновлены при изменении поведения.

## 8. Обязательные проверки

Для каждого дефекта:

```bash
python tools/agent_context.py --aspect <lead>
python tools/check_aspects.py --aspect <lead>
python tools/check_behavior.py --aspect <lead>
pytest <target tests> -q
```

Перед релизом волны:

```bash
pytest tests -v
ruff check <changed files>
mypy dds_core dds_web tools
lint-imports
python tools/check_aspects.py --check
python tools/check_behavior.py --check
python tools/check_quality_gates.py
python tools/check_markdown_links.py
```

Для UI/DWG дополнительно:

```bash
pytest tests/smoke/ -v
pytest tests/dwg -q
```

## 9. Git и review

- Ветка: `agent/dds-rem-001-<wave>`.
- Один writer на lead aspect.
- Коммиты — Conventional Commits, только после явного разрешения.
- Не делать `git add -A`; не трогать чужие изменения.
- Reviewer получает diff + contract + evidence, без объяснений автора.
- Merge только после полного прогона и review.

## 10. Evidence template

```md
## DDS-REM-001.x evidence

- Aspect:
- Defect IDs:
- Contract changes:
- Reproduction test:
- Commands + exit codes:
- Full pytest:
- Coverage:
- Static checks:
- Review:
- Release:
- Target:
- Remaining risks:
```

## 11. Риски и решения

| Риск | Решение |
|---|---|
| Admin lockout после SEC-01 | step-up fallback + проверка admin login до релиза |
| WAL preservation занимает место | retention policy + disk check |
| FTS rebuild долгий | maintenance window + backup |
| CAS scan ломает активный скан | drain + feature flag + rollback |
| SSE client cache | cache-busting + hard reload |
| XSS escape ломает UI | JS tests + smoke |
| DWG cache invalidation | versioned key + cleanup |
| P2 рефакторинг регрессирует | отдельные PR, не смешивать с P1 |

## 12. Definition of Ready

- [ ] дефект воспроизводится тестом/процедурой;
- [ ] назначен lead aspect;
- [ ] определён contract element;
- [ ] назначены supporting aspects;
- [ ] понятен acceptance;
- [ ] определён release.

## 13. Definition of Done

- [ ] reproduction test падает до fix;
- [ ] fix минимален;
- [ ] contract обновлён;
- [ ] targeted + full pytest green;
- [ ] static checks green;
- [ ] aspect/behavior gates green;
- [ ] review approved;
- [ ] release verified;
- [ ] target smoke или причина;
- [ ] evidence приложен.

## 14. Стартовый prompt для исполнителя

```text
Implement DDS-REM-001.1 only.
Read:
  reports/independent-audit-2026-12-11/TASK-REMEDIATION-001.md
  reports/independent-audit-2026-12-11/FULL-AUDIT-ASPECTS.md
  architecture/aspects.yaml
  architecture/behavior/backup_restore.yaml
  architecture/behavior/security_surface.yaml

Lead aspects: backup_restore (BKP-01), security_surface (SEC-01).
Do not start waves 2-7.
For each defect:
  1. generate context pack;
  2. add a failing reproduction test;
  3. update behavior contract;
  4. fix only in aspect slice;
  5. run targeted + full pytest + gates;
  6. produce evidence.

Do not commit, release, or change target without explicit approval.
```
