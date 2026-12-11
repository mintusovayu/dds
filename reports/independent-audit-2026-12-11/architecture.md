# Независимый аудит архитектуры и унификации DDS

**Дата:** 2026-12-11
**Аудитор:** независимый архитектурный ревизор (agent `arch-audit`)
**Рабочее дерево:** `/home/amin/workspace/dds`, ветка `agent/dwg-viewer-delivery-2026-12-05`, 412 изменённых/неотслеживаемых путей
**Python:** 3.14 (`.venv`), FastAPI, SQLite FTS5, vanilla JS
**Статус:** рабочее дерево авторитетно; ничего не модифицировалось, не коммитилось, сервер на :8790 не останавливался
**Ограничение метода:** timebox; выводы получены статическим анализом AST, `grep`, запуском архитектурных проверок и точечными runtime-пробами. Все утверждения ниже либо подтверждены командой, либо явно помечены как «не проверено исполнением».

---

## 0. Резюме

Архитектура DDS **в основном держит заявленные слои**: `lint-imports` проходит (5/5 контрактов, 304 файла, 774 зависимости), `tests/test_architecture_rules.py` — 14/14, в `application` нет импортов `infrastructure`, в `domain` нет кода верхних слоёв, в `dds_web` нет прямого SQL. Это не «декоративный» результат: нарушения действительно вычищены.

Однако **механизм guardrails имеет системные слепые зоны**, из-за которых зелёный прогон не означает соответствия документированным правилам:

| Что проверяется | Документировано | Фактически |
|---|---|---|
| Compatibility-wrappers | «не более 31» (`docs/architecture-rules.md:255`) | 36 шимов; счётчик теста видит 29 (`tests/test_architecture_rules.py:236-243`) |
| SQL в контрактах | «проверка рекурсивна» | `tools/check_no_sql_in_contracts.py` сканирует **1 файл** `domain/interfaces.py` |
| Docs ↔ config | «0 errors» в DoD | `tools/verify_docs_consistency.py` → exit 1 (2 errors), в pre-commit/CI не подключён |
| `dds_web → infrastructure` | «только lifespan/bootstrap» | контракта в `.importlinter` **нет**, держится только pytest-тестом |
| Бюджеты модулей | «бюджеты» | покрывают 29 файлов; 12+ модулей >500 LOC без бюджета |
| Архитектурная документация | `docs/architecture.md` | не знает про schema v36, native/editable view, `pdf_page_pipeline`, подпакеты `application/*` |

Дополнительно найдены **один подтверждённый production-баг** (следствие незавершённой унификации native/editable), **god-класс** `ScanOrchestrator`, **циклическая зависимость роутеров DWG** и **бизнес-логика/мутабельное состояние в router-слое**.

**P0 не обнаружено.** Наиболее серьёзные: P1 × 3, P2 × 12, P3 × 8.

---

## 1. Границы слоёв

### 1.1. Заявленная и фактическая модель

Заявлено (`AGENTS.md`, `docs/architecture-rules.md:17-49`):

```text
dds_web (presentation) → application → domain
                              ↑
                      infrastructure
```

Проверено командами:

| Проверка | Команда | Результат |
|---|---|---|
| `lint-imports` | `.venv/bin/lint-imports` | **5 kept, 0 broken** |
| domain → верхние слои | `grep -rn "dds_core.application\|dds_core.infrastructure\|dds_web" dds_core/domain` | 0 импортов; только упоминания в docstring |
| application → infrastructure | `grep -rn "dds_core.infrastructure\|sqlite3" dds_core/application` | **0** |
| web → infrastructure | `grep -rn "from dds_core.infrastructure"` в `dds_web` | 63 импорта, все в `bootstrap/*` + 1 отложенный в `bootstrap/supervisor_http.py:237,265` |
| routers → infrastructure | `tests/test_architecture_rules.py::test_routers_do_not_import_infrastructure` | 0 |
| SQL в `dds_web` | `grep -rnE "SELECT\|INSERT INTO\|UPDATE ... SET\|DELETE FROM"` | **0** |
| SQL в `domain` | тот же grep | 0 исполняемого; SQL только в docstring-примерах `domain/reference_repository.py:47-67` |

Вывод: **слои в коде соблюдены**. Проблема не в нарушениях, а в том, что часть правил не имеет автоматического контракта.

### 1.2. Слепые зоны границ

**(A) Нет контракта `dds_web → infrastructure`.** В `.importlinter` пять контрактов: `domain-isolation`, `application-isolation`, `infrastructure-isolation`, `subprocess-tasks-isolation`, `subprocess-tasks-shallow`. Контракта, запрещающего `dds_web` импортировать `dds_core.infrastructure`, нет — правило держится только на `tests/test_architecture_rules.py:71-94` (`_WEB_INFRA_ALLOWED`). Это pytest, а не import-linter, и его можно обойти/ослабить, не трогая `exceptions.yaml`.

**(B) `exceptions.yaml` содержит устаревшее утверждение.** В комментарии (`.importlinter` → `exceptions.yaml`, блок «Примечание (Фаза 6)») написано, что импорт `infrastructure → application` (`FTS5SearchBackend → snippet_terms_extractor`) «разрешён контрактом `infrastructure-isolation`». Контракт же этот импорт **запрещает**. Фактически импорта нет: `grep` по `dds_core/infrastructure` даёт только docstring-ссылки (`fts5/match_builder.py:7-8,116,121,354,398`, `fts5_search_backend.py:130,141`). Документация контракта вводит в заблуждение относительно действующего правила.

**(C) `IDatabase` протекает в application.** 7 application-модулей импортируют `domain.database.IDatabase`:

```
dds_core/application/dependency_checker.py
dds_core/application/module_lifecycle.py
dds_core/application/module_loader.py
dds_core/application/reference_data_initializer.py
dds_core/application/scan/scan_directory.py
dds_core/application/scan/scan_orchestrator.py
dds_core/application/scan/scan_pipeline.py
```

При этом `IDatabase` — это не репозиторий, а «сырой» адаптер с `execute/execute_write/ensure_table/get_pool_stats` (`dds_core/domain/database.py:36-349`). `ScanOrchestrator.get_pool_stats()` (`dds_core/application/scan/scan_orchestrator.py:1227`) вызывает `self._db.get_pool_stats()` — инфраструктурная метрика пула соединений протекла в application-слой через доменный протокол. Это не нарушает import-linter (тип доменный), но нарушает смысл правила «application зависит от Protocol-репозиториев, а не от БД».

