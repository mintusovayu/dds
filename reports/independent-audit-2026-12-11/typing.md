# typing & contracts audit — DDS

**Дата:** 2026-12-11 · **Ветка/состояние:** `bd85215` + незакоммиченные правки рабочего дерева
(авторитетно — рабочее дерево, не индекс).
**Аудитор:** независимый (typing-audit), код **не изменялся**, коммитов нет, сервер на :8790 не трогался.
**Правило:** существующие architecture-allowlists/бюджеты при анализе **игнорировались**; описан идеал и полный набор расхождений.

---

## 0. Метод и границы

* AST-скрипты (собственные, `ast.walk`) по `dds_core/`, `dds_web/`, `tests/`, `tools/` — 673 файла, 125 918 LOC.
  Untyped-def: аннотация требуется для всех параметров, кроме `self`/`cls`, и для `->`; это семантика mypy `disallow_untyped_defs`.
* Каталоги `.release-1.2.145/ .release-1.2.202/ .release-1.2.203/ .release-1.2.204/` **исключены** из всех счётчиков
  (это 4 полных копии дерева по ~29 МБ, см. P3-4). `.venv/`, `__pycache__/` исключены.
* mypy-измерения: `mypy 2.3.1` из `.venv`.
* Проверки исполнением: два целевых runtime-проба (SQLite in-memory) — P0-1 ниже; всё остальное — статика.

---

## 1. Executive summary

| # | Вывод | Северность |
|---|---|---|
| 1 | **`SqliteEditableFileRepository.archive_for_doc` падает `TypeError` на любых непустых данных** — прямое следствие tuple-row контракта; mypy слеп, теста нет | **P0** |
| 2 | Тесты **не проверяются mypy вообще**: 949 ошибок в 129 из 258 файлов; `disallow_untyped_defs` к ним не применяется (525 нетипизированных def) | **P1** |
| 3 | `getattr(deps, "...")` в роутерах — **67 мест поверх полностью аннотированных frozen-dataclass**; `getattr` возвращает `Any`, `None`-ветки и ошибки wiring не видны типам | **P1** |
| 4 | Доменные Protocol **неполны**: `IEventBus` без `get_queue_stats`, `IDatabase` без `iter_rows` → `hasattr`+`isinstance`+`getattr`-обходы в web/infrastructure | **P1** |
| 5 | Дублирование Pydantic ↔ domain: **22 пары**, включая точный 29-полевой клон `TagCardResponse`/`TagCard`; ни одного parity-теста | **P1** |
| 6 | Error-code таксономия покрывает **18 %** отказов API (178 `HTTPException` против 39 `ApiError`); 33 класса исключений без общего базового | **P1** |
| 7 | **49 из 78** роутов без `response_model` (63 %); SSE-конверт собирается вручную (`"event"`) и не совпадает с `Event.to_dict()` (`"event_type"`) | **P1** |
| 8 | JSON-Schema сцены DWG существует, но **типы из неё не генерируются** — `dwg_scene.py` читает `dict[str, Any]` | **P1** |
| 9 | mypy-конфиг ослаблен: `follow_imports=silent`, глобальный `ignore_missing_imports`, pre-commit-mypy без FastAPI → в commit-gate все внешние типы = `Any` | **P2** |
| 10 | `disallow_any_generics` включён только для `dds_core.domain.*` → за пределами домена **192** ошибки `type-arg` | **P2** |
| 11 | `--strict` даёт **277** ошибок в 111/415 файлах (27 %): `no-any-return` 36 — это реальные утечки `Any` в аннотированные возвраты | **P2** |
| 12 | 112 полностью «немых» `except Exception` (без raise/log/print); 172 из 230 широких обработчиков не перевыбрасывают | **P2** |

---

## 2. Сводные метрики (AST, рабочее дерево)

| Метрика | dds_core | dds_web | tests | tools | **Всего** |
|---|---:|---:|---:|---:|---:|
| файлов `.py` | 216 | 83 | 258 | 116 | **673** |
| LOC | 46 137 | 16 120 | 44 783 | 18 878 | **125 918** |
| токен `Any` | 389 | 152 | 88 | 117 | **746** |
| токен `object` | 85 | 30 | 105 | 22 | **242** |
| вызовов `getattr(` | 63 | 143 | 37 | 7 | **250** |
| вызовов `hasattr(` | 3 | 6 | 1 | 4 | **14** |
| вызовов `cast(` | 0 | 0 | 0 | 2 | **2** |
| `# type: ignore` | 5 | 6 | 119 | 0 | **130** (bare — 1) |
| `dict[str, object]` | 15 | 12 | 9 | 14 | **50** |
| `dict[str, Any]` | 158 | 54 | 17 | 83 | **312** |
| `Mapping[str, Any]` | 1 | 1 | 0 | 1 | **3** |
| `list[tuple[...]]` + `tuple[Any, ...]` | — | — | — | — | **165** |
| нетипизированных def | **20** | **0** | **525** | **93** | **638** |
| Protocol-классов | 58 | 4 | 0 | 0 | **62** |
| из них без `@runtime_checkable` | 4 | 3 | 0 | 0 | **7** |
| TypedDict | 3 | 0 | 0 | 0 | **3** |
| NamedTuple | 1 | 0 | 0 | 0 | **1** |
| dataclass | 116 | 24 | 1 | 8 | **149** |
| Pydantic `BaseModel` | 0 | 56 | 0 | 0 | **56** |
| `except`-хендлеров | 306 | 280 | 47 | 113 | **746** |
| из них `except Exception/BaseException` | 94 | 75 | 14 | 47 | **230** |
| из них **никогда** не re-raise | — | — | — | — | **172** |
| из них совсем немые (нет raise/log/print) | — | — | — | — | **112** |

### mypy: фактическое покрытие

| Прогон | Результат |
|---|---|
| `mypy dds_core dds_web tools` (канон, CI, pre-commit) | **Success: no issues found in 415 source files** |
| `mypy --no-incremental dds_core dds_web tools` | Success, 10.7 с |
| **`mypy tests`** (никем не запускается) | **949 errors in 129 files** (258 проверено) |
| `mypy --strict dds_core dds_web tools` | **277 errors in 111 files** |
| `mypy --disallow-any-generics dds_core dds_web tools` | **192 errors in 75 files** |

Коды ошибок в `tests`: `no-untyped-def` 528, `arg-type` 232, `index` 45, `operator` 44, `attr-defined` 22,
`assignment` 17, `unused-ignore` 12, `union-attr` 10, `call-overload` 10, `var-annotated` 8.
Коды `--strict`: `type-arg` 192, `no-any-return` 36, `attr-defined` 29, `no-untyped-call` 20.

---

## 3. A. `Any` / `object` / `getattr` / `hasattr` / `cast` / `# type: ignore` / untyped defs

### 3.1 Файлы с максимальной концентрацией `Any` — и вердикт по оправданности

