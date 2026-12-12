# Архитектурные решения

Единый журнал решений DDS. Исторические отдельные ADR-файлы удалены;
здесь сохранены номер, решение и краткий смысл. Новые решения
добавляются в конец таблицы и не переиспользуют номера.

## Принципы

- решения фиксируют выбор и последствия, а не историю обсуждения;
- код и тесты — источник истины для реализации;
- изменение поведения синхронизируется с behavior contract;
- исключения import-linter — `architecture/exceptions.yaml`;
- устаревание символов — `architecture/DEPRECATIONS.yaml`.

## Реестр

| ADR | Решение | Статус | Кратко |
|---|---|---|---|
| 001 | ADR-001: Temporary stderr Lock | accepted | Применяется **Альтернатива 2**: модульная блокировка |
| 002 | ADR-002: Remove Service Locator | accepted | Применяется **Альтернатива 2**: FastAPI dependency-функции |
| 003 | ADR-003: Domain Text Normalization | accepted | Применяется **Альтернатива 2**: три подзадачи A, B, C. |
| 004 | ADR-004: ProcessTaskRunner | accepted | Применяется **Альтернатива 2**: `ProcessTaskRunner` с process-per-task |
| 005 | ADR-005: DocumentIndexPlan | accepted | Применяется **Альтернатива 2**: `DocumentIndexPlan` в domain, |
| 006 | ADR-006: Server-side Terms | accepted | Применяется **Альтернатива 2**: расширение ``PageHit.terms`` |
| 007 | ADR-007: Client cleanup | accepted | Применяется четыре подзадачи: |
| 008 | ADR-008: Read-side SQL Cleanup | accepted | Применяется **Альтернатива 2**: доменный Protocol |
| 009 | ADR-009: Scan Error Report | accepted | Вводится таблица `scan_errors` (миграция v7): |
| 010 | ADR-010: Page Text Table | accepted | 1. Миграция **v8** создаёт: |
| 011 | ADR-011: Scan Diagnostics & Metrics | accepted | Миграция **v9**: |
| 012 | ADR-012: Scan Metrics v2 | accepted | Миграция **v10** добавляет в `scan_metrics`: |
| 013 | ADR-013: Identifier Search | accepted | Добавлен отдельный слой идентификаторов (схема v11): |
| 014 | ADR-014: Render Cache and Rotation-Aware Highlight Coordinates | accepted | 1. LRU-кэш готовых PNG (`PageRenderCache`) с ключом |
| 015 | ADR-015: Семейства документов и связи AS/FD/TQR | accepted | Ввести: |
| 016 | ADR-016: DB maintenance boundary | accepted | Protocol `IDatabaseMaintenance` и `IDatabaseMaintenanceService` |
| 017 | ADR-017: Domain index write error | accepted | `IndexWriteError` объявлен в `domain/index_writer.py`. |
| 018 | ADR-018: External-content FTS5 и одна копия normal/original текста | accepted | Использовать external-content FTS5: |
| 019 | ADR-019: Серверные подсказки поиска | accepted | Добавить: |
| 020 | ADR-020: Материализованный словарь терминов подсказок | accepted | Схема v22: |
| 021 | ADR-021: Качество подсказок — популярность, профили, метрики | accepted | v23 добавляет популярность и контекстные термины; v24 — staging-таблицы |
| 022 | ADR-022: Метаданные DocCard для всех ревизий и backfill WBS | accepted | Importer: |
| 023 | ADR-023: Лемматизация терминов словаря подсказок | accepted | В инфраструктурном слое добавлен `TermNormalizer`: |
| 024 | ADR-024: Карточки тегов и индекс доказательств | accepted | Добавлены таблицы: |
| 025 | ADR-025: Теги в автодополнении поиска | accepted | `SqliteTagSuggestionRepository` читает `tag_entity` по префиксу; |
| 026 | ADR-026: Владелец и жизненный цикл сканирования | accepted | 1. `scan_state` — единственный авторитетный источник состояния. |
| 027 | ADR-027: Architecture guardrails and module budgets | accepted | 1. Application layer не содержит SQL-литералов (`SELECT`, `UPDATE`, |
| 028 | ADR-028: Транзакционный startup и владение процессами | accepted | 1. `ResourceStack` регистрирует каждый ресурс до использования; |
| 029 | ADR-029: Cancel contract и доставка scan-событий | accepted | 1. `cancel_scan()`: |
| 030 | ADR-030: Data performance guardrails | accepted | 1. FTS page query ограничивает candidate rows до GROUP BY |
| 031 | ADR-031: Reproducible release and legacy cleanup | accepted | 1. CI: checkout, coverage gate (line80/branch68), subprocess |
| 032 | ADR-032: Contentless FTS и doc-level поиск | accepted | 1. Schema v30: |
| 033 | ADR-033: Trigram FTS для substring-поиска тегов | accepted | Добавлена `tag_search_fts` (FTS5, `tokenize='trigram'`, |
| 034 | ADR-034: DWG extraction sidecar and content-addressed cache | accepted | 1. Rust crate `tools/dwg_extract` с `format_version=1`, |
| 035 | ADR-035: DWG effective text, correlation and FTS | accepted | 1. `format_version=2`, `extractor_version=2`. |
| 036 | ADR-036: Read-only Canvas2D DWG viewer over scene JSON | accepted | 1. Rust `--scene` выдаёт `SceneArtifact`: |
| 037 | ADR-037: Viewport scene queries and client-side LOD priorities | accepted | 1. `DwgSceneArtifact.filter_bbox(bbox, limit)`: |
| 038 | ADR-038: Merge effective DWG text into document search | accepted | 1. `PageHit`/API получают `source`, `layout`, `handle`. |
| 039 | ADR-039: Единый контракт «Редактируемый формат» | accepted | Панель называется **«Редактируемый формат»**. |
| 040 | ADR-040: Runtime paths and trusted read-only junctions | accepted | Абсолютные пути разрешены только внутри `rd_directory`; исключение — явный `DDS_RD_TRUSTED_PREFIXES` для read-only junction, с логом `path_trusted_junction`. |
| 041 | ADR-041: Cache, memory and preview error contract | accepted | Ограничить архивы/OOXML/cache по размеру, времени и памяти; preview ошибки классифицировать, а не отдавать 500. |

## Как добавить

1. Выбрать следующий номер.
2. Добавить строку в таблицу.
3. Если решение меняет слои/исключения — обновить
   `architecture/exceptions.yaml` и regenerate `.importlinter`.
4. Если меняет поведение — behavior contract + reproduction test.
