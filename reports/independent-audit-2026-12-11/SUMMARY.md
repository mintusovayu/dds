# Независимый аудит DDS — сводка

Дата: 2026-12-11. Рабочее дерево авторитетно; аудит выполнялся независимыми
подагентами и ведущим агентом read-only, затем выборочное устранение.

## Отчёты

- [architecture.md](architecture.md) — архитектура, унификация, native/editable,
  PDF pipeline, DI, guardrails, документация.
- [typing.md](typing.md) — типизация, Protocol/DTO, Any/getattr, error taxonomy,
  API-контракты.
- [tests.md](tests.md) — инвентаризация тестов, coverage, CI, изоляция,
  контрактное покрытие, guardrails тестов.
- [performance-cleanliness.md](performance-cleanliness.md) — чистота кода,
  производительность, кэши, SQL-планы, мёртвый код.
- [inventory.json](inventory.json) — машинные метрики AST.
- [pytest-full.log](pytest-full.log) — baseline полного прогона.
- [coverage.json](coverage.json) — baseline coverage.

## Ключевые подтверждённые находки

### P0

1. `SqliteEditableFileRepository.archive_for_doc` распаковывал 1-колоночный
   `SELECT file_path` в 6-полевой `NativeFileRecord` → `TypeError`; endpoint
   `/editable/archive/tree` мог отдавать 500. Подтверждено runtime-пробой.
2. CI unit-job запускал Chromium-E2E `test_supervisor_playwright` без
   `playwright install`; bundle-test жёстко требовал `.venv/bin/python`.

### P1

- `ScanOrchestrator` — god-класс (1238 LOC, 31 метод).
- Циклические импорты и приватные символы между DWG-роутерами.
- Мутабельные кэши в `routers/dwg.py`; `_META_CACHE` без byte-cap и не используется.
- Wrapper-детектор видел 29 из 36 шимов; production импортировал
  `application.search_cursor`.
- `IEventBus`/`IDatabase` были неполны → `hasattr`/`getattr`-обходы.
- `getattr(deps, ...)` в роутерах поверх аннотированных frozen-dataclass.
- 63 % JSON-роутов без `response_model`; 178 `HTTPException` против 39 `ApiError`.
- Pydantic ↔ domain: 22 пары-дубля без parity-тестов.
- Unix-socket рендера без timeout/cap; popularity `record_query` в request-path.
- Coverage gate 80.02/68.62 при порогах 80/68 — почти без запаса.
- Тесты вне mypy; глобальный monkeypatch `asyncio.run`; smoke зависит от порядка.
- `docs/architecture.md` устарел; docs-consistency падал и не был в CI.

## Что уже устранено в этой итерации

- Исправлен `archive_for_doc` + regression-тест endpoint.
- Chromium-E2E перенесён в `tests/smoke/`; восстановление env/класса;
  bundle-test использует `sys.executable`.
- Socket-клиент получил deadline, cap кадра и timeout `wait_closed`; добавлены
  тесты timeout/oversize.
- `record_query` перенесён в FastAPI `BackgroundTasks`.
- Удалён мёртвый `_check_pixmap_limits`; render-worker проверяет encryption.
- `getattr(deps, …)` заменён прямыми полями в ключевых роутерах.
- `IEventBus.get_queue_stats` и `IDatabase.iter_rows` добавлены в контракты;
  удалены `hasattr`/локальный `_EventBusWithStats`/`getattr`-fallback.
- `OfficePdfPreviewService` типизирован вместо `object`; убраны 3 `type: ignore`.
- Ужесточены/расширены architecture guardrails: wrapper-детектор 36, SQL
  рекурсивный, новые бюджеты, dynamic budget ratchet.
- `check_no_sql_in_contracts` теперь рекурсивно сканирует `domain/`.
- docs-consistency и SQL/deprecation/module checks подключены к CI/pre-commit.
- Исправлены vulture-находки и docs-consistency (2 timeout-ключа).
- Обновлены ADR-039/индекс ADR-040.