**(D) Мёртвая зависимость.** `ScanPipeline.__init__` принимает `db: IDatabase` и сохраняет `self._db` (`dds_core/application/scan/scan_pipeline.py:378,471`), но **ни разу не использует** его (единственное вхождение `self._db` — строка 471). `ScanOrchestrator` передаёт `db=self._db` (`:687`). Лишняя зависимость расширяет конструктор и маскирует фактический контракт.

---

## 2. Интерфейсы, Protocol-размещение, DTO, нейминг

### 2.1. Размещение Protocol

Всего объявлений `class ...(Protocol)`: **58**.

| Слой | Кол-во | Комментарий |
|---|---|---|
| `dds_core/domain/` | 53 | каноническое место — соблюдено |
| `dds_core/application/scan/scan_pipeline_ports.py:8` | 1 | whitelisted: локальный порт пайплайна |
| `dds_core/infrastructure/archive_readers.py:39` | 1 | whitelisted: локальный порт reader-а |
| `dds_web/auth_service.py:29` | 1 | whitelisted: web-local контракт AuthService |
| `dds_web/context.py:50,508`, `dds_web/routers/system.py:280` | 3 | whitelisted: DI-контекст/локальные протоколы |

Whitelist (`tests/test_architecture_rules.py:247-254`) покрывает ровно эти 5 записей. Формально правило «Protocol вне domain — только через whitelist» соблюдено.

### 2.2. Дублирование импортных поверхностей контрактов

**(A) `dds_core/domain/interfaces.py` — 187-строчный re-export-агрегатор.** Файл почти целиком состоит из docstring и `from ... import ...  # noqa: F401`. Импортируется 21 разом (fan-in = 21), в том числе всеми `sqlite_*_repository.py`. То есть для одного и того же контракта есть два канонических пути: `dds_core.domain.repositories.IDocumentRepository` и `dds_core.domain.interfaces.IDocumentRepository`. Пример: `dds_core/infrastructure/sqlite_native_file_repository.py:6` использует агрегатор, а `dds_core/domain/repositories.py:9` — прямой модуль.

**(B) `dds_core/domain/maintenance.py:1-23` реэкспортирует editable-протоколы** (`INativeFileRepository`, `IEditableFileRepository`, `IDwgPdfLinkRepository`, `INativeFileService`) из `domain/editable_files.py`. В результате `dds_web/context.py:34-37` импортирует `IEditableFileRepository`/`INativeFileRepository` из `domain.maintenance`, хотя канонический дом — `domain.editable_files`. Это создаёт третий путь импорта для тех же контрактов.

**(C) Нейминг нарушен.** `dds_core/domain/reference_repository.py:29` объявляет `class ReferenceRepository(Protocol)` — без префикса `I`, вопреки таблице нейминга (`docs/architecture-rules.md:114`, `I*` — domain Protocol). Используется в `document_metadata_service.py:52`, `reference_data_service.py:62`.

### 2.3. Дублирование DTO

Точное совпадение тел (AST-нормализация) — 4 группы, 8 сайтов, 147 LOC:

| Домен | Web-схема | Проблема |
|---|---|---|
| `dds_core/domain/models.py:394 Document` | `dds_core/domain/models.py:418 DocumentInfo` | **два класса с идентичными 7 полями**; `DocumentInfo` документирован как «упрощённая версия Document», но она не упрощена |
| `dds_core/domain/models.py:1102 PageHighlight` | `dds_web/schemas/documents.py:289 HighlightBox` | одинаковые `x,y,w,h,term` |
| `dds_web/schemas/documents.py:20 CardEditable` | `dds_web/schemas/documents.py:343 EditableFileResponseItem` | **идентичные 12-полевые Pydantic-модели** в одном файле |
| `dds_core/domain/tags.py:88 TagSearchItem` | `dds_web/schemas/tags.py:60 TagSearchItemResponse` | идентичные 11 полей |

Дубли `CardEditable`/`EditableFileResponseItem` — самый дешёвый для устранения (один файл, один alias/наследование, ~30 минут).

### 2.4. Пересечение ролей repository/сервис

- `SqliteNativeFileRepository` и `SqliteEditableFileRepository` — два репозитория над одной сущностью; после v36 первый пишет во **view** второго (см. §3).
- `dds_web/auth.py` (672 LOC: FastAPI-зависимости, `LoginRequiredException`, извлечение токенов) и `dds_web/auth_service.py` (846 LOC: сервис, `AuthServiceProtocol`, mapping-адаптеры) — разумное разделение, но оба находятся в `dds_web`, и `AuthServiceProtocol` объявлен в web (whitelisted). Контракт аутентификации не является cross-layer, поэтому формально допустимо, но слой-домен для него отсутствует.

---

## 3. Унификация native/editable, schema v36, write-through

### 3.1. Что сделано (позитивно)

- `CURRENT_SCHEMA_VERSION = 36` (`dds_core/infrastructure/database.py:1055`).
- `document_editable_files` — канонический one-to-many источник (`:679-702`), с уникальными индексами `uq_document_editable_files_path` и частичным `uq_document_editable_files_primary` (`:703-711`).
- `document_native_files` в v36 — **updatable view** над `document_editable_files WHERE is_primary = 1` (`:762-768`).
- Write-through: `INSTEAD OF INSERT/UPDATE/DELETE` триггеры `trg_native_view_ai/au/ad` (`:770-810`) перенаправляют запись в `document_editable_files` с `role='primary_native'`.
- Миграция v36 (`:2005-2028`): drop старых AFTER-триггеров, backfill `native → editable` (`INSERT OR IGNORE`), замена таблицы на view.
- Покрытие: `tests/test_schema_v36_editable_sync.py` (миграция v35→v36 + write-through), `tests/test_native_editable_parity.py` (native и editable согласованы после rebuild).

Это корректная и протестированная унификация **записи**: единственный источник правды — `document_editable_files`.

### 3.2. Остаточные dual-source пути

**(A) Compatibility-view всё ещё читает production-код.** `document_native_files` используется как read-model в:
- `dds_core/infrastructure/sqlite_document_card_repository.py:165` (`native_for_docs`, карточка/поиск);
- `dds_core/infrastructure/sqlite_native_file_repository.py:16-43`;
- `dds_core/infrastructure/sqlite_index_writer.py:308` (`DELETE FROM document_native_files`);
- `dds_core/infrastructure/database_diagnostics.py:28,144-146` (диагностика).

