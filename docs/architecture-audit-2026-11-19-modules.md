# Аудит модулей, структуры и инверсии зависимостей

## Инвентаризация

- всего Python-файлов: **174**;
- domain: **8**;
- application: **31**;
- infrastructure: **22**;
- subprocess_tasks: **2**;
- dds_web: **28**;
- tools: **19**;
- tests: **59**.

Внутренний граф без tests: **104 модуля**, **701 импорт**.

## Направление зависимостей

`lint-imports`:

```text
Contracts: 5 kept, 0 broken
```

AST-анализ подтверждает:

- domain не импортирует application/infrastructure/web;
- application не импортирует infrastructure/subprocess/web;
- infrastructure не импортирует web;
- subprocess_tasks изолирован, кроме разрешённого
  `dds_web.lifespan -> pdf_workers`.

Найдено **18** рёбер web → infrastructure. Все они находятся в
`dds_web/lifespan.py` — composition root. Это осознанная точка сборки,
а не нарушение прикладных модулей.

## Циклы

AST находит три пары в domain:

- `models` ↔ `interfaces`;
- `index_plan` ↔ `interfaces`;
- `index_plan` ↔ `models`.

Это type-only связи: `models` импортирует `IEventBus` только под
`TYPE_CHECKING`. Runtime-циклов нет.

## Инверсия зависимостей

### `IDocumentRelationService`

До аудита `dds_web/api.py` импортировал конкретный
`DocumentRelationService` из application. Теперь API зависит от
`IDocumentRelationService`; протокол расширен:

- `refresh_registry_links`;
- `ensure_tqr_resolution`;
- `get_card`.

`lifespan` передаёт concrete-реализацию через DI.

### Остальные зависимости

Presentation использует конкретные application-сервисы
(`SearchEngine`, `ScanOrchestrator` и т.п.), но это разрешённое
направление web → application. Полный переход на протоколы для всех
сервисов не даёт практической выгоды.

## Нейминг

| Модуль | Слой | Оценка |
|---|---|---|
| `tqr_resolution_extractor.py` | application | корректно |
| `tqr_reference_extractor.py` | application | корректно |
| `tqr_registry_importer.py` | infrastructure | корректно |
| `sqlite_*_repository.py` | infrastructure | корректно |
| `document_relation_service.py` | application | facade, 57 строк |
| `database.py` | infrastructure | корректно |

Замечания:

1. `tqr_registry_importer.py` содержит и importer, и
   `find_tqr_registry()` (locator). Имя уже, чем ответственность.
2. Relation-слой разделён:
   - `document_relation_builder.py` — write/rebuild;
   - `document_card_query.py` — read model;
   - `tqr_resolution_service.py` — решения TQR;
   - `document_relation_service.py` — 57-строчный facade.
   Осталось вынести SQL relation-слоя в repository.
3. `dds_web/api.py` теперь 43-строчный агрегатор; все 30 маршрутов
   разнесены по system/modules/search/reference/auth/index/documents/scan routers.
   `create_components`/`initialize_modules` вынесены в `dds_web/bootstrap/`.

## Структура каталогов

```text
dds_core/domain          — модели, протоколы, события, план
dds_core/application     — сценарии и сервисы
dds_core/infrastructure  — SQLite, PyMuPDF, XLSX, процессы
dds_core/subprocess_tasks— изолированные worker-функции
dds_web                  — FastAPI, auth, pages, composition root
tools                    — CLI/диагностика
tests                    — unit/smoke/benchmarks
```

Подтверждённые отклонения:

- **SQL в application** остаётся в module/reference/scan-pipeline
  инфраструктурных сценариях (`module_loader.py`,
  `module_lifecycle.py`, `reference_data_initializer.py`,
  `scan_pipeline.py`); relation/card/TQR/scan-state/metadata SQL
  вынесены в SQLite repositories.
  `execute/execute_write`. Формально application зависит от
  `IDatabase`, но SQL-детали не полностью вынесены в repository.
- **CLI XLSX**: `tools/analyze_tqr_registry.py` содержит собственный
  XLSX-ридер; `tools/import_tqr_registry.py` уже использует общий
  importer.

## Исправлено в этом аудите

- API переведён на `IDocumentRelationService`;
- `TQR-решения` и read-model карточки вынесены в SQLite repositories;
- write/read relation-слоя вынесен в `SqliteDocumentRelationRepository`;
- scan state и metadata — в `SqliteScanStateRepository`/
  `SqliteDocumentMetadataRepository`;
- `APIContext`/`get_context` вынесены в `dds_web/context.py`;
- настройки/экспорт имён вынесены в `dds_web/routers/system.py`;
- `SchemaState` вместо строковых состояний версии БД;
- проверка неизвестной схемы при наличии документов;
- проверка версии/индекса при старте;
- CLI импорта использует единый `TqrRegistryImporter`;
- TQR-связи после реестра обновляются targeted-refresh.

## Остаточные риски

1. Разделить `DocumentRelationService` на builder/query.
2. Вынести SQL relation-слоя в repository.
3. Разделить locator/importer TQR.
4. Убрать дублирование XLSX в `tools/analyze_tqr_registry.py`.
5. Уменьшить `dds_web/api.py` через routers по доменам.

## Проверки

```text
ruff ............ All checks passed
mypy ............ Success: no issues found in 116 source files
lint-imports .... 5 kept, 0 broken
unit ............ 567 passed
smoke ........... 19 passed
docs ............ Errors: 0
```
