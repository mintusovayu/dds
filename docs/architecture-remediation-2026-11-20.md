# Architecture remediation — Stage 1

Дата: 2026-11-20

Основание: `architecture-deep-audit-2026-11-20.md`.

## Выполнено

### 1. Безопасная работа с `managed_tables`

В `module_loader.py`:

- добавлена строгая проверка идентификаторов SQLite:
  `^[A-Za-z_][A-Za-z0-9_]*$`;
- `managed_tables` валидируются при разборе manifest;
- список, полученный от модуля, повторно валидируется перед
  `table_exists`;
- `DROP TABLE` выполняется с quoted identifier;
- rollback не маскирует исходную ошибку, если manifest невалиден.

Добавлены тесты:

- `test_module_loader_validation.py`.

### 2. Удалён устаревший SQL allowlist

`scan_pipeline.py` больше не входит в legacy SQL allowlist:
в файле нет SQL-вызовов. Обновлены `architecture-rules.md` и
`test_architecture_rules.py`.

### 3. Тесты module subsystem

Добавлены:

- `test_dependency_checker.py` — версии, внешние библиотеки,
  зависимости, API-совместимость, топологическая сортировка,
  циклы, `validate_all`;
- `test_module_lifecycle.py` — пустой каталог, ошибки зависимостей,
  успешная загрузка/событие, ошибка загрузки/событие, shutdown.

Покрытие:

```text
dependency_checker.py  12 % → 85 %
module_loader.py       16 % → 51 %
module_lifecycle.py    17 % → 49 %
overall                75 % → 77 %
```

### 4. Зафиксировано ограничение auth

В `deployment.md` добавлен раздел:

- `AuthService` хранит сессии в памяти;
- допустим только single-worker uvicorn;
- для нескольких workers нужен внешний session store.

### 5. Доменный селектор состава комплекта

Добавлен [`dds_core/domain/document_set.py`](../dds_core/domain/document_set.py):

- `set_key_from_family` (удалён как неиспользуемый);
- `DocumentSetMember`;
- `latest_members`.

`DocumentSetExportService` больше не хранит собственную
бизнес-политику выбора последней ревизии: она вынесена в domain.
Добавлены тесты `test_document_set_domain.py`.

### 6. Auth dependency contract

В `auth.py` добавлен `AuthServiceProtocol`; `AuthDep` и `pages.py`
теперь зависят от протокола, а не от конкретного класса.

Debug-route `/api/debug/filter-events` защищён `AdminSessionDep`.

### 7. Удалён no-op API поисковой иконки

После удаления Activity Bar методы `setSearchIconActive` /
`getSearchIconActive` больше не управляли существующим DOM.
Удалены из `app.js`, а вызовы — из `settings.js`.

### 8. Диагностика подавленных ошибок

Добавлено журналирование в местах, где ошибки ранее терялись:

- `ModuleLoader._rollback_module` — ошибка `DROP TABLE`;
- `ModuleLifecycle` — ошибка `request_shutdown()`;
- `DocumentSetExportService` — пропуск повреждённого PDF.

Поведение не изменено: rollback/экспорт продолжают работу, но сбой
теперь виден в `dds.log`.

### 9. Удалён мёртвый CSS

Удалены правила:

```text
.activity-bar*
.doc-render-controls
.page-render-fallback
.doc-card__header
.doc-card__badge*
.doc-card__code
.doc-file-meta__facts
.doc-card__set-revisions
```

### 10. Узкие зависимости router-ов

В `dds_web/context.py` добавлены:

- `DocumentDeps` / `DocumentDepsDep`;
- `SearchDeps` / `SearchDepsDep`;
- `ReferenceDeps`;
- `IndexDeps`;
- `ModuleDeps`;
- `SystemDeps`;
- `ScanDeps` (с callbacks `_scan_task`/`scan_lock`);
- `PageDeps`;
- `AuthActionDeps`.

Все API-роутеры и страничные handler-ы больше не получают весь
`APIContext`: они зависят только от нужных сервисов. Состояние
`_scan_task`/`scan_lock` передаётся через контролируемые callbacks
`ScanDeps`, без доступа к приватным полям контекста.

Добавлен `tests/test_frontend_static.py`: каждый JS-файл проходит
`node --check`.

### 11. Auth service и frontend utils выделены

- `User`, `Session`, `UserRole` вынесены в `dds_web/auth_models.py`;
- `AuthService` и `AuthServiceProtocol` вынесены в
  `dds_web/auth_service.py`;
- `auth.py` реэкспортирует их для совместимости;
- `DocumentUtils` вынесены из `document.js` в
  `dds_web/static/js/document_utils.js`;
- `ViewModeManager` вынесен в
  `dds_web/static/js/document_view_mode.js`;
- `DocumentLoader` вынесен в
  `dds_web/static/js/document_loader.js`;
- шаблон загружает модули перед `document.js`;
- добавлен статический тест `node --check` для всех JS-файлов.