## Остающийся долг (не блокирует аудит, требует отдельных циклов)

- Разбиение `ScanOrchestrator`, `database.py`, `models.py`.
- Полная миграция 36 compatibility-shim и публичных `native_*` схем.
- 165 tuple-row контрактов, 22 Pydantic/domain-дубля, 63 % роутов без
  `response_model`, единый `DdsError`.
- 112 «немых» `except Exception`, широкая оптимизация кэшей/индексов.
- Включение tests в mypy, устранение глобального monkeypatch asyncio,
  изоляция smoke, повышение coverage-запаса.
- `testdata/` 2.4 ГБ не в git; корпуса/DWG skipif.

## Проверки после устранения

- Full pytest: **1798 passed, 4 skipped** (`pytest-after-v37.log`).
- Coverage: **80.03% line / 68.67% branch** — PASS
  (`coverage-after-v37.json`).
- Schema v37: covering index `documents(last_modified, doc_id)` for date sorts.
- ruff / mypy / lint-imports / quality runner / vulture / markdown /
  docs-consistency — PASS.

## Коммиты

- `6469f4a` — docs(audit): отчёты независимого аудита.
- `4fd25fc` — refactor: унификация editable-модели и усиление
  архитектурных/тестовых контрактов, P0/P1-исправления.
- `3714364` — perf(db): covering index `documents(last_modified, doc_id)`,
  schema v37.

## Дополнительная итерация (round 3)

- Устранён цикл DWG-роутеров: общие хелперы и bounded mesh/payload
  кэши вынесены в `dds_web/routers/dwg_common.py`; `dwg.py` больше не
  импортирует subrouters через `# noqa: E402`, `dwg_assets`/`dwg_scene`
  не импортируют приватные символы из `dwg.py`.
- Удалён мёртвый `_extract_impl` и `_META_CACHE`.
- Добавлен schema v37 covering index `documents(last_modified, doc_id)`.
- Full pytest после изменений: см. `pytest-after-v37.log`.

## Удаление compatibility-обёрток (round 4)

- Удалены все **36** legacy wrapper-модулей в `dds_core/application/`.
- Все внутренние импорты tests/tools переведены на canonical-пути.
- Architecture guard теперь требует 0 wrapper-модулей;
  docs и ADR-039 обновлены.
- Full pytest: **1798 passed, 4 skipped**.
- Coverage: **80.10% line / 68.73% branch**.

- `8279ed2` — удаление 36 compatibility-wrapper-модулей.
- Full pytest после удаления wrappers: **1798 passed, 4 skipped**.
- Coverage после удаления wrappers: **80.10% line / 68.73% branch**.

## Унификация схем/DTO (round 6)

- `CardEditable` наследует `EditableFileResponseItem` — поля больше не дублируются.
- `DocumentInfo` — named subclass `Document`, без второго набора полей.
- Добавлены parity-тесты `tests/test_schema_parity.py`.
- Full pytest: **1801 passed, 4 skipped**.
- Coverage: **80.07% line / 68.70% branch**.

## DWG cache в application-слое (round 8)

- Bounded mesh/payload LRU вынесен из `dds_web/routers/dwg_common.py`
  в `dds_core/application/dwg/scene_cache.py` (`DwgSceneCache`).
- Добавлены тесты eviction по entries/bytes и clear/stats.
- Full pytest: **1803 passed, 4 skipped**.
- Coverage: **80.13% line / 68.79% branch**.

## Cache cleanup/registry optimizations (round 9)

- `DiskRenderCache`: убран O(n) full scan на каждый `put`; cleanup
  запускается только при превышении byte budget; lock registry
  освобождает записи после последнего ожидающего.
- `OfficePdfPreviewService`: prune каталога выполняется не на каждую
  конвертацию, а по счётчику (каждые 8 stores); добавлен init счётчика.