ADR-039 прямо говорит: «Legacy `native_file_matcher` и `document_native_files` не должны использоваться новым кодом; их удаление — отдельный этап» (`docs/architecture-decisions/ADR-039-editable-format-contract.md:50-52`). Формально это разрешённый долг, но v36 **продлил** жизнь compatibility-view вместо её удаления: теперь каждый read идёт через view + фильтр `is_primary=1`, а `DELETE FROM document_native_files` в `remove_document` удаляет только primary-строку, тогда как не-primary editable-строки удаляются лишь каскадом `documents` (если включены FK).

**(B) Подтверждённый баг в `archive_for_doc`.**
`dds_core/infrastructure/sqlite_editable_file_repository.py:36-43`:

```python
def archive_for_doc(self, doc_id: str) -> tuple | None:
    rows = self._db.execute("SELECT file_path FROM document_editable_files ...")
    return NativeFileRecord(*rows[0]) if rows else None   # ← 1 колонка, 6 полей
```

`NativeFileRecord` требует 6 полей (`dds_core/domain/editable_files.py:8-17`). Runtime-проба:

```
CONFIRMED TypeError: NativeFileRecord.__new__() missing 5 required positional arguments:
'file_path', 'extension', 'file_size', 'match_kind', and 'confidence'
```

Вызывающий код — `dds_web/routers/document_preview.py:348-354` (endpoint `GET /documents/{doc_id}/editable/archive/tree`, затем `str(record[0])`). Любой документ, у которого primary native не является архивом, но есть архивная editable-копия, даёт **500**. Это прямое следствие незавершённой унификации: метод остался от старой 6-полевой модели, а SELECT сузили до 1 колонки.

**(C) `EditableFileService` обязательно требует legacy-репозиторий.** Конструктор `dds_core/application/documents/editable_file_service.py:32-52` принимает `native_repository: INativeFileRepository` **обязательным** параметром, хотя при наличии `editable_repository` пишет только в editable (`:104-109`, `:171-174`, `:246-249`). В production `components.py:320-326` всегда передаёт оба, поэтому ветка `native.replace_all(...)` — мёртвый код в production и живой только в тестах/fallback. Legacy-зависимость зафиксирована в контракте сервиса.

**(D) Legacy-терминология в канонических API-схемах.** ADR-039 объявляет `editable` каноническим термином, однако:
- `dds_web/schemas/documents.py:38-40,54-55,59-61,73-75,97-99` — поля `native_file_path/native_file_name/native_extension` в `DocumentResponse`, `CardDocument`, `SearchResult` и др.;
- `dds_web/schemas/search.py:38-39` — `native_file_name/native_extension`;
- `dds_web/routers/document_preview.py:171,210,411,482` — legacy `/native/*` endpoints (задокументированы как deprecated aliases, но остаются);
- `dds_web/document_paths.py` и роутеры продолжают использовать `resolve_native_file`.

То есть «единый контракт» достигнут на уровне записи и UI-текста, но **не на уровне публичных схем** — клиент по-прежнему видит `native_*`.

### 3.3. Оценка

Унификация native/editable — **не завершена**. Запись унифицирована (v36, view, триггеры, тесты), чтение и публичные контракты — нет. Это осознанный долг по ADR-039, но v36 создаёт иллюзию завершённости, а `archive_for_doc` показывает цену: остаточные legacy-методы ломаются молча, потому что их не покрывает ни один тест.

---

## 4. PDF page pipeline и дублирование рендера

### 4.1. Что унифицировано

`dds_web/pdf_page_pipeline.py` (111 LOC) — единая политика рендера: семафор (`RENDER_QUEUE_TIMEOUT_SECONDS`), memory guard (64 MiB), шифрование, кэш, timeout, socket-fallback. Вызывается из двух мест:

- `dds_web/routers/document_pages.py:356` (`render_document_page`, operation `render.page`);
- `dds_web/routers/document_preview.py:305` (`office.render`).

Это правильный шаг: сама логика рендера больше не дублируется.

### 4.2. Остаточное дублирование

**(A) Два независимых `_render`.** `dds_web/bootstrap/render_worker.py:87-93` повторяет `open_document → render_page → close` из `pdf_page_pipeline.py:61-67`, но:
- **не проверяет `is_encrypted`** — зашифрованный PDF в render-worker отдаёт `RuntimeError` вместо `PdfPageEncryptedError` (следовательно, вместо 422 клиент потенциально получит 500, если socket-путь не упадёт в fallback);
- использует `DiskRenderCache` (`:49`) с отдельным семафором (`:108`) и отдельной политикой TTL/байт, а не `PageRenderCache`;
- `pdf_page_pipeline` при ошибке socket-рендера **молча** ловит `Exception` и делает повторный рендер в процессе (`:97-101`) — двойная работа и маскировка ошибок worker-а.

**(B) Дублирование error-mapping в роутерах.** Блоки `except PdfPageQueueFullError / PdfPageEncryptedError / TimeoutError / MemoryLimitError / Exception` повторены:
- `dds_web/routers/document_pages.py:361-376`;
- `dds_web/routers/document_preview.py:309-320` (без `MemoryLimitError`).
Разное поведение для одного и того же исключения (в office-пути `MemoryLimitError` уйдёт в общий 500). ~12-15 строк дубля.

**(C) Word-index helper в presentation.** `dds_web/documents.py:31-66` открывает PyMuPDF-документ, строит word index и бросает `HTTPException` внутри `cache.get_or_build`-builder-а. Это прикладная логика в web-слое; принимает `ctx: Any` (слабый тип), что скрывает реальный контракт. ADR-039 фиксирует это как временное состояние, но архитектурно helper должен жить в application (например, `HighlightsService`/`WordIndexCache` уже существуют).

---

## 5. Composition roots и DI

### 5.1. Фактическая структура

- `dds_web/lifespan.py` (327 LOC, из них ~280 — исторический docstring) — тонкая обёртка: `startup_runtime` / `shutdown_runtime`.
- `dds_web/bootstrap/` — 29 модулей, 5 032 LOC.
- `dds_web/bootstrap/components.py:199-493` — `create_components`, **295 строк**, 21 инстанциация `*Repository(...)` и 8 `*Service(...)`.
- `dds_web/bootstrap/api_context_factory.py:147-224` — сборка `APIContext`.
- `dds_web/context.py` — `APIContext` с **50 параметрами** конструктора (`__init__`), 114 строк только на присваивания.
- Только DWG вынесен в feature-group: `dds_web/bootstrap/dwg.py` (`DwgComponents`, `create_dwg_components`, 253 LOC) — **правильный паттерн**, который не применён к остальным доменам.

### 5.2. Feature-grouped DI vs монолит

