# Архитектурный аудит DDS

Дата: 2026-11-20
Режим: read-only анализ; production-БД не изменялась.

## 1. Сильные стороны

- Направление слоёв в целом соблюдается: `dds_web → application → domain`,
  infrastructure реализует протоколы.
- `dds_core/domain` не импортирует application/infrastructure/web
  (кроме `TYPE_CHECKING`-ссылки models → interfaces).
- `dds_core/application` не импортирует infrastructure.
- Роутеры не импортируют infrastructure напрямую.
- `dds_web/api.py` — короткий агрегатор; routers/schemas разделены.
- Composition root выделен в `dds_web/bootstrap/components.py` и
  `dds_web/lifespan.py`.
- `lint-imports`: 5 контрактов, 0 нарушений.
- `mypy`: 122 source files, без ошибок.
- 601 unit/API и 20 smoke-тестов.

## 2. Критичные архитектурные нарушения

### P0. DB-maintenance оказался в presentation layer

Файлы:

```text
dds_web/db_recovery.py       — sqlite3 + импорт CURRENT_SCHEMA_VERSION
dds_web/database_diagnostics.py — прямые PRAGMA/SQL
dds_web/db_backup.py         — sqlite3 + backup/compression
dds_web/routers/system.py    — orchestration backup/restore
```

Это противоречит `docs/architecture-rules.md`:

- SQL разрешён только в infrastructure/tools/tests;
- concrete infrastructure разрешён только в composition root;
- routers не содержат бизнес-логику.

Следствие: web-слой знает о схеме, файлах, SQLite и migration constants.

**Исправление:** вынести в:

```text
dds_core/domain/interfaces.py         — IDatabaseMaintenance
dds_core/infrastructure/db_maintenance.py
dds_core/application/database_maintenance_service.py
```

Роутер должен только вызвать application-service и преобразовать
доменные ошибки в HTTP.

### P0. Архитектурные тесты не ловят эти нарушения

`tests/test_architecture_rules.py` проверяет:

- SQL в application;
- infrastructure-импорты в routers.

Не проверяет:

- direct `sqlite3`/PRAGMA в `dds_web`;
- infrastructure-импорты в `dds_web/db_*`;
- бизнес-логику backup/restore в router;
- composition-root allowlist.

`lint-imports` не запрещает `dds_web → infrastructure` целиком,
поскольку это разрешено composition root.

### P1. `ScanPipeline` и `ScanOrchestrator` — God-классы

```text
ScanPipeline      1747 строк
ScanOrchestrator  1541 строка
lifespan()         437 строк
create_app...      614 строк
DatabaseManager     661 строка
```

В `ScanPipeline` смешаны:

- directory traversal;
- hashing/skip/duplicate;
- extraction workers;
- batching/commit;
- metrics;
- cancellation;
- persistence coordination.

В `ScanOrchestrator` смешаны:

- primary/secondary;
- recovery state;
- status/caching;
- relations;
- native;
- TQR;
- deletion.

**Риск:** высокая цена изменений, сложное тестирование, скрытые
сценарии отказа.

### P1. `bootstrap/components.py` возвращает `dict[str, Any]`

405 строк, компоненты адресуются строковыми ключами:

```text
components["scan_orchestrator"]
components["native_file_repository"]
```

Нет статического контракта состава приложения. Новый компонент легко
забыть/переименовать; mypy не проверяет ключи.

**Исправление:** dataclass `ApplicationComponents` с типизированными
полями и one-time construction.

### P1. `domain/interfaces.py` слишком широкий

```text
2755 строк
27 Protocol-классов
```

Многие протоколы объединяют чтение, запись, lifecycle и диагностику.
Это затрудняет fake-объекты и нарушает Interface Segregation.

Также есть тип-цикл:

```text
models -> interfaces (TYPE_CHECKING)
interfaces -> models/index_plan
```

Он не ломает runtime, но усложняет статический анализ.

### P2. Конкретная зависимость application → application

`ScanOrchestrator` импортирует конкретный `NativeFileService`, а не
Protocol. Это ухудшает заменяемость/тестируемость.

**Исправление:** `INativeFileService` в domain/application-контракте.

### P2. Цикл `dds_web/db_recovery ↔ dds_web/db_backup`

Импорты ленивые, runtime-цикл обойдён, но модульная связность плохая.
После выноса DB-maintenance в infrastructure цикл исчезнет.

### P3. Широкие `except Exception`

Найдено ~36 мест. Часть обоснована (worker/module shutdown), но
часть скрывает причины и не публикует структурированную ошибку.
Нужен единый policy: expected exception → domain error; unexpected →
log + re-raise/health event.

### P3. Frontend-монолиты

