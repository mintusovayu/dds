# Phase 3: выполнено

Дата: 2026-12-01
Версия: 1.1.83
Схема: 29

## 1. Архитектурные долги закрыты

### system.py разделён

- `dds_web/routers/database.py` — database health/backup/restore;
- `dds_web/routers/settings.py` — settings GET/POST;
- `dds_web/routers/logs.py` — logs list/download/archive;
- `dds_web/routers/imports.py` — file names export, RB_DocCard,
  TQR registry upload;
- `system.py` — только health/readyz/connection/metrics/alerts/
  diagnostics (163 строки).

URL не изменены; routers подключены в `api.py`.

### supervisor.py разделён

- `supervisor.py` — lifecycle/supervision (381 строка);
- `supervisor_http.py` — HTTP handler/server (402 строки);
- `supervisor_maintenance.py` — maintenance template и backup
  candidates (438 строк).

`_Handler`/`_SupervisorHTTPServer` реэкспортированы для совместимости
тестов.

### scan_pipeline.py разделён

- `scan_pipeline.py` — orchestration/constructor/run;
- `scan_pipeline_phases.py` — hash/extract phase workers.

Размер: 837 + 242 строки.

### Мёртвый код

- `dds_core/application/snippet_terms_extractor.py` удалён;
- `tests/test_snippet_terms_extractor.py` удалён;
- ADR-006 обновлён записью о переносе контракта в `snippet_builder`;
- ссылки в architecture/docs обновлены.

### Query-plan тесты

Добавлен `tests/test_query_plans.py`:

- FTS page query не содержит `COUNT(*) OVER()`;
- отдельный `COUNT(DISTINCT)`;
- `document_family_members` join использует
  `idx_family_members_family`.

### Правила против повторения

`tests/test_architecture_rules.py`:

- SQL-литералы в application вне allowlist запрещены;
- бюджеты модулей:
  `system.py ≤300`, new routers ≤250–350,
  `supervisor* ≤500/550`, `scan_pipeline ≤900`,
  phases ≤300;
- route-inventory auth-тест рекурсивно проверяет все `/api`;
- admin-проверка scan start/cancel.

CI job `quality` запускает ruff/mypy/lint-imports/unit/bundle.

## 2. Проверки

```text
unit/API .......................... 1157 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 249 files, strict
lint-imports ...................... 5/5 kept
bundle check ...................... актуален
```

## 3. Release

```text
dist/dds-1.1.83.zip
SHA-256: 33f11b14b1ecc6eb1fe15da4971f60b789121ea8d960d4a7d2e20201cbe45150
files: 242
verify: OK
```

## 4. Target

Target `192.168.0.151` недоступен:

```text
ping → 100% loss
:8000 → connection refused
SMB → NT_STATUS_CONNECTION_REFUSED
```

### Необходимые действия на target

1. Включить target; проверить сеть, `:8000`, SMB.
2. Backup:
   - `dds_database.db`;
   - `-wal`, `-shm`;
   - auth store.
3. Выставить `DDS_SUPERVISOR_ACTION_TOKEN`.
4. Загрузить `dds-1.1.83.zip` в `DDS_CUTOVER`.
5. Остановить DDS; развернуть 1.1.83.
6. `pip install -r requirements.txt`.
7. Запустить; проверить schema29.
8. Проверить:
   ```bash
   curl -i /api/healthz          # 200
   curl -i /api/readyz           # 200
   curl -i /api/search?q=test    # 401
   ```
9. Войти в UI; проверить поиск, карточки, теги, режим «Только теги».
10. Проверить SSE `/api/scan/progress` и Last-Event-ID.
11. Проверить scan start/cancel/status.
12. Проверить supervisor:
    без токена `POST /api/bootstrap/retry` → 403;
    с токеном → 202.
13. Проверить database/settings/logs/imports routes после split.
14. Прогнать production-бенчмарки FTS/secondary/tag.
15. Rollback: остановить, вернуть backup и предыдущий релиз.

## 5. Вывод

Все перечисленные архитектурные долги закрыты локально.
Остались только target-операции: deploy, миграция, проверка
безопасности/SSE/сканирования и production-бенчмарки.