Положительно: **ни один router не использует `CtxDep` напрямую**. Все 18 роутеров объявляют узкие DTO через `*DepsDep`:

| DTO | Полей |
|---|---|
| `ReferenceDeps` | 2 |
| `AuthActionDeps` | 2 |
| `ModuleDeps` | 2 |
| `IndexDeps` | 5 |
| `PageDeps` | 5 |
| `SearchDeps` | 9 |
| `ScanDeps` | 15 |
| `DocumentDeps` | **24** |
| `SystemDeps` | **26** |

Проблема в том, что DTO — это **ручные копии** полей `APIContext`; каждая `get_*_deps()` вручную перечисляет поля (`context.py:408-520`). Добавление зависимости requires: поле в `APIContext.__init__`, присваивание, поле в DTO, копирование в getter, копирование в factory. Это 5 точек правки на одну зависимость и источник рассинхронизации (`office_pdf_service` уже передаётся как `object` и читается через `getattr`, `context.py:457`).

`SystemDeps` (26 полей) и `DocumentDeps` (24) — фактически второй монолит, просто dataclass.

### 5.3. Смешение ответственностей в composition root

`create_components` (помимо сборки) выполняет:
- schema preflight и миграции — `open_database` (`components.py:141-174`), включая `print`-диагностику;
- seed справочников и импорт TQR — `bootstrap_data` (`:177-217`);
- startup-reconciliation связей — `components.py:400-420` (try/except вокруг `document_relation_service.refresh_incremental()`);
- выбор DWG→PDF policy из env (`:311-319`).

Документированный порядок startup (`docs/architecture-rules.md:66-76`) этому соответствует, но правило «composition root не содержит бизнес-логики» нарушено: reconciliation и seeding — это прикладные сценарии, а `print` вместо логгера/событий — presentation-деталь в composition root.

### 5.4. `components_setup.py` — recovery-фолбэк

`dds_web/bootstrap/components_setup.py:26-57` при ошибке инициализации БД подменяет `config["dds"]["db_path"]` на recovery-путь и **повторно** вызывает `create_components`. Это означает, что частично созданные ресурсы первого вызова (адаптер, шина, пулы) не закрываются перед второй попыткой — утечка ресурсов при recovery-сценарии. Проверено чтением кода; runtime-подтверждение не выполнялось.

---

## 6. Крупные модули, связность, циклы, SQL

### 6.1. Крупнейшие модули (фактические)

| LOC | Модуль | Замечание |
|---:|---|---|
| 2206 | `dds_core/infrastructure/database.py` | 4 класса, **87 top-level SQL-констант**, 36 inline-миграций; бюджет = 2206 (заморожен на текущем размере) |
| 1238 | `dds_core/application/scan/scan_orchestrator.py` | **1 класс, 31 метод**, 15+ ответственностей |
| 1135 | `dds_core/domain/models.py` | 25 классов |
| 1064 | `dds_core/infrastructure/sqlite_tag_repository.py` | бюджет = 1064 |
| 1001 | `dds_core/domain/events.py` | 31 класс, 27 функций |
| 939 | `dds_core/domain/config.py` | 0 классов, 0 функций — модуль констант |
| 899 | `dds_core/domain/dwg_scene.py` | 22 класса |
| 846 | `dds_web/auth_service.py` | |
| 844 | `dds_web/routers/scan.py` | 9 endpoints + логика |
| 842 | `dds_core/application/scan/scan_pipeline.py` | |
| 825 | `dds_core/infrastructure/process_task_runner.py` | **без бюджета** |
| 817 | `dds_core/infrastructure/sqlite_adapter.py` | **без бюджета** |
| 805 | `dds_web/pages.py` | **без бюджета**; inline HTML-строки 3.8 KB и 4.5 KB |
| 804 | `dds_core/infrastructure/fts5_search_backend.py` | **без бюджета** |
| 804 | `dds_core/application/module_loader.py` | **без бюджета**; legacy SQL allowlist |
| 756 | `dds_core/infrastructure/pymupdf_text_extractor.py` | **без бюджета** |
| 732 | `dds_core/application/documents/office_preview_service.py` | **без бюджета** |
| 692 | `dds_core/application/module_lifecycle.py` | **без бюджета** |
| 675 | `dds_core/application/search/engine.py` | **без бюджета** |
| 672 | `dds_web/auth.py` | **без бюджета** |
| 575 | `dds_web/auto_login.py` | **без бюджета** |
| 531 | `dds_web/bootstrap/components.py` | **без бюджета** |
| 520 | `dds_web/context.py` | **без бюджета** |

### 6.2. God-класс `ScanOrchestrator`

`dds_core/application/scan/scan_orchestrator.py` — 1 класс, 31 метод. Методы покрывают: primary scan, heartbeat, удаление отсутствующих документов, перестройку identifier index, публикацию событий, tag index, suggestion terms, secondary scan, metadata refresh, cancel, статус, stale-reset, drain, index status, scan records, pool stats, remove document. Это как минимум 6 разных ответственностей (orchestration, lease/heartbeat, index rebuild, secondary coordination, status read-model, admin/deletion). Бюджет поднят до 1300 (`tests/test_architecture_rules.py:214`), т.е. guardrail разрешает дальнейший рост.

### 6.3. Циклические и отложенные импорты

Найдено **22** отложенных импорта (внутри функций / `importlib`). Ключевые, вызванные циклами:

- `dds_web/http_observability.py:156-157` → `dds_web.auth`, `dds_web.auto_login` (auth/auto_login импортируют observability-типы на уровне модуля);
- **цикл роутеров DWG**: `dds_web/routers/dwg.py:284` импортирует `dwg_assets.router` внизу файла (`# noqa: E402`), а `dds_web/routers/dwg_assets.py:13-21` импортирует **приватные** хелперы `_asset_service`, `_executor`, `_extract_layout`, `_resolve_asset_path`, `_resolve_underlay_path`, `_service`, `_with_dwg_slot` из `dwg.py`;
- **второй цикл DWG**: `dds_web/routers/dwg.py:289-297` импортирует `dwg_scene` (функции + router) внизу, а `dds_web/routers/dwg_scene.py:19-20` импортирует из `dwg.py`;
- `dds_web/bootstrap/scan_worker.py:50,79,84`, `startup.py:292`, `supervisor.py:283,308`, `config_contract.py:238,247,282` — отложенные импорты внутри bootstrap;
- `dds_core/infrastructure/database_recovery.py:127,176,209`, `connection_pool.py:138` — инфраструктурные циклы, локализованные и приемлемые.