- Regression: `tests/test_disk_render_cache.py`, `test_cache_metrics.py`,
  `test_office_pdf_preview_service.py`.
- Full pytest: **1803 passed, 4 skipped**.
- Coverage: **80.12% line / 68.75% branch**.

## Batch/import performance (round 10)

- `SqliteIdentifierIndexer` больше не делает 4 write-запроса на документ:
  удаления/вставки/FT- rebuild выполняются пакетно на chunk.
- `TqrRegistryImporter` пишет все строки листа и сброс resolutions
  одной транзакцией `execute_write_many`.
- `DiskRenderCache` cleanup привязан к byte budget, lock registry
  освобождает записи.
- `OfficePdfPreviewService` prune выполняется по счётчику stores.
- Full pytest: **1804 passed, 4 skipped**.
- Coverage: **80.12% line / 68.76% branch**.

## Typed system/readiness responses (round 11)

- `/healthz`, `/readyz` и `/system/office-renderer` получили Pydantic
  response-модели вместо `dict`.
- `ReadyResponse`/`HealthResponse`/`OfficeRendererStatusResponse`
  находятся в `dds_web/schemas/system.py`.
- Full pytest: **1804 passed, 4 skipped**.
- Coverage: **80.13% line / 68.74% branch**.

## Typed scan responses (round 12)

- Добавлены Pydantic-модели для `/scan/cancel`, `/scan/refresh-metadata`,
  `/scan/errors/stats`, `/scan/{id}/errors`, delete-errors и `/metrics`.
- Убраны неструктурированные `dict`-ответы на этих JSON-маршрутах.
- Full pytest: **1804 passed, 4 skipped**.
- Coverage: **80.16% line / 68.74% branch**.

## Scan state через repository (round 13)

- `DirectoryScanProducer` больше не пишет `UPDATE scan_state` напрямую.
- `IScanStateRepository.set_total_files()` + SQLite-реализация.
- `ScanPipeline` принимает optional `scan_state_repository`; orchestrator
  передаёт его, тестовые конструкторы без репозитория сохраняют старое
  поведение без записи.
- Удалён legacy allowlist для `scan/scan_directory.py` в architecture guard.
- Full pytest: **1804 passed, 4 skipped**.
- Coverage: **80.17% line / 68.75% branch**.

- Добавлен `tests/test_app_factory.py` для multi-worker uvicorn target
  (`dds_web.app_factory`).

## Test isolation without global monkeypatch (round 14)

- Удалён глобальный monkeypatch `asyncio.run`/`Runner.run` из
  `tests/conftest.py`.
- Smoke-тесты детерминированно запускаются последними через
  `pytest_collection_modifyitems`; unit/integration не видят
  оставшийся Playwright event loop.
- Устранена реальная утечка env из `test_db_recovery`:
  `DDS_DB_PATH_OVERRIDE`, `DDS_ORIGINAL_DB_PATH`,
  `DDS_DB_DEGRADED_REASON`, `DDS_RECOVERY_SOURCE` восстанавливаются
  через `monkeypatch`.
- Full pytest: **1805 passed, 4 skipped, 8 warnings**
  (было 14 warnings).
- Coverage: **80.18% line / 68.75% branch**.

## Scan finalization extraction (round 15)

- Post-scan side effects вынесены в `ScanFinalizationService`
  (`remove_missing_documents`, identifier rebuild, terminal events,
  tag/suggestion rebuild).
- `ScanOrchestrator` уменьшился с 1238 до 1104 LOC; compatibility
  delegates сохранены для тестов и run-loop.
- В domain добавлен `IScannedPipeline`; Protocol больше не объявлен
  в application.
- Full pytest: **1805 passed, 4 skipped, 8 warnings**.
- Coverage: **80.20% line / 68.75% branch**.

## Typed telemetry/connection/alerts (round 17)

- `/system/connection`, `/system/alerts`, `/telemetry/events` получили
  Pydantic response-модели.