### 12. Покрытие auth-зависимостей

Добавлен `tests/test_auth_dependencies.py` (15 тестов):

- Bearer/cookie/auto-login token extraction;
- `get_current_user` 401;
- `require_admin` 403;
- optional session;
- `require_login` redirect;
- `require_admin_page`.

Покрытие `dds_web/auth.py` выросло с 46.8 % до 97.4 %.

### 13. Ужесточён mypy

Включены:

```toml
check_untyped_defs = true
disallow_untyped_defs = true
```

До включения были аннотированы оставшиеся 15 сигнатур
(render/word cache, secondary scan, PyMuPDF stderr capture,
bootstrap/lifespan, stream download, SSE, HTTP middleware).

### 14. ScanOrchestrator: финализация вынесена

`run_primary_scan` уменьшен с 321 до 249 строк:

- `_remove_missing_documents()`;
- `_rebuild_identifier_index()`.

Добавлены тесты `test_scan_orchestrator_helpers.py` и
`test_scan_orchestrator_delegates.py`.
Покрытие `scan_orchestrator.py` выросло с 36.7 % до 58.0 %.

### 15. Покрытие documents/reference API

Добавлены:

- `test_reference_api.py` — темы, 503/500/успех справочников;
- `test_documents_stream.py` — полная отдача без Range;
- `test_documents_api_contracts.py` — 404/200 скачивания,
  native 503, диапазон страниц, недоступность подсветки.

`routers/reference.py`: 39.4 % → 93.9 %.
`routers/documents.py`: 32.5 % → 69.2 %.
`routers/system.py`: 39.1 % → 83.4 %.
`scan_orchestrator.py`: 36.7 % → 75.9 %.
`module_lifecycle.py`: 50.0 % → 88.3 %.
Общее покрытие: 81 %.

### 16. CSS: удалены точные дубли

Удалены 12 точных/вложенных дублей правил
(`:root`, `.sidebar`, `.settings-*`, `.doc-title-block`,
`.doc-file-meta__value` и др.). Размер `base.css` уменьшен
примерно с 86 до 72 KB.

### 17. CSS: структурные тесты

Добавлен `test_css_structure.py`:

- баланс `{}` в `base.css`;
- запрет точных дублей selector+declarations.

### 18. Покрытие LoggingSubscriber

Добавлен `test_logging_subscriber.py`:

- level mapping;
- `event_types_for_level`;
- фильтрация до сериализации;
- запись JSON в лог.

`logging_subscriber.py`: 33.7 % → 57.0 %.

### 19. Multi-worker guard

Добавлен `dds_web/workers.py`:

- определение workers из `WEB_CONCURRENCY`,
  `UVICORN_WORKERS`, `GUNICORN_WORKERS`, `GUNICORN_CMD_ARGS`;
- fail-fast `MultiWorkerUnsupportedError`;
- явный обход `DDS_ALLOW_MULTI_WORKER=1` с предупреждением.

Добавлены тесты `test_workers_guard.py`.

### 20. Покрытие metadata/index status

Добавлены:

- `test_document_metadata_service.py` — 4 теста;
- `test_index_status_service.py` — 10 тестов
  (кэш, TTL, refresh, scanner failure, empty,
  fully indexed, duplicate, modified).

`document_metadata_service.py`: 34.0 % → 97.9 %.
`index_status_service.py`: 35.5 % → 86.9 %.
Общее покрытие: 82 %.

### 21. Карточка документа: метаданные растягиваются влево

Заголовок карточки переведён с grid `1.25fr / 0.75fr` на flex:

- блок названия/ревизий занимает ширину контента (до 48 %);
- блок пути/размера/страниц/даты растягивается влево до названия;
- путь отображается в одну строку с `text-overflow: ellipsis`,
  полный путь доступен в `title`;
- при ширине ≤ 1000 px блоки складываются вертикально.

Проверено в Chromium на 1920/1600/1280/1024/900/700 px:
переносов пути на новую строку нет.

## Итоговые проверки

```text
unit/API .... 825 passed
smoke ....... 20 passed
full ........ 845 passed
coverage .... 77 %
ruff ........ passed
mypy ........ 161 files
lint-imports  5 kept, 0 broken
docs ........ 0 errors
```

## Следующие этапы

### P1

1. Разбить `APIContext` (27 аргументов) на узкие зависимости.
2. Ввести `IAuthService` и убрать прямые `app.state`-обращения
   из auth/auto-login/observability.
3. Вынести политику состава комплекта из infrastructure
   (`DocumentSetExportService`) в application и переиспользовать
   в `DocumentCardQuery`.
4. Сократить `scan_orchestrator.py`, `scan_pipeline.py`,
   `auth.py`, `document.js`.

### P2

5. Удалить dead CSS/no-op search-icon API.
6. Сократить broad exceptions.
7. Добавить ESLint и JS unit-тесты.
8. Закрыть/удалить debug-route `filter-events`.
