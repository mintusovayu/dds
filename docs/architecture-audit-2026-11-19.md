# Архитектурный аудит DDS — 2026-11-19

## Метод

Проверены:

- границы слоёв (`lint-imports`);
- типы (`mypy dds_core dds_web tools`);
- публичные контракты API;
- фоновые задачи и блокировки;
- SQLite/SQL-доступ;
- автоматическое обновление связей;
- тестовое покрытие новых сценариев.

## Вывод

Критических нарушений слоёв не найдено:

```
Contracts: 5 kept, 0 broken
mypy: no issues in 82 source files
```

Архитектура в целом соответствует:

- `dds_web → application → domain`;
- infrastructure реализует domain-протоколы;
- SQL не протекает в web/application, кроме существующих
  repository/DB-абстракций;
- composition root — `lifespan.py`.

## Подтверждённые замечания и исправления

### 1. Граница `ScanOrchestrator` → relation service была `Any`

**Проблема:** `document_relation_service: Any | None` отключал
проверку контракта; было неясно, какие методы обязательны.

**Исправление:** добавлен `IDocumentRelationService` в
`dds_core/domain/interfaces.py`; `ScanOrchestrator` типизирован
протоколом.

**Проверка:** `mypy` — OK.

### 2. `has_pending_documents()` мог блокировать event loop

**Проблема:** watcher вызывал метод прямо в event loop; на большой БД
это могло дать заметную паузу.

**Исправление:** проверка вынесена в `scan_executor` через
`loop.run_in_executor`.

### 3. Невалидные имена создавали вечный pending

**Проблема:** документы с неразбираемым именем никогда не получали
member-запись, поэтому `has_pending_documents()` всегда был `True`,
и watcher запускал бесполезный incremental каждые 15 секунд.

**Исправление:** pending считается только для имён, которые
`parse_document_name()` признаёт валидными.

**Тест:** `test_invalid_names_do_not_keep_watcher_pending`.

### 4. Конкурентная запись relation-слоя

**Проблема:** secondary scan и фоновый watcher могли одновременно
выполнять rebuild/incremental.

**Исправление:** `DocumentRelationService` сериализует
`rebuild()` и `refresh_incremental()` через `threading.Lock`.

### 5. API карточки возвращал неструктурированный `dict`

**Проблема:** контракт `/api/documents/{id}/card` не был описан
Pydantic-моделью; ошибки структуры обнаруживались только в UI.

**Исправление:** добавлены `DocumentCardResponse`, `CardFamily`,
`CardSheet`, `CardTqrLink`, `CardRelated`, `CardDiagnostics`;
ответ валидируется. Поле `as` сериализуется через alias и не
превращается в `as_`.

**Тест:** API-тест проверяет `family.as` и отсутствие `family.as_`.

### 6. Автоматическое обновление связей

**Проблема:** при незавершённой индексации карточки оставались
пустыми до полного secondary scan.

**Исправление:** watcher в `lifespan.py`, период
`RELATION_REFRESH_INTERVAL_SECONDS = 15`:

```
pending valid docs → refresh_incremental → family/AS/FD/TQR
```

Полный `rebuild()` остаётся после secondary scan и в CLI.

## Остаточные архитектурные ограничения

Это не баги, а осознанные границы текущей версии:

1. **Один uvicorn-процесс** — состояние scan/SSE/task в памяти.
2. **SQLite один writer** — relation rebuild сериализуется с записью
   скана.
3. **`document_relation_service.py` крупный** (600+ строк):
   в нём совмещены write-side rebuild и read-side get_card.
   Следующий логичный рефакторинг — разделить на
   `DocumentRelationBuilder` и `DocumentCardQuery`.
4. **XLSX reader дублируется** в `tools/import_tqr_registry.py` и
   `tools/analyze_tqr_registry.py`; это инструменты, не core,
   поэтому вынесено в технический долг.
5. **PDF fallback TQR** без `page_text` не реализован.
6. Открытая карточка не делает live-push; обновление данных
   происходит в БД, UI увидит его при следующем открытии.

## Тесты после аудита

- unit: 503 (parser, relations, incremental, watcher, API, TQR);
- smoke: 19 (карточка, метаданные, дата, прозрачный фон, поиск);
- `ruff`, `mypy`, `lint-imports`, docs consistency — без ошибок.

## Итог

Архитектура не требует переписывания. Исправлены реальные
weak spots: типизация границы, блокировка event loop, вечный pending,
конкурентная запись и контракт API. Оставшиеся ограничения
задокументированы и не маскируются.