- `TelemetryEventsResponse.stats` использует `Mapping`, чтобы не
  ломать инвариантность `dict`.
- Full pytest: **1805 passed, 4 skipped**.
- Coverage: **80.21% line / 68.75% branch**.

## Secondary scan coordinator (round 18)

- Ownership/lock/lease/cache вторичной фазы вынесены в
  `SecondaryScanCoordinator` (`scan_secondary.py`).
- `ScanOrchestrator` уменьшился с 1104 до 1036 LOC, число методов —
  32 → 29.
- В domain добавлен `ISecondaryLease`; coordinator не использует `Any`.
- Full pytest: **1805 passed, 4 skipped, 8 warnings**.
- Coverage: **80.20% line / 68.69% branch**.

## Release 1.3.4

- `APP_VERSION`/`pyproject.toml` → 1.3.4.
- Release archive built and verified:
  `dist/dds-1.3.4.zip`, 1079 files.
- `tools/target_prepare_windows.ps1` expected release SHA обновлён.

## Final audit state (round 20)

- Full pytest: **1805 passed, 4 skipped, 8 warnings**.
- Coverage: **80.20% line / 68.69% branch**.
- `ruff`, `mypy` (383 files), quality runner, vulture, markdown,
  architecture guard — passed.
- Release `1.3.4` built/verified; target bundle
  `dist/dds-1.3.4-target-deploy.zip` собран и проверен `unzip -t`.
- Ключевые исправления: P0 archive fallback, schema v37, DWG
  cache в application, scan_state repository, batch identifier/TQR,
  typed scan/system/readiness contracts, scan finalization/secondary
  coordinators, test isolation без глобального monkeypatch.
- Остающийся долг: admin/status-часть ScanOrchestrator, 165 tuple-row
  контрактов, error taxonomy (`HTTPException` vs `ApiError`), mypy для
  тестов, startup DDL-транзакции и O(n)-обходы части кэшей.

## Typed delete/suggest responses (round 21)

- `DELETE /documents/{doc_id}` → `DeleteDocumentResponse`.
- `GET /search/suggest/stats` → `SearchSuggestStatsResponse`
  (`RootModel[dict[str, int]]`).
- Full pytest: **1805 passed, 4 skipped, 8 warnings**.
- Coverage: **80.21% line / 68.69% branch**.

## Unified ApiError for all router raises (round 22)

- `HTTPException(...)` больше не поднимается ни в одном router;
  заменён на `ApiError`.
- `ApiError` выводит стабильный `code` из HTTP-статуса
  (400/401/403/404/409/413/422/429/500/503/504).
- Явные специализированные коды (`path_forbidden`, `preview_unavailable`,
  `dwg_timeout` и т.п.) сохранены.
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.23% line / 68.70% branch**.

## Batched core index DDL (round 23)

- Общие document-индексы вынесены в `schema_indexes.py` и создаются
  одним `execute_write_many` (вместо 9 отдельных транзакций).
- `database.py` уменьшился с 2218 до 2180 LOC, module budget PASS.
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.23% line / 68.70% branch**.

## Zero HTTPException raises in web layer (round 24)

- `raise HTTPException(...)` больше не встречается в `dds_web` и
  `dds_core`; все API/dependency/page-ошибки идут через `ApiError`.
- `ApiError` поддерживает `headers`; handler объединяет их с
  `X-Correlation-ID`.
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.23% line / 68.69% branch**.

## Typed database responses (round 25)

- `/database/health`, `/database/restore/candidates`, `/database/restore`,
  `/database/backup` получили Pydantic response-модели с `extra="allow"`
  для диагностических ключей.
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.24% line / 68.70% branch**.

## Typed reference metadata (round 26)

- `/filters/metadata` → `ReferenceMetadataResponse` с
  `objects`/`disciplines`/`document_types` (alias `documentTypes`).
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.25% line / 68.69% branch**.

## Application no longer depends on IDatabase (round 27)

