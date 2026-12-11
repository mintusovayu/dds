# DDS — независимый аудит чистоты кода и производительности

- Дата: 2026-12-11
- Ревизия: рабочее дерево (`bd85215` + 414 незакоммиченных изменений), аудит read-only
- Объект: `dds_core/`, `dds_web/`, `tools/`, `run.py`, `utils/`, статика `dds_web/static/`
- Ограничения сессии: production-БД ~1.3 ГБ в workspace отсутствует (в `config.json` путь
  `dds_base/dds_database.db`, файла нет). Планы запросов сняты на
  `testdata/sample300-run/dds-sample300.db` (284 документа, 5 189 страниц).
  Полный прогон `pytest`/`mypy` не выполнялся (timebox); `ruff` запускался.
- Код не изменялся, коммитов нет, сервер на :8790 не трогался. Временный каталог
  `.audit-scratch/` удалён после сбора метрик.

---

## 1. Методика

| Инструмент | Что считалось |
|---|---|
| `ast` (Python 3.14) | 417 production-модулей, 2 275 функций, 469 классов: LOC, цикломатика (ветвления + boolean-операторы), глубина вложенности, число параметров, обработчики исключений |
| ripgrep | TODO/FIXME, `print(`, `except`, `noqa`, `type: ignore`, `pragma: no cover`, `import *`, `fetch(`, `setInterval` |
| vulture 2.16 | неиспользуемые private/public символы (confidence 60/80) |
| ruff 0.16.8 | `ruff check dds_core dds_web tools run.py` → exit 0 |
| sqlite3 `EXPLAIN QUERY PLAN` | планы сортировок и `LIKE` на sample-БД |
| ручная трассировка | горячие пути: поиск, рендер страниц, Office-конвертация, карточка документа, SSE |

Метрики производственного кода (тесты исключены): `dds_core` — 216 файлов / 45 921 строка,
`dds_web` — 83 / 16 037, `tools` — 116 / 18 762, тесты — 258 / 44 525.

---

## 2. Краткий итог

**P0 не обнаружено.** Найдено 3 P1, 15 P2, 18 P3. Базовая гигиена заметно лучше среднего:
`ruff` чист, 0 TODO/FIXME/XXX/HACK в production, 0 bare `except:`, нет `import *` вне
сознательных shim-модулей, есть таймауты, семафоры, LRU/TTL-кэши, single-flight и
телеметрия медленных SQL.

Основные риски:

1. **P1** — Unix-socket рендер страницы читается **без таймаута и без лимита размера**
   (`unix_render_client.py:27-38`), причём вызов идёт **вне** `_with_timeout`
   (`pdf_page_pipeline.py:95-99`). Зависший render-worker вешает HTTP-запрос навсегда.
2. **P1** — каждый успешный поиск делает **запись в SQLite** (`record_query`) на единственном
   write-соединении; во время сканирования это конкурирует за write-lock и может довести
   `search.query` (30 с) до 504.
3. **P1** — защита от гигантских underlay-изображений написана, но **никогда не вызывается**
   (`_check_pixmap_limits`, `dwg.py:55-67`), лимиты 64 Мпикс / 12 000 px мертвы.

Доминирующие темы P2: отсутствие индекса `documents(last_modified)` (сортировки по дате —
full scan + temp b-tree), O(n)-обход дискового кэша на каждый рендер/конвертацию, ~80
отдельных write-транзакций DDL на каждом старте, 112 широких `except Exception` без лога и
`raise`, дублирование HTTP-доступа в JS (29 сырых `fetch` против `DdsApi`), гигантские
функции (SSE 351/312 строк, `migrate()` 636 строк, `_startup_runtime_impl` 399).

Масштаб сложности:

