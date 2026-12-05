# Phase P1: FTS parity, migration backup, tag page size

Дата: 2026-12-02  
Версия: **1.1.94**  
Tag: `v1.1.94-p1`  
Схема: 30

## R-010. Реальная FTS parity

`DatabaseManager.index_status()` теперь выполняет четыре быстрых
COUNT-запроса:

```text
documents
page_text
text_index_fts
document_search_fts
```

и требует:

```text
docs == document_search_fts
page_text == text_index_fts
```

Contentless FTS5 поддерживает COUNT(*) через docsize; чтения
текстовых колонок нет.

Проверка на копии target-БД:

```text
documents:       154 060
doc_fts:         154 060
page_text:       2 293 577
page_fts:        2 293 577
index_status:    180 ms
requires_reindex: false
```

Тест с удалённым `document_search_fts` и с удалённым
`text_index_fts` теперь даёт `requires_reindex=True`.

`database_diagnostics` и `tools/scan_invariants` используют
реальные counts, а не page_text-подстановку.

## R-011. Backup перед миграцией

При `schema_status == migratable` preflight:

1. создаёт compressed backup
   `create_compressed_backup` в `<db>/backups`;
2. проверяет место (2× DB + 128 MiB);
3. проверяет backup metadata/quick_check;
4. только затем запускает `migrate`.

Если backup не создан, миграция **отменяется**, БД не меняется,
DDS уходит в recovery.

Новые тесты:

```text
test_preflight_auto_does_not_read_stdin  -> backup created
test_preflight_aborts_migration_when_backup_fails -> schema unchanged
```

## R-030. Tag page-size

Ранее UI разрешал 500, repository резал до 100. Теперь:

- API `/api/tags/search` принимает `limit 1..500`;
- `SqliteTagRepository.search_tags` cap 500;
- тест на 120 тегов с limit500 возвращает 120.

## R-012/R-013. Backup visibility and migration runbook

Добавлен [docs/migration-runbook.md](../docs/migration-runbook.md):

- automatic backup gate;
- manual `.pre-vNEXT` checkpoint;
- migration command;
- parity verification;
- rollback procedure.

Compressed `dds_backup_*.db.xz` видны существующему backup API.
Manual `.pre-v30` остаётся ручным checkpoint и не попадает в
автоматический restore candidate — это явно описано в runbook.

## Проверки

```text
unit .......................... 1225 passed
smoke ......................... 94 passed
ruff .......................... clean
mypy .......................... 255 files, no issues
docs links .................... OK
```

## Release

Собран из clean tag `v1.1.94-p1` через `git archive`:

```text
dist/dds-1.1.94.zip
files: 245
size:  1 000 669 bytes
SHA-256:
aa45badce2a61df27df81e99a4138b342d17e35d72f289b17688ce027c6f955d
verify: OK
```

## Target

Target отключён пользователем до завтра. P1 release не развёрнут
на production; target остаётся на 1.1.92/schema30.

## Готовность к P2

P1 data-integrity закрыт на уровне кода, тестов, clean tag и
release. P2 (lifecycle/workers/pool) можно начинать; deployment
P1/P0 на target — отдельный rollout после включения target.