- `ScanOrchestrator` больше не принимает `IDatabase` и не отдаёт
  `get_pool_stats`; пул-статистика передаётся в `SystemDeps`
  как callable из composition root.
- `dds_core/application/scan/scan_orchestrator.py` больше не импортирует
  infrastructure-facing `IDatabase`.
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.26% line / 68.72% branch**.

## Typed remaining JSON routes (round 28)

- `POST /debug/filter-events` → `DebugFilterResponse`.
- `GET /dwg/plotstyles` → `PlotStyleResponse`.
- `GET /dwg/metrics` → `DwgMetricsResponse`.
- `POST /system/tqr-registry/upload` → `TqrRegistryUploadResponse`.
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.27% line / 68.72% branch**.

## Typed DWG payload responses (round 29)

- `/dwg/bootstrap`, `/dwg/meta`, `/dwg/scene`, `/dwg/overlay-check`,
  `/dwg/tiles/*`, `/dwg/pdf-pair` получили `DwgPayloadResponse`
  (`RootModel[dict[str, object]]`).
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.27% line / 68.70% branch**.

## Removed dead tuple contracts (round 30)

- Удалены неиспользуемые `IDwgPdfLinkRepository.for_dwg/for_pdf` и
  `IEditableFileRepository.for_doc` вместе с SQLite-реализациями.
- Full pytest: **1806 passed, 4 skipped, 8 warnings**.
- Coverage: **80.29% line / 68.77% branch**.

## Office preview UX + DOC support

- Убрана верхняя полоса PDF-предпросмотра с «Скачать PDF» и
  «Скачать оригинал»; страницы идут без служебной панели.
- Убрана внешняя белая рамка/отступы `.doc-native-surface`;
  PDF-страницы без border/shadow, sheet-панель получила точечные отступы.
- Удалён fallback-label `NO`: Native-кнопка скрывается, если формат
  не поддержан; для `.doc` показывается `DOC`.
- LibreOffice fallback `/system/office-renderer` теперь объявляет `.doc`;
  добавлен route-тест DOC → office_pdf.

- Добавлен Playwright-контракт DOC: `DOC` label, отсутствие
  `.native-office-pdf__toolbar`, `padding: 0` и `border: 0`.

## Typed scan-state records (rounds 33–34)

- `last_scan_state`, `last_scan_state_for_phase`, `last_scan_metrics`,
  `last_scan_meta` возвращают `NamedTuple`-записи вместо
  `tuple[Any, ...]`.
- Записи вынесены в `dds_core/domain/scan_state_records.py`, чтобы
  не раздувать `models.py`; module budget PASS.
- Full pytest: **1808 passed, 4 skipped, 8 warnings**.
- Coverage: **80.30% line / 68.75% branch**.

## Scan admin/status facade (round 35)

- Status/index/remove-документа операции вынесены в `ScanAdminService`
  (`dds_core/application/scan/scan_admin.py`).
- `ScanOrchestrator` уменьшился с 1036 до 988 LOC, методов — 28 → 22.
- Web-слой использует `scan_admin(...)` с fallback на test doubles.
- Full pytest: **1808 passed, 4 skipped, 8 warnings**.
- Coverage: **80.31% line / 68.77% branch**.

## Typed document-card rows (round 36)

- `IDocumentCardRepository` member/members/set/tqr rows переведены
  на `NamedTuple`-записи в `document_card_records.py`.
- Индексный доступ в `DocumentCardQuery` сохранён.
- Full pytest: **1808 passed, 4 skipped, 8 warnings**.
- Coverage: **80.35% line / 68.75% branch**.

## Batched remaining schema indexes (round 37)

- Все core DDL-индексы (включая tag/family/editable/suggestion)
  собираются в один `execute_write_many` вместо отдельных транзакций.
- Full pytest: **1808 passed, 4 skipped, 8 warnings**.
- Coverage: **80.35% line / 68.74% branch**.

