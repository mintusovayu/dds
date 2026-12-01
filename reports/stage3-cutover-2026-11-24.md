# Stage 3: runtime schema v18 и готовность к Stage 4

Дата: 2026-11-24
Статус: **completed — production cutover подтверждён**

## 1. Что переключено

Runtime-код переведён на схему v18:

```text
CURRENT_SCHEMA_VERSION = 18
```

- `page_text` содержит `normalized_text`;
- `text_index_fts` — external-content FTS5;
- индексируется только `normalized_text`;
- `text_content` в FTS — UNINDEXED и берётся из `page_text`;
- триггеры `page_text_ai/ad/au` синхронизируют FTS;
- writer пишет только `page_text`;
- `text_index_page_map` удалён из runtime;
- query 2 читает `page_text.text_content` через `rowid`.

## 2. Runtime-проверка на `stage2_db.db`

Приложение запущено на полной staging-БД 16.7 ГБ, schema v18:

```text
/api/healthz                      200  2.16 ms
/api/scan/status                  200 139.98 ms
/api/index/status                 200   4.25 ms
/api/database/health              200   5.85 ms
/api/search?q=гидро&page_limit=1 200  58.73 ms
  results=5, pages_total=18, pages=1
/api/documents/{id}/card          200  27.91 ms
/api/documents/{id}/pages/0       200  10.81 ms
```

Writer runtime-тест на той же БД:

```text
write_plan("stage3-test") → page_text rows 2, FTS match +1
remove_document          → page_text rows 0, FTS match -1
```

## 3. Stage 3 baseline

Warm baseline на `stage2_db.db` с кодом v18:

```text
queries             100
errors                0
p50             75.53 ms
p95           1 051.61 ms
max           2 506.04 ms
empty search      4.57 ms
```

Golden results после переключения q2:

```text
stage2 baseline vs stage3 runtime: 100/100 identical result sets
```

## 4. Тесты

```text
unit/API .................................. 1028 passed, 2 warnings
smoke/Playwright .......................... 53 passed
ruff ...................................... passed
mypy ...................................... 205 files, strict
lint-imports .............................. 5 kept, 0 broken
```

Добавлены/обновлены:

```text
test_stage3_migration.py
test_external_fts_migration.py
test_external_fts_builder.py
test_sqlite_index_writer.py
test_page_text_migration.py
test_fts_rowids_optimization.py
```

## 5. ADR

[ADR-018: External-content FTS5](../docs/architecture-decisions/ADR-018-external-content-fts.md)

## 6. Что осталось до production

- [x] Полный backup target DB;
- [x] собрать/сверить `stage2_db.db` из финального snapshot target;
- [x] остановить write-путь (scan) на maintenance-окно;
- [x] подменить DB через builder + backup + swap;
- [x] запустить v18 release;
- [x] прогнать smoke и golden gate на target;
- [x] оставить rollback-версию и старую DB.

Подтверждение: target `192.168.0.151:8000` отдаёт schema18,
`documents=154060`, DB 16.7 ГБ; UI/lazy pages проверены.

## 7. Ограничения

- In-place миграция 28 ГБ ранее остановлена из-за WAL/места;
  используем **builder + backup + swap**.
- Ranking изменился из-за индекса только по normalized:
  total parity 100%, top-1 90%, mean top-10 overlap 89.7%.
- До production cutover target работает на старой схеме.

## 8. Готовность к Stage 4

Stage 3 **staging/runtime** завершён. Для старта Stage 4 нужен
production cutover; после него — hypercare:

```text
- 24h мониторинг p50/p95/errors
- проверка golden queries на target
- проверка slow queries/DB size/WAL
- backup/restore dry-run
- rollback readiness
```