```text
app.js       1981 строка
settings.js  1690 строк
```

Смешаны state, rendering, API, event wiring. Для поддержки интерфейса
лучше разделить:

- settings API/client;
- renderers;
- event controllers;
- recovery/backup UI.

## 3. DI-оценка

Хорошо:

- application-сервисы принимают зависимости через конструктор;
- repositories реализуют Protocol;
- infrastructure создаётся в composition root;
- routers получают `CtxDep`, а не глобальные объекты.

Слабые места:

- `APIContext` — широкий контейнер (mild service locator);
- bootstrap `dict` вместо типизированного контейнера;
- concrete `NativeFileService` в orchestrator;
- web DB-maintenance напрямую зависит от infra.

## 4. Приоритетный план

1. **P0** — вынести backup/recovery/diagnostics/optimization в
   infrastructure + application service; router только HTTP.
2. **P0** — расширить `tests/test_architecture_rules.py`:
   запрет `sqlite3` и `dds_core.infrastructure` во всём `dds_web`,
   кроме `lifespan.py`/`bootstrap/*`; запрет business logic imports
   в routers.
3. **P1** — типизированный `ApplicationComponents`.
4. **P1** — разделить `ScanPipeline` на collaborators:
   directory, hashing, extraction, writer, metrics, cancellation.
5. **P1** — разделить `domain/interfaces.py` по возможностям:
   document read, index write, relations, native, scan state.
6. **P2** — `INativeFileService`; убрать concrete app dependency.
7. **P2** — разбить `DatabaseManager` на schema/migrations/status.
8. **P3** — frontend modules; единый exception policy; убрать
   дублирующиеся status renderers.

## 5. Вывод

Архитектурный фундамент хороший: слои, Protocol-DI, composition root
и автоматические контракты присутствуют. Основной долг — не в
базовом направлении зависимостей, а в том, что **новый
DB-maintenance слой добавлен в web**, а крупные scan/lifespan-модули
перегружены ответственностями. Сначала нужно вернуть DB-maintenance
в infrastructure/application и закрыть архитектурные guardrails,
затем дробить scan-подсистему.

---

# Обновление после рефакторинга (2026-11-20)

Выполнено:

1. DB-maintenance вынесен из `dds_web` в
   `dds_core/infrastructure/database_{diagnostics,backup,recovery,maintenance}.py`.
2. Введены `IDatabaseMaintenance` и `IDatabaseMaintenanceService`;
   web-router использует application-service.
3. `run.py`/`lifespan` используют concrete recovery только как
   composition root.
4. `bootstrap/components.py` возвращает типизированный
   `ApplicationComponents` dataclass.
5. `ScanOrchestrator` зависит от `INativeFileService`, а не от
   concrete `NativeFileService`.
6. Добавлены guardrails:
   - web не импортирует infrastructure вне lifespan/bootstrap;
   - web не импортирует sqlite3;
   - domain не импортирует верхние слои.
7. Выполнен следующий этап: расчёт/кэш `IndexStatus` вынесен из
   `ScanOrchestrator` в `IndexStatusService`.
8. Выполнен следующий этап: запись scan-метрик вынесена из
   `ScanPipeline` в `ScanMetricsRecorder`.
9. Выполнен следующий этап: чтение статуса сканирования и сброс
   зависших записей вынесены в `ScanStatusService`.
10. Выполнен следующий этап: операции очереди с отменой вынесены
    в `scan_queue.py` (`wait_task_or_cancel`, `put_or_cancel`).
11. Начата декомпозиция `domain/interfaces.py`: контракты
    обслуживания БД и native вынесены в `domain/maintenance.py`
    с обратной совместимостью реэкспорта.
12. Выполнен следующий этап: repository/query-контракты вынесены
    в `domain/repositories.py`; прямые потребители обновлены.
13. Выполнен следующий этап: module-контракты вынесены в
    `domain/modules.py` (`IModule`, `ISecondaryProcessor`,
    `IModuleLifecycle`).
14. Выполнен следующий этап: document/text-контракты вынесены
    в `domain/documents.py` (`ITextDocument`, `ITextExtractor`,
    `ITextIndexer`).
15. Выполнен следующий этап: relation/search-контракты вынесены
    в `domain/relations.py` и `domain/search.py`.
16. Выполнен следующий этап: `IDatabase` вынесен в
    `domain/database.py`; восстановлены полные обратно совместимые
    реэкспорты из `interfaces.py`.
17. Выполнен следующий этап: scan/infrastructure-контракты
    вынесены в `domain/scanning.py`.
18. Завершена декомпозиция `interfaces.py`: `IDocumentRepository`,
    `IScanErrorRepository`, `IScanMetricsRepository` перенесены в
    `domain/repositories.py`, `IEventBus` — в `domain/event_bus.py`.
    `interfaces.py` стал тонким реэкспортным фасадом.