| Метрика | Кол-во |
|---|---|
| функций ≥100 строк / ≥200 / ≥300 | 91 / 16 / 5 |
| функций цикломатика ≥20 / ≥30 / ≥50 | 91 / 43 / 9 |
| функций глубина ≥6 / ≥8 | 27 / 7 |
| функций параметров ≥8 / ≥10 | 42 / 21 |
| классов ≥300 строк / методов >20 | 31 / 1 |
| функций с boolean-параметрами/дефолтами | 70 |
| `except`-обработчиков всего / широких (`Exception`,`BaseException`) | 710 / 220 |
| широких без лога и без `raise` | 112 (из них 19 — чистый `pass/continue`) |
| `print(` в production-пакетах | 484 (tools 298, dds_web 123, run.py 40, dds_core 16, utils 7) |
| `# noqa` / `# type: ignore` / `pragma: no cover` | 89 / 11 / 19 |
| shim-модулей `from … import *` | 32 (6 используются только тестами) |
| `re.*` вызовов | 175 (в основном модульные `re.compile`, ок) |
| SQL-вызовов внутри циклов (AST) | 18 (15 — миграции/батчи) |
| `fetch(` в JS (без бандлов/vendor) | 29 (DdsApi используют 10 модулей) |

---

## 3. P1 — исправить в первую очередь

### P1-1. IPC рендера без дедлайна и лимита кадра
`dds_core/application/unix_render_client.py:27-41`

```python
reader, writer = await asyncio.open_unix_connection(socket_path)
...
header = await reader.readexactly(4)
size = struct.unpack("!I", header)[0]
frame = await reader.readexactly(size)      # нет wait_for, нет cap на size
```

`render_pdf_page_png` вызывает `socket_renderer()` **до** `_with_timeout(_build())`
(`dds_web/pdf_page_pipeline.py:95-99`), поэтому зарегистрированный таймаут `render.page`
(30 с, `config.py:695`) на socket-путь не распространяется. Последствия:

- render-worker завис / не дописал кадр → корутина ждёт бесконечно, соединение и слот
  воркера не освобождаются;
- повреждённый/враждебный кадр с `size ≈ 4 ГиБ` → попытка гигантской аллокации;
- `await writer.wait_closed()` в `finally` тоже без таймаута.

**Ремедиация:** обернуть весь socket-вызов в `asyncio.wait_for(..., OPERATION_TIMEOUTS["render.page"])`;
ограничить `size` (например, 64 МБ) и отклонять кадр при превышении; добавить таймаут на
`wait_closed`; при таймауте — `writer.close()`/`abort()` и метрика `render.socket_timeout`.

### P1-2. Запись в БД на пути чтения поиска
`dds_web/routers/search.py:180-186` → `dds_core/infrastructure/sqlite_query_popularity_repository.py:15-28`

```python
suggestion_service.record_query(query)   # внутри _search_bundle, api_executor
...
self._db.execute_write("INSERT INTO query_popularity ... ON CONFLICT ...")
```

`execute_write` берёт единственный `_write_lock` (`sqlite_adapter.py:334`), а `DB_BUSY_TIMEOUT_MS`
= 30 000 мс (`config.py:106`). Во время сканирования batch-записи держат lock; поиск в это
время может ждать до 30 с и упереться в собственный `search.query` timeout (30 с) → 504 и
занятые потоки `api_executor` (32).

**Ремедиация:** убрать запись из request-path: складывать `(key, display)` в очередь и
флашить раз в N секунд одним `executemany`; либо писать не чаще одного раза на ключ за TTL;
либо перенести popularity в отдельную БД/таблицу с собственным соединением. Минимум —
`execute_write_many` батчем и сэмплирование.

### P1-3. Лимиты underlay-изображений объявлены, но не применяются
`dds_web/routers/dwg.py:51-67`

```python
_MAX_UNDERLAY_PIXELS = 64_000_000
_MAX_UNDERLAY_DIMENSION = 12_000

def _check_pixmap_limits(pixmap: object) -> None: ...
```

AST-анализ и vulture: идентификатор `_check_pixmap_limits` встречается ровно один раз — в
объявлении; вызовов нет. Значит, декодирование underlay (BMP/TIFF/PNG до 12 000 px и 64 Мпикс)
не ограничено, хотя лимиты для этого и писались.

**Ремедиация:** вызвать проверку сразу после загрузки pixmap в `dwg_underlay`; при
превышении — 413 `ApiError` с `ErrorCode`; добавить тест на границы. Не удалять константы —
они корректны, отсутствует wiring.

---

## 4. P2 — важные улучшения