Импорт приватных символов между роутерами — самостоятельный дефект: `_`-функции не являются контрактом, но на них завязан `dwg_assets.py`.

### 6.4. Мутабельное состояние в router-слое

`dds_web/routers/dwg.py:36-48` держит **три модульных кэша** с `threading.Lock`:

```python
_MESH_CACHE: OrderedDict[...] = OrderedDict()      # entries+bytes cap
_PAYLOAD_CACHE: OrderedDict[...] = OrderedDict()   # entries+bytes cap
_META_CACHE: OrderedDict[str, dict] = OrderedDict()# только entries cap
```

Это:
- нарушает правило «routers не содержат бизнес-логику» (`docs/architecture-rules.md:91-95`): LRU-политика, byte-budget и TTL — прикладная/инфраструктурная ответственность;
- нарушает правило 21 «in-memory cache MUST have both an entry cap and a byte cap» (`docs/architecture-rules.md:462-464`): у `_META_CACHE` есть только `_META_MAX_ENTRIES` (`:48`), byte-cap отсутствует;
- создаёт глобальное состояние, не очищаемое при shutdown и не изолируемое в тестах (в отличие от `CacheBudget`/`PageRenderCache` из DI);
- `_META_CACHE` и `_META_LOCK` **вообще не используются** — мёртвые глобалы.

### 6.5. SQL вне репозиториев

Нарушений нет, но долг зафиксирован:

- application: `module_loader.py`, `module_lifecycle.py`, `reference_data_initializer.py`, `scan/scan_directory.py` (allowlist `tests/test_architecture_rules.py:18-25`).
- `module_loader.py:674` содержит динамический `DROP TABLE IF EXISTS "{table_name}"` и `:746` исполняет миграции модулей — это фактически schema-management в application.
- domain: SQL отсутствует; `reference_repository.py:47-67` — только docstring-пример.
- web: SQL отсутствует.

---

## 7. Бюджеты, wrappers, whitelists, blind spots import-linter

### 7.1. Wrapper-бюджет: ложнозелёный

Правило: «Compatibility-wrapper-ы: не более 31; production не импортирует их» (`docs/architecture-rules.md:255`).
Тест (`tests/test_architecture_rules.py:236-243`) ищет только `'"""Compatibility wrapper'` / `"Compatibility wrapper for"` в первых 200 символах.

Фактически существует **36 шимов**:

| Тип | Кол-во | Пример |
|---|---:|---|
| `"""Compatibility wrapper for ...` | 29 | `dds_core/application/scan_orchestrator.py`, `.../search_engine.py` |
| `"""Compatibility re-export; implementation lives in domain...` | **5** | `application/query_tokenizer.py`, `snippet_builder.py`, `search_cursor.py`, `file_name_parser.py`, `identifier_extraction.py` |
| `"""Deprecated compatibility import ...` | **2** | `application/native_file_service.py`, `native_preview_service.py` |
| Итого | **36** | бюджет 31 → **превышен на 5**, тест видит 29 |

Кроме того, **production импортирует шим**: `dds_web/routers/search.py:8` → `from dds_core.application.search_cursor import encode_cursor` (канонический путь — `dds_core.domain.search_cursor`). Это прямое нарушение правила «production не импортирует compatibility wrappers», не пойманное тестом, потому что `search_cursor.py` не распознан как wrapper.

Тесты и `tools/` массово используют старые пути (≈30 импортов в 25 файлах): `tests/test_search_engine_identifier.py:7`, `tests/test_scan_orchestrator_helpers.py:11`, `tests/test_dwg_scene.py:12`, `tools/search_quality_eval.py:45` и др. Это блокирует удаление шимов: удаление требует миграции тестов.

### 7.2. Бюджеты модулей: охват

Бюджеты (`tests/test_architecture_rules.py:196-231`) покрывают 29 файлов. **Не покрыты** (и это ровно те модули, что уже >500 LOC): `pages.py` 805, `process_task_runner.py` 825, `sqlite_adapter.py` 817, `fts5_search_backend.py` 804, `module_loader.py` 804, `pymupdf_text_extractor.py` 756, `office_preview_service.py` 732, `module_lifecycle.py` 692, `search/engine.py` 675, `auth.py` 672, `auto_login.py` 575, `components.py` 531, `context.py` 520, `dwg_scene.py` 899, `domain/documents.py` 636, `indexer.py` 556, `progress_tracker.py` 551, `sqlite_tag_repository` уже покрыт и т.д.

Бюджет `database.py = 2206` равен текущему размеру — это не бюджет, а «заморозка». Аналогично `models.py = 1135`, `events.py = 1001`, `config.py = 939`, `sqlite_tag_repository.py = 1064`, `auth_service.py = 846`.

### 7.3. Protocol-whitelist

Whitelist (`tests/test_architecture_rules.py:247-254`) — 5 записей, все существуют в коде, «мёртвых» записей нет. Это одна из немногих проверок без слепых зон. Однако whitelist не требует rationale в самом тесте (только комментарий в коде), что расходится с правилом «явный whitelist с обоснованием».

### 7.4. `check_no_sql_in_contracts.py`

`tools/check_no_sql_in_contracts.py` (451 LOC) в текущем виде сканирует **один файл**:

```
Files scanned: 1
  - dds_core/domain/interfaces.py
Findings: 0
```

При этом контракты SQL-доступа живут в `domain/repositories.py` (537 LOC), `domain/search.py`, `domain/reference_repository.py`, `domain/scanning.py`, `domain/documents.py`. Инструмент фактически проверяет re-export-агрегатор, а не контракты. ADR-008-инвариант «в контрактах нет SQL» не защищён.

### 7.5. Docs-consistency

`tools/verify_docs_consistency.py` → **exit 1**:

```
ERROR: OPERATION_TIMEOUTS: ключ 'office.convert' есть в config, но не документирован в docs.
ERROR: OPERATION_TIMEOUTS: ключ 'office.render' есть в config, но не документирован в docs.
FAILED: обнаружены расхождения между docs и config.
```

Инструмент **не подключён** ни к `.pre-commit-config.yaml` (хуки: generate-importlinter-config, import-linter, check-no-sql-in-contracts, check-import-linter-exceptions, check-module-compatibility, check-deprecations), ни к CI. Пункт DoD «docs consistency — 0 errors» (`docs/architecture-rules.md:276`) сейчас не выполняется и не проверяется.

### 7.6. `dynamic type / getattr / type-ignore` бюджет