19. Запись ошибок сканирования вынесена из `ScanPipeline` в
    `ScanErrorRecorder`.
20. Directory-фаза вынесена из `ScanPipeline` в
    `DirectoryScanProducer` (`scan_directory.py`).
21. Hash-логика (`_hash_single_file`, атомарный resolver) вынесена
    в `FileHashService` (`scan_hash.py`).
22. HTTP middleware и exception-handler вынесены из `lifespan.py`
    в `http_observability.py`.
23. Batch-запись планов вынесена из `ScanPipeline` в
    `ScanBatchWriter` (retry, timeout, lost-buffer outcome).
24. Построение плана индексации в subprocess вынесено из
    `ScanPipeline` в `ExtractPlanProcessor` (`scan_extract.py`).
25. Счётчики/тайминги сканирования объединены в `ScanAccounting`
    с `reset()` на каждый запуск.
26. Обработка потери буфера вынесена в `BufferLossHandler`
    (`scan_buffer_loss.py`).
27. Extract-worker loop вынесен из `ScanPipeline` в
    `ExtractWorker`; `FileTask` — в `scan_tasks.py`.
28. Финальная политика статуса сканирования вынесена в
    `ScanFinalizer` (`scan_finalizer.py`).
29. Lifecycle записей `scan_state` вынесен в `ScanRecordService`
    (`scan_records.py`).
30. Вторичная фаза вынесена из `ScanOrchestrator` в
    `SecondaryScanService`.
31. REST-клиент настроек вынесен из `settings.js` в
    `settings_api.js`.
32. HTTP-конфигурация приложения (static, middleware, routers,
    exception handler) вынесена в `configure_http_app`.
33. Сборка `AuthService` и env-именование вынесены из
    `lifespan.py` в `bootstrap/auth_setup.py`.
34. Парсинг/валидация auto-login вынесены в
    `bootstrap/auto_login_setup.py`.
35. Создание event bus, logging subscriber, thread pools и
    ProcessTaskRunner вынесено в `bootstrap/runtime.py`.
36. Создание components с recovery-fallback вынесено в
    `bootstrap/components_setup.py`.
37. Создание preview-сервисов и `APIContext` вынесено в
    `bootstrap/api_context_factory.py`.
38. Полная shutdown-очистка вынесена из `lifespan.py` в
    `bootstrap/shutdown.py`.
39. Фоновые задачи (native, secondary recovery, relation refresh,
    session cleanup) вынесены в `bootstrap/background.py`.
40. Привязка `app.state` вынесена в типизированный
    `bootstrap/app_state.py`.
41. Загрузка конфигурации и файловое логирование вынесены в
    `bootstrap/config_runtime.py`.
42. Вся startup-последовательность вынесена в
    `bootstrap/startup.py`; `lifespan.py` оставлен тонким
    контекстным менеджером.
43. Карточка документа и её helper-функции вынесены из `app.js`
    в `document_card.js`.
44. Scan monitoring/status bar вынесены из `app.js` в
    `scan_monitor.js`; обновление статуса поиска сохранено
    через `window.ScanMonitor`.
45. `SettingsRenderer` и форматтеры вынесены из `settings.js`
    в `settings_renderer.js`; scan-error state вынесен в
    `SettingsScanErrorState`.
46. UI-инициализация (status bar, scrollbar, recovery panel)
    вынесена из `app.js` в `app_ui.js`.
47. `lint-imports` и все тесты зелёные.

Остаётся:

- разбиение `ScanPipeline`/`ScanOrchestrator` и `domain/interfaces.py`;
- разбиение frontend-монолитов;
- снижение количества broad `except Exception`.


---

# Hardening (2026-11-20)

Выполнены точечные улучшения без нового дробления:

1. `IndexWriteError` добавлен в `domain/index_writer.py`.
2. `SqliteIndexWriter` транслирует `sqlite3.Error`/`RuntimeError`
   в доменную ошибку для `write_plan`, `write_plans_batch`,
   `remove_document`.
3. `ScanBatchWriter` больше не импортирует `sqlite3`.
4. Добавлен guardrail-тест: `sqlite3` запрещён в application.
5. Добавлены тесты `startup_runtime`/`shutdown_runtime`.
6. Удалены мёртвые обёртки `ScanPipeline` и обновлены docstring.
7. Исправлены устаревшие ссылки в `docs/architecture.md` и
   комментарий `settings.js`.

Контроль:

```text
unit/API: 825 passed
smoke: 20 passed
coverage: 75 % (startup 93 %, shutdown 58 %)
mypy: 160 source files
```