| Файл | `Any` | Вердикт |
|---|---:|---|
| `dds_core/infrastructure/sqlite_tag_repository.py` | **38** (+18 `dict[str, Any]`) | **НЕ оправдано.** `dict[str, dict[str, Any]]` как «сущность» (`:565 _load_entities`, `:587 _documents`), `_extract_*(entities: dict[str, dict[str, Any]], evidence: list[tuple[Any, ...]])` (`:655-665`). Это внутренние read-model'и без схемы: нет ни dataclass, ни TypedDict. Плюс `getattr(self._db, "iter_rows", None)` + fallback (см. 3.4). |
| `dds_core/domain/events.py` | **28** (`to_dict() -> dict[str, Any]` × 28) | **Частично оправдано.** Гетерогенный JSON-конверт для SSE/журнала. Но 27 из 28 — переопределения `to_dict` у конкретных событий, и ни одно не имеет TypedDict-контракта. Идеал: `class EventPayload(TypedDict)` для базы + `to_dict() -> EventPayload` и per-event total TypedDict. |
| `dds_core/domain/repositories.py` | **27** | **НЕ оправдано.** 20 из них — `tuple[Any, ...]` в публичных сигнатурах Protocol (`:17-25, 58, 96-100, 110-118`). Это корень P0-1. |
| `dds_core/domain/dwg_scene.py` | **27** (+10 `dict[str, Any]`) | **Оправдано лишь как внешняя граница**, но граница не типизирована: `schemas/dwg_scene.schema.json` существует, а `dds_core/domain/dwg_scene_contract_generated.py` (генерируется `tools/generate_scene_contract.py`) содержит **только константы версий и frozenset'ы** (`grep -c TypedDict` = 0). Т.е. JSON Schema есть, Python-типов из неё нет. |
| `dds_core/infrastructure/dwg_scene_codec.py` | 24 | То же, что выше: кодек границы без типизированной модели. |
| `dds_core/application/scan/scan_pipeline_ports.py` | 19 | **НЕ оправдано.** 44-строчный файл, 5 методов + 17 атрибутов, 19 `Any` — контейнер зависимостей без единого конкретного типа. |
| `dds_web/observability.py` | 15 (+12 `dict[str, Any]`) | **Частично.** `parse_thresholds(config: dict[str, Any])` (`:72`), `build_*`-агрегаторы принимают `dict | None` — это «сырой» конфиг и снапшоты; на границе допустимо, но `_scan_dict(progress: Any)` (`:119`) — `Any` там, где есть `ScanProgress`. |
| `dds_web/security.py` | 13 | **Оправдано частично.** `scope: Any` — ASGI scope (`_scope_is_https(scope: Any, ...)` `:218`), стандартная практика; но `getattr` ×8 по `settings` — уже нет (см. 3.3). |
| `dds_core/application/document_card_query.py` | 13 (+12 `dict[str, Any]`) | **НЕ оправдано.** Read-model карточки собирается как `dict` и одновременно имеет Pydantic-схему `CardDocument` — два параллельных представления одного ответа (см. §6). |
| `tests/smoke/test_smoke_playwright.py` | 15 | **Оправдано по природе** (Playwright evaluate), но 27 `object` и отсутствие проверки типов делают эти тесты невидимыми для типов. |

### 3.2 `object` в публичных сигнатурах (не-тесты)

16 мест; ключевые:

| Место | Проблема |
|---|---|
| `dds_web/context.py:314` | `office_pdf_service: object \| None = None` в `DocumentDeps` — зависимость, которую нельзя использовать без `isinstance`. |
| `dds_web/bootstrap/api_context_factory.py:55` | `def _create_office_pdf_service() -> object \| None` — фабрика стирает тип. |
| `dds_web/routers/document_preview.py:150` | `async def _await_office(future: object, event_bus: object, path: Path)` — три `# type: ignore[arg-type]` (`:154, :156, :161`) как следствие. |
| `dds_core/application/scan/scan_orchestrator.py:1154` | `def set_scan_event_store(self, store: object \| None)` + `# type: ignore[arg-type]` на вызове (`:1156`). |
| `dds_core/domain/modules.py:316`, `dds_core/application/module_lifecycle.py:334` | `on_progress: object \| None` в двух параллельных контрактах. Правильный тип уже есть рядом: `INativeFileService.rebuild(on_progress: Callable[[int, int], None] \| None)` (`dds_core/domain/editable_files.py:34`). |
| `dds_core/domain/models.py:864` | `ModuleConfig.get(self, key: str, default: object = None) -> object` — публичный API модулей-расширений без типа. |
| `dds_web/document_paths.py:26` | `resolve_runtime_path(ctx: Any, relative: str)` — при наличии `APIContext`. |
| `dds_web/bootstrap/app_state.py:28,37` | `auth_service: object`, `auto_login_config: object`. |

### 3.3 `getattr` / `hasattr` — концентрация и вердикты

`getattr` 250, `hasattr` 14. Топ:

| Файл | `getattr` | Вердикт |
|---|---:|---|
| `dds_web/routers/database.py` | **18** (17 строк) | **НЕ оправдано:** все атрибуты объявлены в `SystemDeps` (`dds_web/context.py:233-262`): `database_maintenance_service: IDatabaseMaintenanceService \| None`, `database_mode: str`, `active_db_path: str`, `original_db_path: str`, `degraded_reason: str`, `recovery_source: str`. `getattr(deps, "database_mode", "normal")` (`:36, :72`) превращает `str` в `Any` и маскирует отсутствие wiring. |
| `dds_web/routers/document_preview.py` | 12 | **НЕ оправдано:** `getattr(deps, "editable_file_repository", None)` (`:347`) при объявленном поле (`context.py:305`); `getattr(deps, "preview_executor"/"api_executor")` (`:362`) при объявленных полях. Именно этот `getattr` довёл до P0-1. |
| `dds_web/bootstrap/shutdown.py` | 13 | **Оправдано частично:** `app.state` не типизирован (`app: Any`), поэтому `getattr(app.state, "shutdown_event", None)` (`:19`) — единственный способ. Идеал: типизированный `AppState`-контейнер. |
| `dds_web/routers/scan.py` | 10 | Смешанно: `getattr(deps, "scan_event_store", None)` (`:590`) — поле объявлено в `ScanDeps`; `getattr(deps.scan_orchestrator, "is_index_refreshing", lambda: False)()` (`:98`) — проба опционального метода у типизированного сервиса. |
| `dds_core/application/scan/scan_orchestrator.py` | 10 | Смешанно; часть — `getattr` по сервисам, объявленным в портах. |
| `dds_core/infrastructure/sqlite_tag_repository.py:672`, `:984` | 2 | **НЕ оправдано:** `iter_rows = getattr(self._db, "iter_rows", None)`, затем `if callable(...) else self._db.execute(...)` — тихий fallback, меняющий семантику (потоковый батч → материализованный список). Причина — `IDatabase` без `iter_rows` (§4.2). |

`hasattr` (14): `dds_web/routers/system.py:128,131` (`hasattr(deps.event_bus, "get_queue_stats")`) — обход неполного `IEventBus` (§4.2).
`dds_web/auth.py`, `dds_web/pages.py` — по одному, аналогичная проба.

`cast` — **2** за весь репозиторий (`tools/dwg_corpus_verify.py`), т.е. проект не злоупотребляет `cast`;
проблема не в `cast`, а в `getattr`/`Any`/tuple-rows.

### 3.4 `# type: ignore`

* Всего **130**: `dds_core` 5, `dds_web` 6, `tests` **119**, `tools` 0. Bare-форма — 1.
* **Не-тестовые 12 — все обоснованы:** платформенные шимы `dds_web/bootstrap/leader_lease.py:13,18`
  (`fcntl = None`, `msvcrt = None`), monkeypatch `dds_web/openapi_contract.py:52` (`[method-assign]`),
  `dds_core/domain/dwg_artifacts.py:41,51` (`[return-value]` — сужение JSON-границы),
  `dds_core/application/tag_lookup_service.py:11` (`resource = None`), остальные — те же `object`-швы из 3.2.
* **119 в тестах не валидируются**: `warn_unused_ignores = true` действует, но mypy тесты не проверяет.
  При прогоне `mypy tests` обнаруживается **12 `unused-ignore`** — мёртвые подавления, которые никто не увидит.

### 3.5 Нетипизированные def

| Пакет | Нетипизировано | Комментарий |
|---|---:|---|
| `dds_web` | **0** | `disallow_untyped_defs` реально работает. |
| `dds_core` | **20** | все 20 — `dds_core/infrastructure/acadctb.py` (вендоренный разбор `.ctb`: `__init__` `:122, :290`, `color_type` `:178, :185`, `_compress` `:668`, `mode_color2int` `:777`). Файл — порт чужой библиотеки; изоляция допустима, но требует `# mypy: ignore-errors`-маркера или отдельного override, а не тихого прохода. |
| `tools` | **93** | 63 из них — во «замороженных» модулях, для которых в `pyproject.toml` прописан `ignore_errors = true`; остальные 30 — в проверяемых инструментах. |
| `tests` | **525** | не проверяются вовсе. |