Тест (`tests/test_architecture_rules.py:292-309`) фиксирует потолки: `Any ≤ 441`, `getattr ≤ 203`, `type: ignore ≤ 11`. Потолки — это baseline, а не цель; они разрешают дальнейшее накопление. Проверка проходит, но `APIContext.office_pdf_service: object`, `ctx: Any` в `dds_web/documents.py:31` и `getattr(deps, ...)` в роутерах показывают, что долг реально используется как механизм обхода типов.

---

## 8. Документация против кода

### 8.1. `docs/architecture.md` (87 KB) — устарел

Ключевые расхождения:

| Утверждение в документе | Код |
|---|---|
| Структура `application/`: `scan_orchestrator.py`, `scan_pipeline.py`, `search_engine.py`, `snippet_builder.py`, `metadata_filter_query_builder.py` (`docs/architecture.md:347-368`) | эти файлы либо шимы, либо **отсутствуют**: `metadata_filter_query_builder.py` нет; канон — `application/scan/*`, `application/search/*`, `domain/snippet_builder.py` |
| `routers/`: 8 модулей (`:402-413`) | **15** router-модулей подключено в `dds_web/api.py:50-62` |
| `infrastructure/`: ~12 модулей (`:370-386`) | 60+ модулей |
| Схема БД: только до v30 (`:625,649`) | `CURRENT_SCHEMA_VERSION = 36` (`database.py:1055`) |
| Нет упоминаний | 0 hits для `v36`, `native view`, `document_native_files`, `editable_files`, `pdf_page_pipeline`, `write-through` |
| `APIContext` | 2 упоминания, без описания 50-параметрического конструктора |

### 8.2. `docs/architecture-rules.md` — частично устарел

- §3: «Текущие routers: system, modules, search, reference, auth, index, documents, scan» (`:98-103`) — неполный список.
- §10: список бюджетов не совпадает с тестом (в тесте больше записей: `scan_orchestrator`, `scan_status_service`, `event_bus`, `logging_subscriber`, `startup`, `shutdown`, `scan_worker`, `security`, `scan.py`).
- §10: «production не импортирует их» — нарушено (`routers/search.py:8`).
- §10: «бюджеты» — 12+ крупных модулей без бюджета.
- §8/§10: `check_no_sql_in_contracts` назван проверкой контрактов, но проверяет 1 файл.

### 8.3. ADR-журнал

- ADR-039 (`editable-format-contract`) подробно и в основном **соответствует** коду: маршруты, re-export, переносы, v36-предыстория. Но его пункт «`document_native_files` не должен использоваться новым кодом» фактически нарушен в v36 (view читается `sqlite_document_card_repository` и `sqlite_index_writer`).
- **ADR-040 отсутствует в индексе** `docs/architecture-decisions/README.md`: после ADR-039 сразу ADR-041 (`README.md:384-386`), хотя файл `ADR-040-runtime-path-trusted-junctions.md` существует. Нарушено правило «обновить индекс» (`AGENTS.md`, раздел ADR).
- `docs/architecture.md` не ссылается на ADR-039/040/041 в разделах о native/editable и composition root.

---

## 9. Положительные результаты (что реально сделано хорошо)

1. Направление зависимостей соблюдено: 0 `application → infrastructure`, 0 `domain → верхние слои`, 0 SQL в web/domain/application-вне-allowlist.
2. `lint-imports`: 5/5 контрактов, 304 файла, 774 зависимости.
3. `tests/test_architecture_rules.py`: 14/14.
4. `tests/test_schema_v36_editable_sync.py` и `tests/test_native_editable_parity.py` реально проверяют миграцию и write-through.
5. Все роутеры используют узкие `*Deps`-DTO, а не `APIContext` напрямую — DI-фасад сделан.
6. `bootstrap/dwg.py` — образцовый feature-group composition root.
7. `pdf_page_pipeline.py` убрал дублирование основной логики рендера.
8. `domain/interfaces.py` сохраняет обратную совместимость без нарушения слоёв.
9. `tools/generate_importlinter_config.py` + `--check` + `check_import_linter_exceptions.py` — хороший механизм lifecycle для исключений (лучше, чем ручной `.importlinter`).
10. `docs/DEPRECATIONS.yaml` + `check_deprecations.py` — рабочий журнал удалений (3 записи, phase 8).

---

## 10. Verification commands

Все команды выполнены из `/home/amin/workspace/dds`; production-код не изменялся.

```sh
# 1. Слои и контракты
.venv/bin/lint-imports
.venv/bin/pytest tests/test_architecture_rules.py -q

# 2. Направление зависимостей (ожидается 0 для первых двух)
grep -rn "dds_core.infrastructure\|sqlite3" dds_core/application --include='*.py'
grep -rn "dds_core.application\|dds_core.infrastructure\|dds_web" dds_core/domain --include='*.py'
grep -rn "from dds_core.infrastructure" dds_web --include='*.py'

# 3. SQL
grep -rnE "SELECT |INSERT INTO|UPDATE [a-z_]+ SET|DELETE FROM|CREATE (TABLE|INDEX|VIRTUAL)" \
  --include='*.py' dds_web dds_core/domain
grep -rn "\.execute_write\b\|\.execute_write_many\|\.execute(" dds_core/application --include='*.py'
.venv/bin/python tools/check_no_sql_in_contracts.py

# 4. Wrappers: бюджет (тест видит 29, фактически 36)
.venv/bin/python - <<'PY'
import pathlib
n=0
for p in pathlib.Path("dds_core").rglob("*.py"):
    if "__pycache__" in p.parts: continue
    t=p.read_text(encoding="utf-8")
    if (t.startswith('"""Compatibility wrapper') or "Compatibility wrapper for" in t[:200]
        or "Compatibility re-export" in t[:200] or "Deprecated compatibility import" in t[:200]):
        n+=1; print(p)
print("actual shims:", n)
PY

# 5. Docs vs code
.venv/bin/python tools/verify_docs_consistency.py; echo "exit=$?"
grep -rn "ADR-040" docs/architecture-decisions/README.md

# 6. Schema v36 / native-editable
grep -n "CURRENT_SCHEMA_VERSION" dds_core/infrastructure/database.py
grep -n "CREATE VIEW IF NOT EXISTS document_native_files\|INSTEAD OF INSERT ON document_native_files" \
  dds_core/infrastructure/database.py
.venv/bin/pytest tests/test_schema_v36_editable_sync.py tests/test_native_editable_parity.py -q

# 7. Подтверждение бага archive_for_doc (статически + runtime)
sed -n '30,45p' dds_core/infrastructure/sqlite_editable_file_repository.py
.venv/bin/python -c "from dds_core.domain.editable_files import NativeFileRecord as N; N(*('only_path',))"

# 8. Крупные модули и бюджеты
find dds_core dds_web tools -name '*.py' -not -path '*__pycache__*' | xargs wc -l | sort -rn | head -40
grep -n "test_module_size_budgets_do_not_grow" -A40 tests/test_architecture_rules.py

# 9. Циклы/отложенные импорты
grep -rn "noqa: E402\|    from \.\|    from dds_" dds_web/routers dds_web/bootstrap --include='*.py'

# 10. Composition root / DI
grep -c "def __init__" dds_web/context.py
.venv/bin/python - <<'PY'
import ast,pathlib
t=ast.parse(pathlib.Path("dds_web/context.py").read_text())
for n in ast.walk(t):
    if isinstance(n,ast.ClassDef) and n.name=="APIContext":
        i=[x for x in n.body if isinstance(x,ast.FunctionDef) and x.name=="__init__"][0]
        print("APIContext params:",len(i.args.args)+len(i.args.kwonlyargs))
PY
```