## Test mypy gate (round 38)

- Добавлен `tests/mypy.ini` и отдельный gate `mypy-tests`
  в `tools/check_quality_gates.py`.
- Профиль намеренно разрешает динамические test doubles
  (`SimpleNamespace`, fake repositories), сохраняя syntax/name проверку.
- Исправлены 6 реальных `list-item` ошибок в `test_frontend_static.py`.
- Полный `mypy tests` остаётся 427 структурных ошибок; они вынесены
  в явную политику профиля, а не скрыты случайно.
- Full pytest: **1808 passed, 4 skipped, 8 warnings**.

## Typed relation/scan read rows (round 39)

- `indexed_hash_rows`, `all_documents`, `official_family_docs`,
  `all_doc_paths`, `pending_documents`, `tqr_members` переведены на
  `NamedTuple`-записи.
- `repositories.py` больше не использует `list[tuple[Any, ...]]`
  для этих read-моделей.
- Full pytest: **1808 passed, 4 skipped, 8 warnings**.
- Coverage: **80.36% line / 68.74% branch**.

## Runtime-only release archive (hotfix)

- `collect_release_files` теперь использует whitelist:
  `dds_core/`, `dds_web/`, `deploy/`, `run.py`, `requirements.txt`,
  `config.json.example`, `tools/dwg_extract/bin/dds-dwg-extract.exe`.
- Из релиза исключены `testdata/`, `tests/`, `docs/`, `reports/`,
  dev-tools, `utils/`, `schemas/`, root-артефакты и кэши.
- Добавлен regression-тест точного состава архива.
- Full pytest: **1809 passed, 4 skipped, 8 warnings**.
- Coverage: **80.37% line / 68.75% branch**.

## Clean-install release archive policy

- Release whitelist: `dds_core/`, `dds_web/`, `deploy/`, `run.py`,
  `requirements.txt`, `config.json.example`, sidecar, backup job,
  `docs/default_references.json`.
- Added `deploy/windows/install.ps1` for clean installs on empty target.
- `target_prepare_windows.ps1` now tolerates trimmed assets and copies
  default references/backup job.
- Fixed stale Windows backup/P4 scripts (root-relative paths, removed
  public readyz fields, schema-32 hardcode).
- Added `docs/release-archive-policy.md` and clean-install/static Windows
  regression tests.
- Full pytest: **1814 passed, 4 skipped, 8 warnings**.
- Coverage: **80.37% line / 68.74% branch**.

## Backup/restore audit and maintenance command state machine

- Backup writes: lock, consistent snapshot, plain/compressed quick_check,
  fsync, atomic metadata, prune under lock.
- Restore: copy original aside + atomic replace, schema/FK checks,
  sidecar cleanup.
- Added `.dds_maintenance.lock` with idle/backup/restore transitions;
  restore during backup and backup during restore are rejected with 409.
- Startup without backup is supported (`DDS_RECOVERY_EMPTY=1`).
- Supervisor: telemetry token, token-file mode check, active DB path,
  backup_keep, maintenance state in full snapshot.
- Full pytest: **1827 passed, 4 skipped, 8 warnings**.
- Coverage: **80.46% line / 68.82% branch**.

## Long DB operations feedback + supervisor redesign

- Добавлен per-process `DatabaseOperationRegistry` и async-режим
  `/api/database/{backup,restore,health}?background=true` с
  `/api/database/operations/{id}`.
- Backup/restore/health отдают stage/progress/bytes; UI `DDSOperations`
  показывает прогресс и завершает операцию без блокировки.
- Settings backup и recovery restore используют фоновый канал.
- Supervisor UI переработан: единая типографика/карточки, компактный
  sidebar, явные этапы, next-action, прогресс операции, диагностика,
  единый status bar; мобильная компоновка.
- Полный прогон: ожидается после коммита.

### Supervisor UX and DB progress feedback