---

## 4. B. Protocol / интерфейсы

### 4.1 Инвентарь

62 Protocol-класса: 58 в `dds_core` (домен), 4 в `dds_web`.
`@runtime_checkable` — 55; **без него — 7**:

| Место | Контракт |
|---|---|
| `dds_core/domain/tags.py:102` | `ITagRepository` |
| `dds_core/domain/search.py:230` | `IQueryPopularityRepository` |
| `dds_core/infrastructure/archive_readers.py:39` | `ArchiveReader` |
| `dds_core/application/scan/scan_pipeline_ports.py:8` | `ScanPipelinePorts` |
| `dds_web/auth_service.py:29` | `AuthServiceProtocol` |
| `dds_web/context.py:50` | `RbDocCardImporterProtocol` |
| `dds_web/context.py:508` | `_EventBusContext` |

Неоднородность сама по себе — риск: в проекте `isinstance(..., Protocol)` используется как рабочий приём
(`dds_web/routers/system.py:285`), поэтому отсутствие `runtime_checkable` у части контрактов — ловушка.

### 4.2 Неполнота контрактов (главная проблема — не «лишние методы», а **недостающие**)

| Protocol | Реализация | Чего нет в контракте | Следствие в коде |
|---|---|---|---|
| `IEventBus` (`dds_core/domain/event_bus.py`) | `AsyncEventBus` (`dds_core/infrastructure/event_bus.py:161`), метод `get_queue_stats` `:450` | `get_queue_stats()` | `dds_web/routers/system.py:128,131` — `hasattr(...)` + вызов; `dds_web/routers/system.py:279-286` — **локальный Protocol `_EventBusWithStats`, объявленный внутри тела хендлера**, + `isinstance`. |
| `IDatabase` (`dds_core/domain/database.py:14`) | `SQLiteAdapter` (`dds_core/infrastructure/sqlite_adapter.py:306`) | `iter_rows()` | `dds_core/infrastructure/sqlite_tag_repository.py:672-673`, `:984-987` — `getattr`+`callable`+fallback; `mypy --strict` фиксирует это как impl-wider-than-contract. |
| `ITagRepository` (`dds_core/domain/tags.py:102`) | `SqliteTagRepository` | `search_tags`, `refresh_incremental` | `dds_core/application/tag_lookup_service.py:31-38` (`getattr(repository,"search_tags")`, при отсутствии — тихий `return [], 0`), `:43-45` (то же для `refresh_incremental`). Функциональность деградирует молча. |
| `IEditableFileRepository` (`dds_core/domain/editable_files.py:64`) | `SqliteEditableFileRepository` | `archive_for_doc` **есть** в протоколе, но с tuple-типом — см. P0-1 | `dds_web/routers/document_preview.py:348` |

### 4.3 Method bloat / ISP

| Protocol | Методов | Замечание |
|---|---:|---|
| `IScanStateRepository` (`repositories.py:13`) | 14 | Смешивает scan-state, scan-metrics, документы и хеш-строки (`indexed_documents`, `last_scan_metrics`, `indexed_hash_rows`) — 3 ответственности в одном контракте. |
| `IDocumentCardRepository` (`repositories.py:105`) | 14 | Read-side «карточки» + `search_flags` + `tags_for_doc` + `native_for_docs`: тоже 3–4 ответственности. |
| `IDocumentRelationRepository` (`repositories.py:55`) | 13 | write (`upsert_*`, `clear_*`) и read (`all_documents`, `official_family_docs`) в одном Protocol. |
| `IDatabase` (`database.py:14`) | 10 | ок, но неполон (§4.2). |
| `ScanPipelinePorts` (`scan_pipeline_ports.py:8`) | 5 методов + **17 атрибутов** | Контейнер из 17 `Any`-полей — не контракт, а «мешок». |

Дубли/параллельные контракты одного понятия:

* Event bus: `IEventBus` + `_EventBusWithStats` (`routers/system.py:280`) + `_EventBusContext` (`context.py:508`).
* Прогресс-колбэк: `on_progress: Callable[[int,int],None] | None` (`editable_files.py:34`) vs `on_progress: object | None` (`modules.py:316`, `module_lifecycle.py:334`).
* Файловые копии: `INativeFileRepository` + `IEditableFileRepository` + `IDwgPdfLinkRepository` — три контракта на три разные формы одной связи PDF↔editable (§5.2).
* Документ: `Document` (`models.py:394`), `DocumentInfo` (`models.py:418`), `DocumentMetadata` (`models.py:444`), `DocumentResponse` (`schemas/documents.py:8`), `CardDocument` (`schemas/documents.py:37`) — пять моделей одного агрегата.
* `AuthServiceProtocol` (`dds_web/auth_service.py:29`) при наличии доменного `IAuthStore` (`dds_core/domain/auth_store.py:9`).
* Порты DWG: `IDwgSceneService` (`dwg_scene.py:821`), `ISceneEnricher` (`:816`), `IDwgSceneExtractor` (`:848`), `IDwgMetaExtractor` (`:858`), `IDwgMeshExtractor` (`:863`), `IDwgAssetRenderer` (`:890`), `IPlotStyleService` (`:840`) — 7 однострочных Protocol в одном файле (дробление оправдано, но `IDwgSceneCache` `:876` дублирует по смыслу `IDwgArtifactCache` из `dwg.py:229`).

### 4.4 Variance и generic-параметры

* **0** аннотаций `covariant=`/`contravariant=` в проекте; **0** `Generic[...]`-наследований Protocol.
* `_T` объявлен 7 раз: `application/async_utils.py:40`, `application/scan/scan_pipeline.py:238`,
  `application/scan/scan_queue.py:8`, `domain/interfaces.py:170`, `domain/scanning.py:8`,
  `infrastructure/process_task_runner.py:205`, `web/routers/dwg.py:35`.
  `IProcessTaskRunner.run(func: Callable[..., _T], ...) -> _T` (`domain/scanning.py:278-283`) — `_T` только в
  ковариантной позиции (возврат), но объявлен инвариантным: корректно, но излишне строго.
* **Мёртвый TypeVar:** `dds_core/domain/interfaces.py:170` ` _T = TypeVar("_T")` не используется —
  одноимённый Protocol переехал в `scanning.py`. Ruff не ловит (нет правила для неиспользуемых модульных имён). P3.

### 4.5 `Any` в публичных сигнатурах

211 публичных функций (без `_`-префикса) имеют `Any`/`object` в аннотациях:
`dds_core` 141, `dds_web` 49, `tools` 21. Распределение по типу:

| Аннотация | Кол-во |
|---|---:|
| `dict[str, Any]` | 111 |
| `Any` | 31 |
| `dict[str, Any] \| None` | 23 |
| `list[tuple[Any, ...]]` | 17 |
| `tuple[Any, ...] \| None` | 9 |
| `dict[str, dict[str, Any]]` | 9 |
| `list[dict[str, Any]]` | 7 |
| `object` | 6 |
| `Callable[..., Any]` | 3 |
| прочее (`Awaitable[Any]`, `asyncio.Queue[Any]`, `Coroutine[Any, Any, Any]`, `MutableMapping[str, Any]`) | 15 |

Концентрация по файлам: `domain/events.py` 27, `domain/repositories.py` 26, `domain/maintenance.py` 9,
`domain/editable_files.py` 7, `domain/auth_store.py` 6, `domain/database.py` 6 — т.е. **самые «контрактные»
файлы проекта одновременно самые `Any`-ёмкие.** Это и есть главный системный вывод аудита.

---

## 5. C. DTO / row-модели, write vs read

### 5.1 Tuple-rows в публичных контрактах — 165 мест