---

## 11. Приоритизированная таблица ремедиации

Легенда: **P0** — немедленно (данные/безопасность/сломанный контракт); **P1** — следующий цикл; **P2** — квартал/плановый рефакторинг; **P3** — локальная уборка.

| # | Приоритет | Проблема | Доказательство | Оценка работ | Целевое состояние |
|---|---|---|---|---|---|
| 1 | **P1** | `archive_for_doc` падает `TypeError` на `/editable/archive/tree` | `dds_core/infrastructure/sqlite_editable_file_repository.py:36-43`; `dds_web/routers/document_preview.py:348-354`; runtime-проба `TypeError` | 0.5 дня (фикс + тест) | Метод возвращает `str`/`NativeFileRecord` корректно; тест на архивный endpoint |
| 2 | **P1** | `ScanOrchestrator` — god-класс: 1238 LOC, 31 метод, 6+ ответственностей | `dds_core/application/scan/scan_orchestrator.py:373-1238`; бюджет 1300 в `tests/test_architecture_rules.py:214` | 3–5 дней | Выделить `ScanLifecycle`, `SecondaryCoordinator`, `IndexMaintenance`, `ScanStatusReader`; оркестратор ≤ 400 LOC |
| 3 | **P1** | Циклические импорты роутеров DWG + приватные символы между роутерами | `dds_web/routers/dwg.py:284,289-297`; `dds_web/routers/dwg_assets.py:13-21`; `dds_web/routers/dwg_scene.py:19-20` | 1–2 дня | Вынести общие хелперы в `dds_web/routers/_dwg_common.py` или application-сервис; один направленный граф без `# noqa: E402` |
| 4 | **P1** | Бизнес-логика и мутабельные кэши в router-слое | `dds_web/routers/dwg.py:36-48`; `_META_CACHE` без byte-cap и не используется | 1 день | Кэши — в application/infrastructure с `CacheBudget`; роутер только HTTP + вызов сервиса |
| 5 | **P2** | Wrapper-бюджет ложнозелёный: 36 шимов при бюджете 31; production импортирует шим | `docs/architecture-rules.md:255`; `tests/test_architecture_rules.py:236-243`; `dds_web/routers/search.py:8`; `application/{query_tokenizer,snippet_builder,search_cursor,file_name_parser,identifier_extraction}.py`; `application/native_file_service.py`, `native_preview_service.py` | 1 день (учёт) + 1–2 дня (миграция импортов) | Единый детектор шимов (по AST: модуль = star-import + docstring); бюджет 31 сохранён; production на канонических путях |
| 6 | **P2** | `check_no_sql_in_contracts.py` сканирует 1 файл | вывод инструмента `Files scanned: 1 - dds_core/domain/interfaces.py` | 0.5 дня | Рекурсивный обход всех `dds_core/domain/*.py`, исключая docstring-примеры |
| 7 | **P2** | Docs-consistency падает, но не в CI/pre-commit | `tools/verify_docs_consistency.py` exit 1; `.pre-commit-config.yaml` без хука | 0.5 дня | Хук в `.pre-commit-config.yaml` + CI; 0 ошибок |
| 8 | **P2** | `docs/architecture.md` устарел (v30, 8 routers, удалённые модули, нет v36) | `docs/architecture.md:347-413,625,649`; 0 hits `v36/native view/pdf_page_pipeline` | 1–2 дня | Обновить структуру, схему v36, native/editable, pipeline, composition root; ссылки на ADR-039/040/041 |
| 9 | **P2** | `APIContext` — 50-параметрический god-object; ручные DTO-копии | `dds_web/context.py:57-170`; `get_*_deps` `:327-520`; `SystemDeps` 26, `DocumentDeps` 24 | 3–4 дня | Feature-grouped context-модули (по образцу `bootstrap/dwg.py`) или `dataclasses.asdict`-фабрика; ≤ 20 полей на группу |
| 10 | **P2** | `create_components` — 295-строчный монолит, смешивает миграции/seed/reconciliation | `dds_web/bootstrap/components.py:199-493`; `open_database:141`, `bootstrap_data:177` | 2–3 дня | Разбить на `build_*_components()`; startup-эффекты — в `bootstrap/startup.py`; `print` → логгер/события |
| 11 | **P2** | `database.py` — 2206 LOC, 87 констант, 36 inline-миграций | `dds_core/infrastructure/database.py`; бюджет = текущему размеру | 3–5 дней | Вынести миграции в `database_migrations.py`; бюджет ≤ 1200 |
| 12 | **P2** | Legacy `native_*` в публичных схемах и `/native/*` API при каноническом `editable` | `dds_web/schemas/documents.py:38-99`; `dds_web/schemas/search.py:38-39`; `dds_web/routers/document_preview.py:171,210,411,482` | 2–3 дня | `editable_*` в схемах + aliases только на чтение; удалить `/native/*` после миграции клиента |
| 13 | **P2** | Дубли DTO (`Document`/`DocumentInfo`, `CardEditable`/`EditableFileResponseItem`, `HighlightBox`/`PageHighlight`, `TagSearchItem`/`TagSearchItemResponse`) | `dds_core/domain/models.py:394,418,1102`; `dds_web/schemas/documents.py:20,289,343`; `dds_web/schemas/tags.py:60` | 1–2 дня | Один источник true на домен; web-схемы — alias/`from_attributes` |
| 14 | **P2** | Два пути рендера с разной политикой (worker без `is_encrypted`, отдельный DiskCache) | `dds_web/bootstrap/render_worker.py:49,87-93`; `dds_web/pdf_page_pipeline.py:61-67,97-101` | 1–2 дня | Один `_render`-полиси (application/infrastructure), worker использует его же; тест на encrypted через socket |
| 15 | **P2** | 12+ крупных модулей без бюджета; бюджеты-«заморозки» | `tests/test_architecture_rules.py:196-231`; `pages.py` 805, `process_task_runner.py` 825 и др. | 0.5 дня (бюджеты) + план рефакторинга | Глобальный порог (напр. 500 LOC) + явные исключения с rationale |
| 16 | **P2** | Нет import-linter контракта `dds_web → infrastructure`; `exceptions.yaml` вводит в заблуждение | `.importlinter` (5 контрактов); `exceptions.yaml` «Примечание (Фаза 6)»; `tests/test_architecture_rules.py:71-94` | 0.5 дня | Контракт `dds_web` forbidden `dds_core.infrastructure` с ignore для `lifespan.py`/`bootstrap/*`; исправить комментарий |
| 17 | **P2** | ADR-040 отсутствует в индексе ADR | `docs/architecture-decisions/README.md:384-386`; файл `ADR-040-runtime-path-trusted-junctions.md` | 15 минут | Добавить строку в индекс |
| 18 | **P3** | Дублирование error-mapping рендера | `dds_web/routers/document_pages.py:361-376`; `dds_web/routers/document_preview.py:309-320` | 0.5 дня | Хелпер `map_render_exception()` |
| 19 | **P3** | `ReferenceRepository` без `I`-префикса; агрегатор `interfaces.py` (21 fan-in) | `dds_core/domain/reference_repository.py:29`; `dds_core/domain/interfaces.py` | 0.5–1 день | `IReferenceRepository`; миграция импортов на канонические модули |
| 20 | **P3** | Мёртвые `_META_CACHE`/`_META_LOCK` | `dds_web/routers/dwg.py:46-48` | 15 минут | Удалить |
| 21 | **P3** | `ScanPipeline` хранит неиспользуемый `_db`; `get_pool_stats` в application | `dds_core/application/scan/scan_pipeline.py:378,471`; `scan_orchestrator.py:1227`; `domain/database.py:324` | 0.5 дня | Убрать параметр; pool-stats — через отдельный diagnostics-порт |
| 22 | **P3** | `components_setup` recovery не закрывает ресурсы первого вызова | `dds_web/bootstrap/components_setup.py:26-57` | 1 день | ResourceStack-rollback перед retry; тест на recovery |
| 23 | **P3** | `dds_web/documents.py` — word-index в presentation, `ctx: Any` | `dds_web/documents.py:31-66` | 1 день | Перенести в application (`HighlightsService`/`WordIndexCache`); типизировать контракт |
| 24 | **P3** | Устаревшие/противоречивые комментарии в `exceptions.yaml` и `docs/architecture-rules.md` §3/§10 | `.importlinter`; `docs/architecture-rules.md:98-103` | 0.5 дня | Синхронизировать с кодом и тестом |