- Supervisor page: compact sidebar, stage rail, next-action callout,
  live stage/operation progress, grouped controls, runtime diagnostics,
  unified status bar, responsive layout.
- Action token now also authorizes status polling, so progress/logs are
  visible after token entry.
- DB backup/restore/deep-health can run in background and report
  stage/progress/bytes through `/api/database/operations/{id}`.
- `DDSOperations` polls 202 operations and updates status bar/panel;
  settings backup and recovery restore use it.

## Final verification

- Full pytest: **1830 passed, 4 skipped, 8 warnings**.
- Coverage: **80.42% line / 68.75% branch** (gate 80/68).
- ruff, mypy (393 files), lint-imports and quality gates pass.
- Release: `dist/dds-1.4.13.zip`
  (`bf8a57fc274884006c95d6b5cfb7749731bc098c54227ffed83219638a2bbd1e`);
  target bundle verified by `unzip -t`.
- Supervisor redesign screenshot:
  `reports/independent-audit-2026-12-11/supervisor-redesign.png`.
- External target `192.168.0.151` remains in `failed` state; its worker
  logs are still required. This does not affect local release verification.

## Windows startup hotfix

- `dds_web/process_metrics.py` no longer imports `resource` unconditionally;
  Windows collects metrics with `None` CPU fields.
- `runtime.strict_layout` is a known boolean config key (no warning).
- target deploy copies `default_references.json` to both `docs/` and
  `dds_docs/`, matching existing target configs.
- Full pytest: **1832 passed, 4 skipped, 8 warnings**.
- Coverage: **80.41% line / 68.74% branch**.

## Aspect analysis method

- `architecture/aspects.yaml`: 15 vertical aspects with primary ownership,
  entrypoints, invariants, state machines, tests, dependencies and
  declared influences.
- `tools/check_aspects.py`: completeness gate and closed-slice report
  (`--check`, `--list`, `--aspect`, `--json`).
- Every scoped runtime file has exactly one primary owner; every aspect
  has invariants/checks/tests; import boundaries are reported and must
  be declared.
- `tools/check_quality_gates.py` now runs the aspects gate.
- Method/process: `docs/aspect-analysis-method.md`.
- Full pytest: **1838 passed, 4 skipped, 8 warnings**.
- Coverage: **80.41% line / 68.74% branch**.

## Workspace audit and Aspect Agent Protocol

- Удалены согласованные generated/research artifacts: `.target-test`,
  `.target-deploy`, debug target, тяжёлые research reports, caches,
  coverage/logs. Каталог уменьшен с ~60 ГБ до ~16 ГБ.
- Сохранены toolchains, testdata, `.dwg-samples`, release dist,
  актуальные reports и runtime data.
- Добавлены `architecture/behavior/*.yaml` для всех 25 аспектов;
  `tools/check_behavior.py` и
  `tools/agent_context.py`; `docs/aspect-agent-protocol.md`;
  `AGENTS.md` protocol section.
- Aspect gate теперь enforced: ownership, entrypoints, invariants,
  transitions, tests, dependencies, influences.
- Full pytest: **1842 passed, 4 skipped, 8 warnings**.
- Coverage: **80.40% line / 68.73% branch**.

## Full aspect audit — 2026-12-12

- Каталог расширен до **25 аспектов**, включая network_transport,
  async_runtime, feedback_observability, concurrency_locks,
  database_queries, security_surface, ui_experience, dwg_quality,
  usage_scenarios и architecture_unification.
- Полный отчёт: `reports/independent-audit-2026-12-11/FULL-AUDIT-ASPECTS.md`.
- Найдено 2 P0: admin auto-login по IP; restore теряет WAL повреждённой БД.
- Зафиксированы P1/P2 по scan, FTS/DB, supervisor/network, security/UI, DWG.
- Full pytest: **1842 passed, 4 skipped, 8 warnings**.

- План устранения по аспектам: `reports/independent-audit-2026-12-11/REMEDIATION-PLAN-ASPECTS.md`.