`repository/read`-контракты возвращают безымянные кортежи фиксированной арности, восстановленные по порядку:

```python
# dds_core/domain/repositories.py
def last_scan_state(self) -> tuple[Any, ...] | None: ...          # :17
def last_scan_metrics(self, scan_id: int) -> tuple[Any, ...] | None: ...  # :19
def indexed_hash_rows(self) -> list[tuple[Any, ...]]: ...         # :25
def all_documents(self) -> list[tuple[Any, ...]]: ...             # :58
def member(self, doc_id: str) -> tuple[Any, ...] | None: ...      # :110
def members(self, family_id: str) -> list[tuple[Any, ...]]: ...   # :112
```

Распаковка по позициям (пример — `dds_core/domain/document_set.py:56-65`, `latest_members(rows: Iterable[Sequence[object]])`):
порядок полей задокументирован **в docstring**, а не в типе. Любая перестановка колонки в SELECT — тихая
семантическая поломка, невидимая mypy. Идеальное состояние — `NamedTuple`/`frozen dataclass` на каждый read-row
(в проекте это уже сделано точечно: `NativeFileRecord`, `DocumentMetadata` — см. docstring `models.py:454`,
где прямо сказано, что tuple-представления устранены; работа остановилась на середине).

### 5.2 `NativeFileRecord` (NamedTuple) vs `EditableFileRecord` (TypedDict) — несогласованная пара

```python
# dds_core/domain/editable_files.py:9
class NativeFileRecord(NamedTuple):
    doc_id: str; file_path: str; extension: str
    file_size: int; match_kind: str; confidence: float          # 6 полей

# dds_core/domain/editable_files.py:18
class EditableFileRecord(TypedDict):                            # 12 полей
    id: int; doc_id: str; file_path: str; file_name: str; extension: str
    role: str; variant: str; is_primary: bool; file_size: int
    match_kind: str; confidence: float; updated_at: str
```

Проблемы:
1. **Две разные технологии для одного семейства read-моделей** (NamedTuple vs TypedDict) при том, что
   `NamedTuple` даёт позиционный доступ, `TypedDict` — словарный; оба используются как «строка».
2. `EditableFileRecord` **не является** надмножеством `NativeFileRecord` по смыслу: в нём нет ничего от
   «primary native», а `NativeFileRecord` теряет `role/variant/is_primary/updated_at`. Соответствие
   «v36-view → NativeFileRecord» нигде не зафиксировано (см. §8).
3. Writes **не типизированы вовсе**, reads — типизированы: `replace_all(rows: list[tuple[Any, ...]])`
   (`editable_files.py:48, 57, 66`) против `list_for_doc(...) -> list[EditableFileRecord]` (`:71`).
   Асимметрия write/read — это и есть механизм, которым P0-1 попал в код.

### 5.3 `dict[str, object]` vs `dict[str, Any]`

50 против 312. Смешение в одном объявлении:

```python
# dds_core/domain/models.py:861-864
parameters: dict[str, object] = field(default_factory=dict[str, Any])   # object в типе, Any в фабрике
def get(self, key: str, default: object = None) -> object:              # :864
```

`dict[str, object]` честнее (`Any` требует явного сужения), но в проекте он используется лишь в 14 %
случаев — доминирует `dict[str, Any]`, т.е. де-факто «динамическая» типизация полезной нагрузки.
Идеал: `dict[str, object]` на границах + TypedDict/`JsonValue` alias внутри.

### 5.4 Consistency: TypedDict 3 / NamedTuple 1 / dataclass 149 / BaseModel 56

Доменные DTO — почти исключительно `@dataclass` (116 в `dds_core/domain`), что хорошо и последовательно.
Единственные «инородные» модели — ровно те, что описаны в 5.2 (`NativeFileRecord` NamedTuple,
`EditableFileRecord` TypedDict) и `TagCard`-соседи. Т.е. **несогласованность локальна, но именно в самом
чувствительном месте (v36/editable) и именно там, где уже есть дефект.**

---

## 6. D. Exception taxonomy и error-code mapping

### 6.1 Таксономия

33 класса исключений в 22 файлах, **без общего базового класса** и без поля кода:

| Корень | Наследники | Файл |
|---|---|---|
| `DwgSceneError(RuntimeError)` | `NotFound/TooLarge/Timeout` | `application/dwg/scene_service.py` |
| `DwgExtractionError(RuntimeError)` | `FileTooLarge/ArtifactInvalid` | `application/dwg/extraction_service.py` |
| `OfficePdfError(RuntimeError)` | `Unavailable/Timeout/QueueFull` | `application/documents/office_pdf_preview_service.py` |
| `LibreOfficeError(RuntimeError)` | `Unavailable/Timeout/Conversion` | `infrastructure/libreoffice_converter.py` |
| одиночные | `MemoryLimitError`, `IndexWriteError`, `DatabasePoolTimeoutError`, `ArchiveError`, `PdfPageQueueFullError`, `PdfPageEncryptedError`, `DwgContractError(ValueError)`, `DwgSceneContractError(ValueError)`, `DwgArtifactContractError(ValueError)`, `InvalidScanTransitionError(ValueError)`, `ConfigError(ValueError)`, `ReleaseError(ValueError)`, `MultiWorkerUnsupportedError`, `LoginRequiredException` | 14 файлов |
| API | `ApiError(HTTPException)` (`dds_web/api_errors.py:29`) | — |

`ApiError` наследует `HTTPException` — т.е. слой API вводит исключение **поверх** фреймворка, а не поверх
домена; домен о нём не знает. Маппинг «доменное исключение → HTTP/код» размазан по роутерам.

### 6.2 Два независимых словаря кодов

| Словарь | Где | Кодов | Назначение |
|---|---|---:|---|
| `ErrorCode(StrEnum)` | `dds_web/api_errors.py:9` | **14** (`path_forbidden`, `file_not_found`, `pdf_too_large`, `pdf_encrypted`, `preview_timeout`, `memory_limit`, `archive_invalid`, `editable_unavailable`, `preview_unavailable`, `dwg_unavailable`, `dwg_not_found`, `dwg_too_large`, `dwg_timeout`, `asset_not_found`) | API-клиент/логи |
| `ScanErrorCode(StrEnum)` | `dds_core/domain/models.py:156` | **9** (`empty_file`, `corrupt`, `encrypted`, `too_big`, `timeout`, `io_error`, `index_plan_error`, `flush_loss`, `write_error`) | отчёт `scan_errors` (ADR-009) |

Пересечение по смыслу (`encrypted`, `too_big`, `timeout`) — **без единого маппинга**; нет ни функции
`scan_error_to_api_code`, ни теста на согласованность. Клиент видит два разных словаря для одной причины.

### 6.3 Покрытие API стабильными кодами — 18 %

| Метрика | Значение |
|---|---:|
| `raise HTTPException(...)` в `dds_web` | **178** |
| `raise ApiError(..., ErrorCode...)` | **39** |
| Доля кодированных отказов | **18 %** |
| Файлы без единого `ErrorCode` | `routers/dwg_scene.py` (21 `HTTPException`), `routers/imports.py` (16), `routers/settings.py` (10), `routers/database.py` (9) и др. |

Примеры «необработанных» отказов (код не выставлен, текст исключения уходит клиенту):

```python
# dds_web/routers/document_preview.py:320-321
except Exception as exc:
    raise HTTPException(status_code=500, detail=f"Ошибка рендера: {exc}") from exc
```
— одновременно: широкий `except`, утечка внутреннего текста, отсутствие `ErrorCode`, отсутствие логирования
(`raise` вместо лога), и **невозможность** отличить этот отказ на клиенте от любого другого 500.

```python
# dds_web/routers/dwg.py:146
except KeyError as exc:
    raise HTTPException(status_code=404, detail=f"Layout не найден: {layout}") from exc
```
— при том, что рядом (`:136-153`) те же ситуации маппятся в `ApiError(404, ErrorCode.DWG_NOT_FOUND)`;
внутри одного файла два стиля.