---

## 12. Идеальное целевое состояние (to-be)

1. **Слои:** `dds_web → application → domain`; `infrastructure` реализует доменные порты; composition root — только `dds_web/lifespan.py` и `dds_web/bootstrap/*`. Добавить import-linter контракт `dds_web → infrastructure` (с ignore для composition root), чтобы правило не зависело от pytest.
2. **Контракты:** один канонический модуль на домен; `domain/interfaces.py` — удалить после миграции 21 импорта; `I*`-нейминг без исключений; `ReferenceRepository → IReferenceRepository`.
3. **Native/editable:** единственный источник — `document_editable_files`; `document_native_files`-view удалить после перевода `sqlite_document_card_repository`/`sqlite_index_writer` на editable-репозиторий; публичные схемы — только `editable_*`; `archive_for_doc` возвращает типизированный `str`.
4. **Рендер:** один `render_page_png`-полиси (кэш, семафор, шифрование, timeout), используемый и in-process, и render-worker; error-mapping — один хелпер.
5. **DI:** feature-grouped контексты (`DocumentContext`, `ScanContext`, `DwgContext`, `SearchContext`, `SystemContext`), собираемые отдельными `bootstrap/*`-фабриками; `APIContext` исчезает или становится суммой групп; DTO не дублируют поля вручную.
6. **Состояние:** никаких модульных мутабельных кэшей в `dds_web`; кэши — `CacheBudget`-совместимые объекты из DI, с entry+byte cap и `clear()`.
7. **Guardrails:** бюджеты с глобальным порогом и явными исключениями; единый AST-детектор шимов; `check_no_sql_in_contracts` — рекурсивный; docs-consistency — в pre-commit и CI; `mypy`/`ruff`/`import-linter` — блокирующие.
8. **Документация:** `docs/architecture.md` описывает v36, native/editable, `pdf_page_pipeline`, composition root, подпакеты `application/*`; ADR-индекс полон; `exceptions.yaml` не противоречит контрактам.

---

## Приложение A. Ключевые метрики

| Метрика | Значение |
|---|---|
| Python-файлов (`dds_core`/`dds_web`/`tools`) | 216 / 83 / 116 |
| LOC (`dds_core`+`dds_web`+`tools`) | 80 720 |
| import-linter | 5/5 kept, 304 файла, 774 зависимости |
| `test_architecture_rules.py` | 14/14 passed |
| Protocol-объявлений | 58 (53 domain, 5 whitelisted) |
| Compatibility-шимов | 36 (тест видит 29; бюджет 31) |
| `APIContext` параметров | 50 |
| `create_components` | 295 строк, 21 repository + 8 service |
| `CURRENT_SCHEMA_VERSION` | 36 |
| `document_native_files` | updatable view (v36) + 3 INSTEAD OF триггера |
| Отложенных импортов | 22 |
| Дублирующихся AST-тел | 4 группы / 8 сайтов / 147 LOC |
| Модулей > 500 LOC | 23 |
| Модулей > 500 LOC без бюджета | 13 |
| `verify_docs_consistency.py` | exit 1 (2 errors) |

## Приложение B. Что не проверено исполнением

- `components_setup.py` recovery-утечка — вывод из чтения кода, runtime-сценарий не воспроизводился.
- Поведение `/editable/archive/tree` на реальной БД — подтверждён только `TypeError` конструктора; endpoint целиком не вызывался (чтобы не трогать рабочую БД).
- Влияние `DELETE FROM document_native_files` при выключенных FK — не проверялось; зависит от `PRAGMA foreign_keys` в `connection_factory`.
- Полный `pytest tests` не запускался (timebox; не требуется для архитектурных выводов).