### P2-1. Нет индекса для сортировки по дате
`dds_core/infrastructure/fts5_search_backend.py:290-297, 493-500`;
`database.py` — 46 `CREATE INDEX`, среди них **нет** индекса по `documents.last_modified`.
План на sample-БД:

```text
ORDER BY d.last_modified DESC, d.doc_id LIMIT 50
|--SCAN d
`--USE TEMP B-TREE FOR ORDER BY
```

Для пустого запроса (`_search_documents_only`) это полный проход + сортировка всех документов;
на 1.3 ГБ БД — заметно. **Ремедиация:** `CREATE INDEX idx_documents_last_modified ON
documents(last_modified, doc_id)` (миграция + запись в `ensure_core_schema`), проверить
`EXPLAIN QUERY PLAN` до/после.

### P2-2. Старт: ~80 отдельных write-транзакций на идемпотентный DDL
`database.py:1268-1374` — каждый `CREATE TABLE/INDEX` идёт отдельным `execute_write`, т.е.
отдельный `BEGIN IMMEDIATE`/`COMMIT` (80+ коммитов на каждом запуске). На целевом Windows/NTFS
это удлиняет старт и крутит WAL. **Ремедиация:** собрать DDL-список и выполнить одним
`execute_write_many` (метод уже группирует одинаковый SQL и держит одну транзакцию);
`PRAGMA table_info`-проверки вынести до транзакции.

### P2-3. O(n)-обход дискового кэша на каждый рендер + неограниченный словарь локов
`dds_core/infrastructure/disk_render_cache.py:91-129` — `_cleanup()` после **каждого** `put`
делает `self._root.rglob("*.png")` и `stat` всех файлов; бюджет кэша — 2 ГиБ
(`config.py:761`). `_lock()` (`:27-29`) навсегда оставляет `threading.Lock` в `_locks` для
каждого ключа `hash:page:dpi` — словарь растёт без вытеснения.

**Ремедиация:** вести атомарный счётчик байт и список файлов, чистить пакетно/периодически
(уже есть `_cleanup_loop` раз в час); `_locks` удалять после отпускания (как сделано в
`OfficePdfPreviewService`/`SearchEngine`).

### P2-4. Office-кэш: полный обход каталога на каждую конвертацию
`dds_core/application/documents/office_pdf_preview_service.py:301-326` — `_prune()` перебирает
весь `cache_dir` после каждого `_store`. Конвертация редкая, но кэш до 2 ГиБ и на NTFS.
**Ремедиация:** хранить суммарный размер в метаданных/счётчике, вызывать prune в фоновой
задаче или раз в N конвертаций; использовать `os.scandir`.

### P2-5. Несогласованные пулы: 32 API-потока против 16 read-соединений
`config.py:177` (`DB_READ_CONNECTIONS=16`), `config.py:367-379` (`API_EXECUTOR_MAX_WORKERS=32`,
`SCAN_EXECUTOR_MAX_WORKERS=32`, `PREVIEW_EXECUTOR_MAX_WORKERS=16`); acquire timeout 5 с
(`connection_pool.py:39`). При нагрузке половина API-потоков может стоять в очереди за
соединением, а затем получить 503 (`DatabasePoolTimeoutError`). Метрики пула уже есть —
нужно их алертить и согласовать размеры (или ввести отдельный семафор на DB-доступ).

### P2-6. Неограниченные in-memory кэши
- `dds_core/infrastructure/term_normalizer.py:21` — `self._cache: dict[str, str]` без
  eviction; ключ — каждый уникальный кириллический токен, наполняется при rebuild словаря
  подсказок на всём корпусе.
- `disk_render_cache.py:29` — `_locks` (см. P2-3).
- `dds_core/infrastructure/subprocess_dwg_meta_extractor.py:15` — `self._cache` без видимого
  ограничения (проверить eviction в реализации; в объявлении его нет).

**Ремедиация:** `functools.lru_cache(maxsize=…)` или LRU+TTL по образцу
`search_enrichment_cache`; зафиксировать верхнюю границу в конфиге и экспортировать `stats()`.

### P2-7. SSE-обработчик: 351 строка, цикломатика 54, вложенность 12
`dds_web/routers/scan.py:494-844` (`scan_progress_sse`), `:523-835` (`event_generator`).
Огромный `if/elif` по 17 типам событий с вручную продублированными полями
(`scan.progress` и `scan.completed` собирают почти одинаковые dict). **Ремедиация:** вынести
`serialize_event(event) -> dict` в отдельный модуль (реестр по типу), оставить в роутере
только подписку/keep-alive/replay; это также уберёт дублирование payload между SSE и
`/api/scan/status`.

### P2-8. Широкие `except Exception` без логирования
220 широких обработчиков; **112** не логируют и не пробрасывают исключение; **19** — чистый
`pass/continue`. Топ: `process_task_runner.py` (6), `index_status_service.py` (5),
`tqr_resolution_service.py` (5), `index_plan_builder.py` (4), `module_lifecycle.py` (4),
`secondary_scan_service.py` (4), `pymupdf_text_extractor.py` (4), `module_loader.py` (3).
Примеры:
- `dds_core/infrastructure/pymupdf_text_extractor.py:366, 427, 680`
- `dds_core/application/secondary_scan_service.py:132`
- `dds_web/bootstrap/render_worker.py:101` (ошибка cleanup проглатывается)
- `dds_web/pdf_page_pipeline.py:98` (падение socket-рендера молча уходит в fallback —
  маскирует деградацию worker-а)

**Ремедиация:** правило «широкий catch либо логирует с контекстом, либо явно
`contextlib.suppress` с комментарием»; для fallback-веток — счётчик/событие
`render.socket_failed`, чтобы деградация была видна в метриках.

### P2-9. Логирование и метрики: покрытие неполное
`logging` импортируют 29 из 299 production-модулей; 14 модулей `dds_web` используют `print`
(`bootstrap/components.py`, `runtime.py`, `shutdown.py`, `supervisor.py`, `dwg.py`,
`routers/auth.py` и др.). `RequestCompleted` публикуется на каждый запрос и сериализуется в
JSON на уровне INFO (`logging_subscriber.py`), но:
- нет структурного access-log с route-template и p95 по эндпоинтам;
- ошибки 5xx не считаются отдельным счётчиком в `/api/system/metrics` (есть только
  `request_stats` и алерты по диску/бэкапу);
- `DatabaseQuerySlow` уходит в шину, но UI-потребитель — только SSE сканирования
  (`routers/scan.py:683`); при отсутствии SSE-клиента остаётся только WARNING в лог.

**Ремедиация:** middleware-метрики по route-template (count/errors/duration histogram),
экспорт в `/api/system/metrics`; перевести bootstrap-`print` на `logging` (или явно
задокументировать как console-only); сэмплировать `RequestCompleted`.

### P2-10. JS: дублирование HTTP-доступа и отсутствие таймаутов
Есть единая точка `dds_web/static/js/dds_api.js` (credentials, JSON, AbortSignal, ошибки),
но 29 вызовов `fetch(` вручную: `dwg_viewer.js` (5), `supervisor.js` (3), `document.js` (3),
`native_preview.js` (2), `editable_format.js` (2), `dwg_client.js` (2),
`document_workspace.js` (2), `document_card.js` (2) и др. Часть путей дублирует URL
(`dwg_client.js:46`, `dwg_viewer.js:203,364,1046,1074,1117`, `editable_format.js:238,299`).
У `fetch` нет дефолтного таймаута; `AbortController` применяется в 70 местах, но не
систематически.

**Ремедиация:** перевести оставшиеся вызовы на `DdsApi.request/getJson/postJson`; добавить
в `DdsApi` таймаут по умолчанию + `AbortSignal.timeout`; вынести повторяющиеся URL в
хелперы; включить JS-линт (см. P3-5).

### P2-11. Длинные списки параметров и boolean-флаги
- `dds_web/context.py:60` — `__init__` c **50** параметрами (DI-контейнер);
- `dds_core/application/scan/scan_orchestrator.py:373` — 22;
- `dds_web/routers/search.py:92` — 19 (FastAPI Query-параметры);
- `dds_web/observability.py:150` (`collect_metrics`) — 16;
- `dds_core/application/scan/scan_pipeline.py:376` — 15;
- всего 42 функции с ≥8 параметрами, 21 — с ≥10; 70 функций с boolean-параметрами/дефолтами.

**Ремедиация:** для внутренних API — dataclass/`TypedDict`-опции (`ScanOptions`,
`SearchRequest`) и явные enum вместо `flag: bool`; для FastAPI — сгруппировать в
Pydantic-модель `Depends`; `APIContext` собирать из под-контекстов (`DbContext`, `ScanContext`,
`SearchContext`), а не плоским списком из 50 полей.

### P2-12. 32 compatibility-shim модуля (`import *`, noqa F403)
Файлы по 3 строки вида `from ..domain.file_name_parser import *  # noqa: F403`
(например, `dds_core/application/scan_pipeline.py`, `search_engine.py`,
`scan_orchestrator.py`, `dwg_scene_service.py`). 6 из них используются только тестами
(`dwg_scene_service`, `dwg_scene_spatial_index`, `dwg_scene_viewport_cache`,
`search_suggestion_service`, `dwg_asset_service`, `dwg_extraction_service`), 26 — ещё и
production-кодом. Это скрывает публичный API (`F403/F405` подавлены), ломает go-to-definition
и усложняет поиск мёртвого кода.

**Ремедиация:** заменить `import *` на явные реэкспорты (`from x import A, B as B`) или
удалить shim и обновить импорты; для оставшихся — `DeprecationWarning` и срок удаления.

### P2-13. Мёртвый и дублированный код (подтверждено)
- `dds_web/routers/dwg.py:161-230` — `_extract_impl` (~60 строк) не вызывается; дублирует
  `_extract_layout` (`:115-159`) почти дословно.
- `dds_core/infrastructure/sqlite_suggestion_term_repository.py:140-142` — `_count_staging`
  не вызывается (есть `_count_context`/прямые COUNT).
- `dds_core/application/dwg/spatial_index.py:13-17` — dataclass `_GridKey` не используется
  (индекс работает на кортежах).
- `dds_web/routers/dwg.py:55-67` — `_check_pixmap_limits` (см. P1-3).
- Vulture-кандидаты (60% confidence, требуют проверки): `denormalize_text`
  (`domain/text_normalization.py:188`), `allowed_transitions` (`domain/scan_state_machine.py:42`),
  `IDocumentCardQuery` (`domain/repositories.py:154`), `EditableFileLinks.for_dwg/for_pdf`
  (`domain/editable_files.py:58-59`), `is_variant` (`domain/dwg_pdf_matching.py:63`),
  `get_str/get_int` (`domain/models.py:875,903`), константы `SEARCH_CANDIDATE_LIMIT`,
  `OFFICE_RENDERER_MODE`, `OFFICE_PREVIEW_PAGES`, `OFFICE_CONVERT_MEMORY_RESERVE_MB`,
  `DEFAULT_LOG_FILE_PATH` (`domain/config.py`).
- 175 `re.*`-вызовов: модульные `re.compile` — норма; но `re.fullmatch/search` внутри
  циклов (`tqr_resolution_extractor.py:198,282,290,292,303`) пересобирают паттерн
  (кэш CPython на 512 паттернов спасает не всегда) — поднять в константы.

### P2-14. Крупные модули/классы
| Объект | Размер |
|---|---|
| `dds_core/infrastructure/database.py` | 2 206 строк, 60+ schema-констант, `migrate()` 636 строк / cx 51 |
| `dds_core/application/scan/scan_orchestrator.py` | 1 238 строк, класс `ScanOrchestrator` 1 053 строки / 31 метод |
| `dds_core/infrastructure/sqlite_tag_repository.py` | 1 064 строки, класс 948 / 17 методов |
| `dds_web/bootstrap/startup.py:76` | `_startup_runtime_impl` 399 строк |
| `dds_core/domain/dwg_scene.py:275` | `__post_init__` cx 85, `to_payload` cx 60 |
| `dds_core/application/documents/office_preview_service.py:509` | `_xlsx` cx 63, depth 8 |
| `dds_core/infrastructure/shx_font_reader.py:147` | `_interpret` depth 13 |
| `dds_web/bootstrap/shutdown.py:15` | `shutdown_runtime` 228 строк / cx 48 |

**Ремедиация:** `database.py` → пакет `migrations/` с версионированными функциями и общим
schema-модулем; `ScanOrchestrator` → выделить `IndexStatus`/`ScanLifecycle`/`SecondaryScan`
фасады; `startup.py` и `shutdown.py` — в шаги (`_init_logging`, `_init_db`, `_init_search`,
`_register_background`), каждый с таймаутом; `_xlsx` — в набор парсеров листов.

### P2-15. Противоречивая документация производительных настроек
`sqlite_adapter.py:36-58` заявляет `cache_size=-65536` (64 МБ) и `temp_store=MEMORY`, но
`config.py:127` задаёт `DB_CACHE_SIZE_PAGES=-4096` (4 МБ), а `connection_factory.py:25-33`
объясняет, что `temp_store=MEMORY` **сознательно не добавляется**. 16 read-соединений ×
4 МБ ≠ 64 МБ. Комментарии вводят в заблуждение при тюнинге. **Ремедиация:** синхронизировать
docstring с фактическими PRAGMA (или поднять cache до заявленного, если позволяет RAM),
убрать строку про `temp_store` из таблицы оптимизаций.

---

## 5. P3 — технический долг и мелочи

| # | Находка | Доказательство |
|---|---|---|
| P3-1 | 484 `print(` в production-пакетах; из них 123 в `dds_web` и 16 в `dds_core` (не только CLI) | `dds_web/bootstrap/components.py:317`, `runtime.py`, `shutdown.py`, `dds_core/application/reference_data_initializer.py` |
| P3-2 | 89 `# noqa` (много F403/F405 из shim-ов), 11 `# type: ignore`, 19 `pragma: no cover`, 7 `assert` в production | `dds_core/application/index_status_service.py:41`, `dds_web/routers/document_preview.py` (3 type-ignore) |
| P3-3 | Полный скан `upper(file_path) LIKE '%TQR%'` | `sqlite_tqr_resolution_repository.py:104`; план: SCAN по autoindex; путь offline/TQR — низкая частота |
| P3-4 | 18 SQL-вызовов внутри циклов; 15 — миграции/батчи, 3 — на документ | `sqlite_identifier_repository.py:93`, `sqlite_identifier_indexer.py:43`, `sqlite_suggestion_term_repository.py:95` |
| P3-5 | Нет JS-линта/форматтера: нет `package.json`, eslint/prettier; 16 JS-тестов запускаются вручную; бандлы в репозитории (`dds-core.bundle.js` 17 873 строки) | `tools/build_frontend_bundle.py` (`--check` есть), `dds_web/static/js/*.bundle.js` |
| P3-6 | Мусор релизов/сборки: 4 каталога `.release-*` (~115 МБ), `dist/` 1.8 ГБ, `coverage.json` 1.9 МБ, 414 грязных git-записей | `git status --porcelain`, `du -sh` |
| P3-7 | `pyproject.toml` не объявляет `[project].dependencies`; `requirements.txt` — только нижние границы (`fastapi>=0.100.0`, `pymupdf>=1.23.0`…), без lock/hashes | `pyproject.toml:17-22`, `requirements.txt:42-98` |
| P3-8 | 29 research/eval-скриптов `tools/*` исключены из ruff и mypy (allowlist в pyproject) — статический долг не устранён, а скрыт | `pyproject.toml:52-80`, `:173-200` |
| P3-9 | `LibreOfficeConverter.convert` вызывает `await proc.communicate()` дважды; второй вызов после `wait_for` — источник пустого stderr/ошибки | `libreoffice_converter.py:137-145` |
| P3-10 | Блокирующие `stat/exists/glob/open` в async-функциях: 47 кандидатов, большинство тривиальны, но `LibreOfficeConverter.version/convert`, `document_preview.py`, `logs.py` — на request-path | `libreoffice_converter.py:89,119,156,165`; `dds_web/routers/logs.py:94,129` |
| P3-11 | `count()` и `_search_and_count()` и `document_ids_for_query()` содержат три копии одного COUNT/DISTINCT SQL | `fts5_search_backend.py:299-330, 566-604, 628-654` |
| P3-12 | `search()` (list-only) всё равно выполняет COUNT | `fts5_search_backend.py:489-496` → `_search_and_count:299` |
| P3-13 | Переписывание ORDER BY через цепочку `.replace("last_modified", …)` — хрупко | `fts5_search_backend.py:632-636` |
| P3-14 | Ключ search-кэша — `repr(dict module_filters)`: порядок ключей влияет на попадания; кэш отдаёт общий mutable-список `SearchResult` | `search/engine.py:334-360, 320-330` |
| P3-15 | `_converter_version` навсегда кэширует `"unknown"` после транзиентного сбоя → ключи кэша застревают | `office_pdf_preview_service.py:246-256` |
| P3-16 | `RequestCompleted` на каждый запрос + JSON-сериализация в LoggingSubscriber (INFO) — объём логов | `http_observability.py:20-56`, `logging_subscriber.py` |
| P3-17 | 4 `global`-инструкции, 7 `assert` в production (assert может быть отключён `-O`) | `grep` |
| P3-18 | Маркеры `slow/smoke/benchmark` объявлены, но не проставлены → `-m "not slow"` ничего не исключает | `pyproject.toml:30-35`, AGENTS.md |

---

## 6. Что сделано хорошо (не переделывать)

- `ruff check dds_core dds_web tools run.py` — **exit 0**, без вывода.
- **0** TODO/FIXME/XXX/HACK в production; **0** bare `except:`.
- SQLite: WAL, `synchronous=NORMAL`, `mmap_size`, `journal_size_limit`, `wal_autocheckpoint`,
  read-pool с таймаутом и метриками, отдельное write-соединение, `SAVEPOINT` на документ и
  батчевые коммиты (`scan_commit_interval=100`), slow-query события с `EXPLAIN QUERY PLAN`.
- Таймауты централизованы (`OPERATION_TIMEOUTS`), есть `run_with_timeout`, memory guard,
  семафоры DWG/Office/render, process-per-task runner с `forkserver`.
- Кэши: LRU+TTL для результатов поиска, enrichment, подсказок, карточек; single-flight по
  ключу; инвалидация по `file_hash`; `stats()` с hits/misses/evictions.
- Рендер: PyMuPDF не вызывается в event loop (`run_in_executor`/`to_thread`), отдельный
  render-worker через Unix socket, дисковый кэш с TTL и байтовым бюджетом.
- FTS: doc-level индекс (`document_search_fts`) вместо группировки миллионов page-hit,
  keyset-пагинация курсором, сниппеты/термины строит сервер (ADR-006), объединённый
  search+count (`search_with_count`) вместо двойного сканирования.
- GZip исключает SSE; статика получает `immutable` Cache-Control при `?v=`; ETag/304 для
  рендеров страниц; JS использует `AbortController` (70 мест).

---

## 7. Приоритизированный план ремедиации

| Приоритет | Действие | Файлы | Ожидаемый эффект | Трудоёмкость |
|---|---|---|---|---|
| 1 (P1) | Таймаут + лимит кадра socket-рендера, вызов внутри `_with_timeout` | `unix_render_client.py:27-41`, `pdf_page_pipeline.py:95-99` | Устраняет вечные запросы/утечку соединений; защита от гигантских кадров | S |
| 2 (P1) | Убрать `record_query` из request-path (очередь + батч) | `routers/search.py:180-186`, `sqlite_query_popularity_repository.py:15-28` | Поиск перестаёт конкурировать за write-lock со сканом | M |
| 3 (P1) | Вызвать `_check_pixmap_limits` в underlay-пути + тест | `routers/dwg.py:51-67, 150-220` | Реально включает лимит 64 Мпикс/12k px | S |
| 4 (P2) | Индекс `documents(last_modified, doc_id)` + миграция | `database.py`, `fts5_search_backend.py` | Убирает full scan + temp b-tree для сортировки по дате | S |
| 5 (P2) | Батч DDL на старте одним `execute_write_many` | `database.py:1268-1374` | −80 транзакций на запуск, быстрее старт на NTFS | S |
| 6 (P2) | Инкрементальный учёт размера кэшей вместо `rglob` на запись | `disk_render_cache.py:91-129`, `office_pdf_preview_service.py:301-326` | Убирает O(n)-обход диска из hot path | M |
| 7 (P2) | Согласовать `API_EXECUTOR_MAX_WORKERS` и `DB_READ_CONNECTIONS`, алерт на pool-таймауты | `config.py:177,367`, `connection_pool.py` | Меньше 503 под нагрузкой | S |
| 8 (P2) | Ограничить `TermNormalizer._cache` и `DiskRenderCache._locks` | `term_normalizer.py:21`, `disk_render_cache.py:27-29` | Ограничение памяти при длительной работе | S |
| 9 (P2) | Разбить SSE-сериализацию на реестр событий | `routers/scan.py:494-844` | −250 строк, устраняет дубли payload, проще тесты | M |
| 10 (P2) | Политика для широких `except`: лог или явный suppress; счётчики fallback | 112 мест (топ: `process_task_runner.py`, `pymupdf_text_extractor.py`, `index_status_service.py`) | Наблюдаемость ошибок, меньше «тихих» отказов | M |
| 11 (P2) | route-template метрики + errors в `/api/system/metrics`; bootstrap `print` → logging | `http_observability.py`, `observability.py`, `bootstrap/*` | Видимость p95/5xx, единый лог | M |
| 12 (P2) | Перевести оставшиеся 29 `fetch` на `DdsApi` + дефолтный таймаут | `static/js/*` | Меньше дублирования, предсказуемые таймауты | M |
| 13 (P2) | Явные реэкспорты вместо 32 `import *`; удалить 6 test-only shim | `dds_core/application/*.py` | Восстанавливает статический анализ API | M |
| 14 (P2) | Удалить мёртвый код (`_extract_impl`, `_count_staging`, `_GridKey`) | `dwg.py:161`, `sqlite_suggestion_term_repository.py:140`, `spatial_index.py:13` | −80 строк, меньше дублей | S |
| 15 (P2) | Вынести `migrate()`/schema в пакет миграций; распилить `startup/shutdown` | `database.py`, `bootstrap/startup.py`, `shutdown.py` | Сопровождаемость, тестируемость | L |
| 16 (P3) | JS-линт/форматтер + `build_frontend_bundle --check` в gate | `package.json`/CI, `tools/build_frontend_bundle.py` | Чистота фронта, защита от stale bundle | S |
| 17 (P3) | Убрать `.release-*`, ограничить `dist/`, не хранить `coverage.json` | корень репозитория | −2 ГБ, меньше шума в поиске | S |
| 18 (P3) | Lock/pin зависимостей, `[project].dependencies`, upper bounds для критичных | `requirements*.txt`, `pyproject.toml` | Воспроизводимость сборки | S |
| 19 (P3) | Унифицировать COUNT-SQL, убрать лишний COUNT в `search()` | `fts5_search_backend.py:299-330, 489-496, 566-654` | Меньше дублирования и лишней работы | S |
| 20 (P3) | Исправить двойной `communicate()`, синхронизировать docstring PRAGMA | `libreoffice_converter.py:137-145`, `sqlite_adapter.py:36-58` | Корректность/честная документация | S |

---

## 8. Ограничения и что не проверено

- **Production-БД 1.3 ГБ недоступна** в workspace: планы запросов и row-counts сняты на
  `testdata/sample300-run/dds-sample300.db` (284 документа / 5 189 страниц). Вывод про
  отсутствие индекса `last_modified` подтверждён схемой `CREATE INDEX` и `EXPLAIN` — он
  справедлив и для большой БД, но абсолютные цифры задержек не измерены.
- **`mypy` и полный `pytest` не запускались** (timebox). Отчёт не утверждает, что типы/тесты
  зелёные; `ruff` — единственная выполненная статическая проверка (чисто).
- Не выполнялись бенчмарки (`tests/benchmarks`) и профилирование под нагрузкой; выводы о
  горячих путях основаны на структуре кода, наличии/отсутствии индексов и планах SQL.
- Smoke-тесты/браузер не поднимались, сервер :8790 не трогался.
- Vulture-кандидаты 60% confidence требуют ручного подтверждения (dataclass-поля, Protocol-
  методы, enum-члены — типичные ложные срабатывания; `_validate_term_shape` — false positive,
  используется Pydantic-декоратором).