### 6.4 Широкие `except Exception` и тихие fallback'и

* 230 широких обработчиков; **172** из них никогда не перевыбрасывают.
* **112** полностью немых (нет `raise`, нет `log.*`, нет `print`).
* Топ по немым: `infrastructure/process_task_runner.py` 6, `application/index_status_service.py` 5,
  `application/tqr_resolution_service.py` 5, `application/index_plan_builder.py` 4,
  `application/secondary_scan_service.py` 4, `infrastructure/pymupdf_text_extractor.py` 4.

Примеры (тип ошибки неразличим, диагностика потеряна):

| Место | Тело |
|---|---|
| `application/index_status_service.py:268` | `except Exception: return IndexStatus(state=IndexState.EMPTY, ...)` — любая ошибка БД выглядит как «пустой индекс». |
| `application/index_status_service.py:485` | `except Exception: return set()` |
| `application/tqr_resolution_service.py:188, 192, 203, 208` | `except Exception: return []` / `return ([], [])` |
| `application/secondary_scan_service.py:132` | `except Exception: return` |
| `application/scan/scan_extract.py:87` | `except Exception: return PlanBuildOutcome(plan=None, error_code=None, ...)` — `error_code=None` при падении |
| `dds_web/routers/scan.py:600-604` | `except Exception: replay_rows = []` — SSE-replay молча теряет события |

Отдельно: `application/index_plan_builder.py:288` `except Exception: file_bytes = None` — немой fallback,
который дальше по потоку маскируется под «нет данных».

**Идеал:** базовый `DdsError(code: ErrorCodeLike, *, retryable: bool)` в домене; один `exception_handler`
в FastAPI, мапящий его в `ApiError`; прямой `except Exception` разрешён только в границах процесса
(worker/loop) и обязан логировать с `exc_info`.

---

## 7. E. Pydantic-схемы vs domain/application DTO

### 7.1 Дублирование: 22 пары (критерий — ≥75 % общих имён полей, ≥3 общих)

| # | Схема (файл:line) | Domain DTO (файл:line) | Общих полей | Расхождение |
|---|---|---|---:|---|
| 1 | `TagCardResponse` (`schemas/tags.py:28`), 29 полей | `TagCard` (`domain/tags.py:55`), 29 | **29/29** | `evidence: list[TagEvidenceResponse]` vs `tuple[TagEvidence, ...]`; `relations: list[…]` vs `tuple[…]` — tuple→list без контракта |
| 2 | `TagSearchItemResponse` (`schemas/tags.py:60`) | `TagSearchItem` (`domain/tags.py:88`) | 11/11 | совпадает полностью (чистый клон) |
| 3 | `TagEvidenceResponse` (`schemas/tags.py:8`) | `TagEvidence` (`domain/tags.py:33`) | 9/9 | клон |
| 4 | `TagRelationResponse` (`schemas/tags.py:20`) | `TagRelation` (`domain/tags.py:46`) | 5/5 | клон |
| 5 | `DocumentResponse` (`schemas/documents.py:8`) | `Document` (`models.py:394`) и `DocumentInfo` (`models.py:418`) | 7/7 + 7/7 | домен даёт defaults (`=0`, `=""`), схема требует всё — три копии, разная обязательность |
| 6 | `PageHitResponse` (`schemas/search.py:8`) | `PageHit` (`models.py:477`) | 6/6 | клон |
| 7 | `SearchResultItem` (`schemas/search.py:20`) | `SearchResult` (`models.py:533`) | 9/15 | +6 API-only флагов (`has_as`, `has_native`, `has_tqr`, `is_fd`, …) — расхождение зафиксировано в схеме, но не в домене |
| 8 | `ModuleInfoResponse` (`schemas/modules.py:8`) | `ModuleInfo` (`models.py:977`) | 6/7 | домен имеет `error_message`, которого нет в API |
| 9 | `CardEditable` (`schemas/documents.py:21`) | `EditableFileRecord` (`editable_files.py:18`) | 12/12 | **все поля схемы `X \| None = None`**, в TypedDict — обязательные non-None |
| 10 | `CardDocument` (`schemas/documents.py:37`) | `DocumentInfo`/`Document` | 6 | + `native_*`/`editable_files`, − `last_modified` |
| 11 | `HighlightBox` (`schemas/documents.py:289`) | `PageHighlight` (`models.py:1102`) | 5/5 | клон |
| 12 | `ScanStatusResponse` (`schemas/scan.py:8`) | `ScanProgress` (`models.py:695`) + `ScanProgressUpdated` (`events.py:267`) + `ScanCompleted` (`events.py:189`) | 13/17 | один ответ ↔ три доменных представления |
| 13 | `IndexStatusResponse` (`schemas/index.py:8`) | `IndexStatus` (`models.py:771`) | 10/13 | + `is_fully_indexed`, `progress_percent`, `refreshing` (вычисляемые в web) |
| 14 | `SearchSuggestionItem` (`schemas/search.py:54`) | `SearchSuggestion` (`domain/search.py:168`) | 4/6 | `id`/`label` vs `doc_id` — переименование на границе |
| … | ещё 8 пар (module/manifest, document/index_plan, tag/card-варианты) | | | |

### 7.2 Отсутствие механизма согласованности

* **Ни одного parity-теста:** во всём `tests/` нет обращений к `model_fields`, `dataclasses.fields`,
  `__annotations__` (`grep` — 0 совпадений).
* Нет генерации схем из домена и нет генерации домена из схем; нет JSON-Schema `$id`-связи.
* Итог: контракт «схема ↔ домен» поддерживается вручную, дрейф обнаруживается только в runtime —
  и только если поле реально используется в JS.

### 7.3 Optional/None-контракты

* `no_implicit_optional = true` — хорошо: неявные `None`-дефолты не пройдут.
* Но `CardEditable` (`schemas/documents.py:21-34`) делает **все** 12 полей nullable, хотя источник —
  `EditableFileRecord` с обязательными полями. Клиент вынужден проверять каждое поле; сервер при этом
  никогда не отдаёт `None` (данные из SQL `NOT NULL`). Это «ложная необязательность» — контракт хуже,
  чем данные.
* Обратный случай — `CardDocument.doc_id/file_path/file_hash/file_size/page_count/indexed_at` обязательны,
  а `last_modified` отсутствует вовсе (хотя есть в `Document`).
* `IDocumentCardRepository.document() -> dict[str, Any] | None` (`repositories.py:107`) — типизированная
  схема `DocumentCardResponse` при этом существует; граница «read-model → ответ» не типизирована.

---

## 8. F. JSON/API-граница и дрейф JS↔Python

### 8.1 Роуты

| Метрика | Значение |
|---|---:|
| всего роутов (`APIRouter`/`app` декораторы) | **78** |
| без `response_model` | **49 (63 %)** |
| возвращают bare `dict` | 21 |
| возвращают `dict[str, object]` | 8 |
| возвращают `dict[str, str]` / `dict[str, int]` | 2 / 1 |
| возвращают `Response`/`FileResponse`/`StreamingResponse` (ok) | 13 |
| с `response_model` | 29 (из них 6 всё равно аннотированы `-> dict`) |

Роуты без схемы — в основном «системные» и DWG (зарезервированный 3D-backend):
`routers/dwg_scene.py:99,148,186,236,272` (`-> dict`), `routers/dwg_assets.py:102,201,217`,
`routers/database.py:18,44,64,122`, `routers/scan.py:220,248,279,320,379,415`,
`routers/reference.py:41`, `routers/office_renderer.py:11` (`-> dict[str, object]`).
OpenAPI для них генерирует `additionalProperties: true` — т.е. **машинного контракта нет**.

### 8.2 Двойной формат SSE-конверта

