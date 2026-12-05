# Phase P0: startup hotfix, clean release, rollback checkpoint

Дата: 2026-12-02  
Версия: **1.1.93**  
Tag: `v1.1.93-p0`

## R-001. Startup не читает всю БД

Было:

```python
header = candidate.read_bytes()[:16]
```

Стало:

```python
header = read_sqlite_header(candidate)
```

`read_sqlite_header()` в
`dds_core/infrastructure/database_diagnostics.py` читает ровно
16 байт через `open("rb").read(16)`.

Тесты:

```text
tests/test_startup_database_header.py .......... 2 passed
- Path.read_bytes monkeypatched to fail
- sparse 14 GiB file: header-only read
```

Проверки:

```text
unit .......................... 1222 passed
smoke ......................... 94 passed
ruff .......................... clean
mypy .......................... 255 files, no issues
```

## R-002. Clean release discipline

Текущее состояние:

```text
branch: agent/phase-f-clean-checkout
git status: clean
commits:
  b39f228 feat: complete D-01/D-04 search and UI hardening
  5f7f99b fix: read only the SQLite header during startup preflight
  1dee9ca docs: record P0 startup hotfix and clean release
tag: v1.1.93-p0
```

Release собран из `git archive v1.1.93-p0`, не из грязного
рабочего дерева:

```text
dist/dds-1.1.93.zip
files: 245
size:  1 000 411 bytes
SHA-256:
9c598a599fe436cf3d61720b6508e501bfffd659c131419c3e515bd31ce80ee4
verify: OK
```

## R-003. Rollback checkpoint

Target backup:

```text
C:\DDS\app\dds_base\dds_database.db.pre-v30
size: 19 265 601 536 bytes
```

Recovery/restore unit suite:

```text
tests/test_db_recovery.py + startup header tests ... 19 passed
```

Rollback runbook: `reports/phaseG-target-rollout-2026-12-02.md`.

## Target state

Target сейчас работает на **1.1.92 / schema 30**:

```text
/api/readyz: ready
documents:   154311
```

P0 code/release **готов**, но production-target ещё не обновлён
на 1.1.93. По плану P0 это release checkpoint; фактический rollout
1.1.93 относится к этапу deploy (Phase 7 / начало P1). До этого
target сохраняет старый startup-код, хотя backup `.pre-v30`
существует.

## Готовность к P1

P0 закрыт на уровне кода, тестов, тега и воспроизводимого релиза.
Можно переходить к P1:

1. FTS parity;
2. backup before migration;
3. tag page-size;
4. coverage/CI;
5. tag rebuild memory;
6. reverse proxy/TLS.

Не закрыто P1/P2 из аудита — это следующие этапы плана.