| Источник | Ключ типа события | Схема |
|---|---|---|
| `Event.to_dict()` (`dds_core/domain/events.py:83`) | `"event_type"` | общий dict, 6 полей + переопределения |
| SSE snapshot (`dds_web/routers/scan.py:562-580`) | `"event"` | 15 полей, собрано вручную |
| SSE replay (`routers/scan.py:596-601`) | `"event"` (вставляется поверх `payload`) | зависит от содержимого БД |
| SSE gap (`routers/scan.py:628-635`) | `"event": "gap"` | `dropped`, `from_seq`, `to_seq` |
| SSE warning (`routers/scan.py:680-700`) | `"event": "warning"` | `message`, `severity` |

Пять разных форм в одном потоке, ни одна не описана моделью. JS читает их через `JSON.parse` без валидации
(`dds_web/static/js/sse.js`, контракт-тест `tests/js/sse_contract.test.mjs:41-52` строит payload руками:
`{ event: "gap", dropped: 5 }`).

### 8.3 Что реально проверяется на дрейф

| Проверка | Сила |
|---|---|
| `tests/test_openapi_contract.py` | только `securitySchemes` + наличие `security` у приватных операций (2 теста). **Схемы ответов не сверяются.** |
| `tests/js/*.test.mjs` | regex/подстрочный поиск по исходникам JS (`native_switch_contract.test.mjs:11-25`), поведение `dds_api.js` в `vm` (`tests/js/check_dds_api.js`). **Имён полей Python-ответов не сверяют.** |
| `tests/test_frontend_bundle_manifest.py` | владение файлами бандла, `node --check`, `debugger`-запрет. Не про типы. |
| `tests/test_documents_api_contracts.py` | статус-коды и байты ответов; DTO подменяются `SimpleNamespace` (напр. `:240-256`), т.е. **сами тесты не типизированы и дрейф не ловят**. |
| Генерация типов из OpenAPI | **отсутствует** (нет `openapi-typescript`, нет `.d.ts`, нет TS вообще) |
| `schemas/dwg_scene.schema.json` + `tools/check_scene_schema.py` | свежесть JSON-Schema и констант; **типы Python из схемы не генерируются** (`dwg_scene_contract_generated.py`: 0 TypedDict) |

**Идеал:** `response_model` на 100 % роутов (или явный `-> PydanticModel`); экспорт OpenAPI в CI-артефакт;
генерация `.d.ts`/JSDoc из OpenAPI + `tsc --noEmit` в CI; SSE-конверт как Pydantic-модель + фейковый
event-фид в тестах; parity-тест «поля схемы == поля домена» для 22 пар из §7.

---

## 9. G. mypy: конфиг, покрытие, качество

### 9.1 Что включено (и это хорошо)

```toml
# pyproject.toml
warn_unused_configs = true; warn_redundant_casts = true; warn_unused_ignores = true
no_implicit_optional = true; check_untyped_defs = true; disallow_untyped_defs = true
show_error_codes = true; explicit_package_bases = true; namespace_packages = true
[[tool.mypy.overrides]] module = "dds_core.domain.*" → disallow_any_generics = true
```

`disallow_untyped_defs` реально соблюдается: `dds_web` — 0 нетипизированных def, `dds_core` — 20 в одном
вендоренном файле. Домен чист от bare generics (0 против 192 снаружи). Это сильная база.

### 9.2 Пробелы

| Пробел | Факт | Влияние |
|---|---|---|
| **`tests` не проверяются** | канон `mypy dds_core dds_web tools` (AGENTS.md, `.vscode/tasks.json:125-130`, CI `code-quality.yml`); `mypy tests` → **949 ошибок** | 525 нетипизированных def, 232 `arg-type` (тесты передают `SimpleNamespace` вместо `SystemDeps`), 12 мёртвых `type: ignore` |
| `follow_imports = "silent"` | глобально | модули, не переданные явно, не проверяются; при точечном запуске (`mypy dds_web/routers/x.py`) контракты зависимостей читаются без проверки |
| `ignore_missing_imports = true` глобально | вместо точечных override'ов (`fitz.*`) | любой отсутствующий пакет → `Any` без предупреждения |
| pre-commit-mypy без runtime-зависимостей | `.pre-commit-config.yaml:162-173`: `additional_dependencies: [pydantic, types-PyYAML]` — **FastAPI, PyMuPDF, httpx, PyYAML-стабы только** | в commit-gate `fastapi.*`, `pymupdf` → `Any`; роутеры фактически не типизируются. CI ставит `requirements-dev.txt` — там проверка полнее. Гейт слабее CI. |
| версии mypy расходятся | `requirements-dev.txt`: `mypy>=1.13.0`; pre-commit: `v1.13.0`; `.venv`: **2.3.1** | разное поведение диагностик между локалью/хуком/CI |
| `pyright` настроен, но не запускается | `[tool.pyright] include = [... "tests"]`, `typeCheckingMode = "basic"`; pyright **не установлен** в `.venv` и **не вызывается** ни в CI, ни в pre-commit | конфиг декоративен; `basic` всё равно не ловит unknown-типы |
| `disallow_any_generics` только домен | `--disallow-any-generics` по всему → **192 ошибки в 75 файлах**; 39 bare-аннотаций (`: dict`, `-> dict`, `-> tuple`) вне домена | bare generics = неявный `Any` в инфраструктуре и web |
| не включено | `warn_return_any`, `disallow_any_explicit`, `no_implicit_reexport`, `strict_equality`, `disallow_subclassing_any`, `disallow_untyped_calls` | `--strict` → **277 ошибок** (27 % файлов), из них **36 `no-any-return`** — реальные утечки `Any` в аннотированные возвраты |

### 9.3 «Скрытые» ошибки, которые текущий конфиг не видит (примеры из `--strict`)

| Место | Диагностика | Почему важно |
|---|---|---|
| `dds_web/security.py:230` | `Returning Any from function declared to return "bool"` | `_scope_is_https` — проверка HTTPS-редиректа; `Any` из `scope.get("headers")` |
| `dds_core/application/tag_lookup_service.py:35` | `Returning Any ... "tuple[list[TagSearchItem], int]"` | тот самый `getattr`-проброс (`:34`) |
| `dds_core/application/search/engine.py:408` | `Returning Any ... "tuple[list[SearchResult], int]"` | `getattr(self._backend, "search_with_count")` (`:407`) |
| `dds_core/application/module_loader.py:343,630` | `Returning Any ... "IModule"` / `"type"` | загрузка сторонних модулей — граница доверия |
| `dds_core/infrastructure/dwg_asset_renderer.py:34`, `domain/identifier_extraction.py:155` | `Returning Any` | числовые/байтовые результаты |
| 29 × `attr-defined` | `Module "dds_core.domain.interfaces" does not explicitly export attribute "IDatabase"` (11 файлов), `"DWG_SCENE_*_VERSION"` из `dds_core.domain.dwg_scene` (3 файла), `ArchiveError` из `archive_service` | `interfaces.py` держится на неявном re-export (`# noqa: F401` без `X as X`/`__all__`); `no_implicit_reexport` сразу вскроет контракт |

---

## 10. H. Migration/serialization-контракты (schema v36)

### 10.1 v36: view вместо таблицы

```sql
-- dds_core/infrastructure/database.py:762-770
CREATE VIEW IF NOT EXISTS document_native_files AS
SELECT doc_id, file_path, extension, file_size, match_kind, confidence, updated_at
FROM document_editable_files WHERE is_primary = 1
```
+ три `INSTEAD OF`-триггера (`:774-812`): INSERT подменяет primary-строку, DELETE/UPDATE транслируются
в `document_editable_files`. Миграция 36 (`:2005-2030`) сначала backfill'ит legacy native-строки, затем
`DROP TABLE`, создаёт view, и делает это идемпотентно относительно «уже view» (`:2047-2062`).

### 10.2 Расхождение контрактов

| Объект | Полей | Набор |
|---|---:|---|
| view `document_native_files` | **7** | `doc_id, file_path, extension, file_size, match_kind, confidence, **updated_at**` |
| `NativeFileRecord` (`domain/editable_files.py:9`) | **6** | без `updated_at` |
| `EditableFileRecord` (`domain/editable_files.py:18`) | **12** | + `id, file_name, role, variant, is_primary` |

* `updated_at` присутствует в view, но **не смоделирован ни одним доменным типом** — поле-сирота.
* `NativeFileRecord` — **проекция с потерями** относительно editable-строки (нет `role/variant/id`), и это
  нигде не зафиксировано (нет комментария, нет теста соответствия «view-колонки ↔ поля Record»).
* `replace_all` пишет `list[tuple[Any, ...]]` в **view** (INSERT-триггер), т.е. write-путь идёт через
  compatibility-объект, а read-путь (`for_doc`, `for_docs`) селектит 6 колонок явно —
  случайное изменение порядка колонок в view не поймает ни mypy, ни тест.

### 10.3 P0: реализация `archive_for_doc` не соотвествует ни протоколу, ни вызывающему

```python
# dds_core/domain/editable_files.py:69
def archive_for_doc(self, doc_id: str) -> tuple[Any, ...] | None: ...

# dds_core/infrastructure/sqlite_editable_file_repository.py:36-44
def archive_for_doc(self, doc_id: str) -> tuple | None:
    rows = self._db.execute(
        "SELECT file_path FROM document_editable_files "
        "WHERE doc_id = ? AND extension IN ('.zip','.7z','.rar') "
        "AND role IN ('archive','primary_native') ORDER BY is_primary DESC, id LIMIT 1",
        (doc_id,))
    return NativeFileRecord(*rows[0]) if rows else None      # ← 1 колонка, 6 полей

# dds_web/routers/document_preview.py:348-352
record = repo.archive_for_doc(doc_id) ...
path = resolve_runtime_path(deps, str(record[0]))           # ← ожидает кортеж
```

**Проверено исполнением** (in-memory SQLite, строки созданы, FK удовлетворены):

```
archive_for_doc RAISED: TypeError NativeFileRecord.__new__() missing 5 required positional
arguments: 'file_path', 'extension', 'file_size', 'match_kind', and 'confidence'
```

Почему не поймано:
1. `NativeFileRecord` — `NamedTuple`, т.е. подтип `tuple`; возврат `NamedTuple(*row)` **проходит**
   проверку типа `-> tuple | None`. `tuple` без параметров = `tuple[Any, ...]` ⇒ конструктор с `*Any`
   валиден для mypy при любой арности.
2. `tuple | None` (bare generic) вне `dds_core.domain.*` — `disallow_any_generics` не применяется (§9.2).
3. Эндпоинт `/api/documents/{doc_id}/editable/archive/tree` объявлен с `include_in_schema=False`
   (`document_preview.py:329-331`) и **не покрыт ни одним тестом** (`grep 'archive/tree' tests/` — 0).
4. Вызывающий код обёрнут в `try/except HTTPException` (`:353-356`), `TypeError` не перехватывается →
   необработанный 500.

**Условие срабатывания:** native-файл существует и не является архивом; в `document_editable_files` есть
строка с `role IN ('archive','primary_native')` и расширением `.zip/.7z/.rar`, но `is_archive(native_path)`
= false. Т.е. это не «теоретический» путь, а штатная ветка «у документа есть архив, а native — не архив».

---

## 11. Сводная таблица приоритезированных мер

| Приоритет | ID | Проблема | Доказательство | Действие (идеальное состояние) |
|---|---|---|---|---|
| **P0** | P0-1 | `archive_for_doc` → `TypeError`; эндпоинт отдаёт 500 | `sqlite_editable_file_repository.py:36-44` vs `editable_files.py:69` vs `document_preview.py:348-352`; воспроизведено | Вернуть `str | None` (или `ArchiveRecord`), убрать `NativeFileRecord(*row)`; добавить тест на эндпоинт. Впредь: read-row = `NamedTuple`/dataclass, но **не** `tuple[Any, ...]` |
| **P1** | P1-1 | Тесты вне mypy: 949 ошибок | `mypy tests` 949/129 файлов; CI `code-quality.yml:110`; 525 untyped def | Добавить `tests` в канон mypy; включить `disallow_untyped_defs` и там; разбить на 3–4 PR по файлам; `exclude` для `smoke/`/`benchmarks/` |
| **P1** | P1-2 | `getattr(deps, …)` поверх типизированных dataclass — 67 мест | `routers/database.py:26-38,51-58,72,82-100,110-133`; `document_preview.py:347,362`; поля объявлены `context.py:233-314` | Удалить `getattr`, обращаться к полям напрямую (`deps.database_mode`), `None`-ветки — явным `if`. Запретить `getattr(deps,` правилом ревью/`ruff`-plugin |
| **P1** | P1-3 | Неполные Protocol: `IEventBus` без `get_queue_stats`, `IDatabase` без `iter_rows` | `event_bus.py` (Protocol, 5 методов) vs `infrastructure/event_bus.py:450`; `system.py:128,131,279-286`; `database.py:14` vs `sqlite_adapter.py:306`; `sqlite_tag_repository.py:672,984` | Дополнить протоколы; удалить `_EventBusWithStats` и `hasattr`/`getattr`-фолбэки; добавить тест «impl ⊇ Protocol» (AST-сверка, как в этом аудите) |
| **P1** | P1-4 | `object`-типизированные зависимости и швы | `context.py:314`; `api_context_factory.py:55`; `document_preview.py:150-161`; `scan_orchestrator.py:1154-1156`; `modules.py:316`; `module_lifecycle.py:334` | Заменить на `OfficePdfPreviewService \| None`, `Future[NativePreview]`, `IEventBus \| None`, `IScanEventStore \| None`, `Callable[[int,int],None] \| None`; убрать 4 `type: ignore` |
| **P1** | P1-5 | 165 tuple-row в контрактах | `repositories.py:17-25,58,96-118`; `editable_files.py:47-71`; `document_set.py:56` | Ввести read-row dataclass/NamedTuple на каждый SELECT; `replace_all(rows: list[EditableWriteRow])` вместо `list[tuple[Any, ...]]` |
| **P1** | P1-6 | 22 дубля Pydantic ↔ domain, 0 parity-тестов | `schemas/tags.py:28` ≡ `domain/tags.py:55` (29/29); `schemas/documents.py:8` vs `models.py:394/418`; `CardEditable` vs `EditableFileRecord` | Выбрать одно из: (а) `response_model` = доменный dataclass (`from_attributes`), (б) генерация схем из домена, (в) parity-тест на `model_fields` для каждой пары |
| **P1** | P1-7 | 63 % роутов без `response_model`; двойной SSE-формат | 49/78; `routers/scan.py:562-580` vs `events.py:83`; `routers/dwg_scene.py:99,148,186,236,272` | `response_model`/`-> Model` на всех JSON-роутах; SSE-конверт — Pydantic-модель + единый ключ `event`; тест-фикстура потока |
| **P1** | P1-8 | 18 % отказов с `ErrorCode`; два несвязанных словаря кодов | 178 `HTTPException` vs 39 `ApiError`; `api_errors.py:9` (14 кодов) vs `models.py:156` (9 кодов); `document_preview.py:320` | Базовый `DdsError(code)`; один handler; маппинг `ScanErrorCode ↔ ErrorCode` + тест; запрет `HTTPException` в роутерах кроме 401/403-обёрток |
| **P1** | P1-9 | JSON-Schema сцены без Python-типов | `schemas/dwg_scene.schema.json`; `dwg_scene_contract_generated.py` (0 TypedDict); `domain/dwg_scene.py` 27 `Any` | Генерировать TypedDict из `dwg_scene.schema.json` в `generate_scene_contract.py`; `dwg_scene.py` и кодек — на этих типах |
| **P2** | P2-1 | mypy-конфиг ослаблен (`follow_imports=silent`, глобальный `ignore_missing_imports`) | `pyproject.toml:158-166` | `follow_imports="normal"`; `ignore_missing_imports=false` + только `fitz.*` override |
| **P2** | P2-2 | pre-commit mypy без FastAPI → всё `Any` в гейте | `.pre-commit-config.yaml:162-173` | `language: system` + запуск `.venv/bin/mypy` (как в CI), либо `additional_dependencies: [-r requirements.txt]` |
| **P2** | P2-3 | `disallow_any_generics` только в домене: 192 ошибки снаружи | `pyproject.toml:238-241`; `--disallow-any-generics` → 192/75 | Распространить на `dds_core.*`, `dds_web.*`; поэтапно (по пакетам), начиная с `infrastructure` |
| **P2** | P2-4 | Не включены `warn_return_any`, `no_implicit_reexport`, `strict_equality`, `disallow_untyped_calls` → `--strict` 277 ошибок | 36 `no-any-return` (`security.py:230`, `tag_lookup_service.py:35`, `engine.py:408`, `module_loader.py:343,630`), 29 `attr-defined` (`interfaces.py` re-exports) | Включить поэтапно: сначала `warn_return_any` (36 правок), затем `no_implicit_reexport` + `__all__` в `interfaces.py` |
| **P2** | P2-5 | pyright настроен, но не запускается | `pyproject.toml:216-233`; нет в `requirements-dev.txt`, нет в CI | Либо добавить job `pyright` (strict для `dds_core/domain`), либо удалить секцию как мёртвую |
| **P2** | P2-6 | 112 немых `except Exception` | топ: `process_task_runner.py` 6, `index_status_service.py` 5 (`:93,268,323,341,485`), `tqr_resolution_service.py` 5 (`:62,188,192,203,208`) | `logger.warning(..., exc_info=True)` или сужение типа; запрет `except Exception` без лога (кастомное ruff-правило/`BLE`-плагин) |
| **P2** | P2-7 | JS↔Python дрейф ловится только regex'ами по исходникам | `tests/js/native_switch_contract.test.mjs:11-25`; `tests/js/check_dds_api.js`; `test_openapi_contract.py` (2 теста) | Экспорт OpenAPI в CI + `openapi-typescript` → `.d.ts` + `tsc --noEmit`; контракт-тесты на имена полей из схемы |
| **P2** | P2-8 | `revision_sort_key(value: Any) -> tuple[object, ...]` + вызов generic-alias во время выполнения | `domain/document_set.py:13-19` (`tuple(...)` over generator) | `value: object` / `str`, возврат `tuple[int | str, ...]`, обычный `tuple(...)` |
| **P2** | P2-9 | `ModuleConfig.parameters: dict[str, object]` + `default_factory=dict[str, Any]`; `get() -> object` | `models.py:861-864` | `dict[str, object]`, фабрика `dict`, `get(key, default: object) -> object` оставить, добавить типизированные `get_int/get_bool` |
| **P3** | P3-1 | Мёртвый `_T` в `interfaces.py:170` | класс переехал в `scanning.py:8` | Удалить (и docstring-блок о `_T` из `interfaces.py:104-118`) |
| **P3** | P3-2 | 0 аннотаций вариативности; 7 разных `_T` | `scanning.py:278-283` и др. | `_T_co = TypeVar("_T", covariant=True)` для return-only параметров; свести дубли `_T` к одному модулю |
| **P3** | P3-3 | 20 нетипизированных def в `acadctb.py` | `acadctb.py:122,178,185,290,668,777` | Явный `# mypy: ignore-errors` в шапке (осознанная изоляция вендорного порта) вместо тихого прохода |
| **P3** | P3-4 | 4 копии дерева `.release-1.2.*` (~115 МБ) в рабочем каталоге | `du -sh` 28–29 МБ ×4; `.gitignore:131` | Удалить/держать вне репозитория: любые `grep`-аудиты дают 5× дубли контрактов |
| **P3** | P3-5 | 7 Protocol без `runtime_checkable` при том, что `isinstance` — рабочий приём | `tags.py:102`, `search.py:230`, `archive_readers.py:39`, `scan_pipeline_ports.py:8`, `auth_service.py:29`, `context.py:50,508` | Привести к одному правилу: либо все контракты `runtime_checkable`, либо `isinstance` по Protocol запрещён |
| **P3** | P3-6 | 12 мёртвых `type: ignore` в тестах | `mypy tests` ⇒ 12 `unused-ignore` | Следствие P1-1; после включения тестов в mypy — удалить |
| **P3** | P3-7 | `_cached_payload(key: tuple[object, ...]) -> tuple[dict, bool] | None` | `dds_web/routers/dwg.py:196` | `tuple[dict[str, object], bool]` |

---

## 12. Приоритетный план (порядок исполнения)

1. **P0-1** — исправить `archive_for_doc` + тест на `/editable/archive/tree`. (полдня)
2. **P1-2** — снять `getattr(deps, …)` в 6 роутерах (database, document_preview, scan, documents, search, dwg) — механическая правка, сразу вскроет ошибки wiring. (1 день)
3. **P1-3** — дополнить `IEventBus`/`IDatabase`/`ITagRepository`, удалить обходы `hasattr`/`_EventBusWithStats`/`getattr`-фолбэки. (1–2 дня)
4. **P1-4** — заменить `object` на реальные типы в 6 местах, убрать 4 `type: ignore`. (0.5 дня)
5. **P1-1** — включить `tests` в mypy: сначала `--follow-imports=skip`-эквивалент через overrides для `smoke/`, затем пофайловый `disallow_untyped_defs`. (3–5 дней, параллелизуемо)
6. **P1-5 / P1-6 / P1-7 / P1-8** — контрактный рефакторинг: row-DTO, генерация/parity схем, `response_model` на всех роутах, `DdsError` + единый handler. (2–3 недели)
7. **P2-1…P2-4** — ужесточение mypy по одному флагу за PR, с бюджетом ошибок. (2 недели)
8. **P3** — гигиена.

---

## 13. Воспроизведение

```sh
# канон (проходит)
.venv/bin/mypy dds_core dds_web tools

# пробелы
.venv/bin/mypy --no-incremental tests                       # 949 errors / 129 files
.venv/bin/mypy --no-incremental --strict dds_core dds_web tools        # 277 errors / 111 files
.venv/bin/mypy --no-incremental --disallow-any-generics dds_core dds_web tools  # 192 errors / 75 files

# P0-1 (runtime-проба; NOT NULL/FK-строки создаются через DatabaseManager)
.venv/bin/python - <<'PY'
import tempfile, os
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_editable_file_repository import SqliteEditableFileRepository
db = SQLiteAdapter(os.path.join(tempfile.mkdtemp(), "t.db")); DatabaseManager(db).ensure_all()
db.execute_write("INSERT INTO documents (doc_id,file_path,file_hash,file_size,page_count,indexed_at,last_modified)"
                 " VALUES ('d1','/x/a.pdf','h',1,1,'now','now')")
db.execute_write("INSERT INTO document_editable_files (doc_id,file_path,extension,role,variant,is_primary,"
                 "file_size,match_kind,confidence,updated_at) VALUES ('d1','/x/a.zip','.zip','archive','',0,10,'name',0.5,'2026')")
try: SqliteEditableFileRepository(db).archive_for_doc("d1")
except TypeError as e: print("RAISED:", e)   # missing 5 required positional arguments
PY
```

---

## 14. Оговорки аудита

* Счётчики — по **рабочему дереву** `bd85215` + незакоммиченные изменения; `.release-1.2.*` исключены.
* «Untyped def» включает lambdas-free только именованные функции; `self`/`cls` не требуют аннотации.
* `Any` в тестах (88) и `tools` (117) учтён, но не влияет на runtime-контракты.
* Всё, кроме P0-1, — статический анализ; P0-1 подтверждён исполнением.
* Код в ходе аудита **не изменялся**; создан только этот отчёт.
