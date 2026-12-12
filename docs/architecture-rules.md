# Архитектурные правила DDS

**Статус:** accepted
**Дата:** 2026-11-19
**Область:** весь репозиторий DDS
**Проверки:** `lint-imports`, `mypy`, `ruff`, `tests/test_architecture_rules.py`

Документ фиксирует обязательные правила. Если изменение им
противоречит — сначала меняется правило (ADR), затем код.

---

## 1. Слои и направление зависимостей

Разрешённое направление:

```text
dds_web (presentation)  →  application  →  domain
                                  ↑
                          infrastructure
```

Правила:

- `domain` не импортирует application/infrastructure/web.
- `application` не импортирует infrastructure/web/subprocess.
- `infrastructure` не импортирует web/subprocess.
- `subprocess_tasks` изолирован; исключение — только
  `dds_web/lifespan.py → pdf_workers` (composition root).
- `dds_web/lifespan.py` и `dds_web/bootstrap/*` — **единственные**
  места сборки конкретных infrastructure-реализаций.
- Application получает зависимости через Protocol/DI, а не через
  глобальные объекты или Service Locator.

Автоматическая проверка: `lint-imports`.

---

## 2. SQL

Новый SQL допускается **только** в:

```text
dds_core/infrastructure/
tools/
tests/
```

Запрещено:

- `execute`/`execute_write`/`execute_write_many` в новом
  application-коде;
- SQL-строки в routers, schemas, domain;
- импорт `sqlite_adapter` или `sqlite3` из application.

Для нового read/write-сценария:

1. Protocol объявляется в `domain/interfaces.py`.
2. SQLite-реализация — в `dds_core/infrastructure/sqlite_*_repository.py`.
3. Application зависит только от Protocol.
4. Composition root передаёт concrete-реализацию.

### Legacy allowlist

До отдельного этапа разрешены существующие SQL-точки:

```text
dds_core/application/module_loader.py
dds_core/application/module_lifecycle.py
dds_core/application/reference_data_initializer.py
```

Это **не разрешение добавлять новый SQL**. При изменении этих
файлов SQL следует выносить в repository, а не расширять.

Автоматическая проверка: `tests/test_architecture_rules.py`.

---

## 3. API и routers

`dds_web/api.py` — только агрегатор:

- создаёт `APIRouter(prefix="/api")`;
- подключает routers;
- реэкспортирует публичные `APIContext`, `get_context`, `CtxDep`
  для обратной совместимости.

Правила:

- каждый доменный маршрут — в `dds_web/routers/<domain>.py`;
- Pydantic-модели — в `dds_web/schemas/<domain>.py`;
- общий DI-контекст — в `dds_web/context.py`;
- routers не импортируют `dds_core.infrastructure`;
- routers не содержат бизнес-логику и SQL;
- URL и response-модели сохраняются при переносе.

Текущие routers:

```text
system, modules, search, reference, auth,
index, documents, scan
```

Автоматическая проверка: `tests/test_architecture_rules.py`
(infrastructure imports), smoke-тесты URL.

---

## 4. Composition root

`dds_web/bootstrap/components.py`:

- создаёт infrastructure/application-компоненты;
- выполняет schema preflight и registry import;
- не содержит HTTP-логики.

`dds_web/lifespan.py`:

- управляет порядком startup/shutdown;
- запускает фоновые задачи;
- не содержит бизнес-правил.

Порядок startup фиксирован:

1. schema preflight;
2. `DatabaseManager.ensure_all()`;
3. TQR registry;
4. components;
5. modules;
6. auth;
7. background tasks.

---

## 5. Нейминг

| Суффикс/префикс | Слой | Назначение |
|---|---|---|
| `*_repository.py` | infrastructure | SQL/хранилище |
| `*_service.py` | application | orchestration |
| `*_builder.py` | application | write/rebuild |
| `*_query.py` | application | read model |
| `*_extractor.py` | application | извлечение данных |
| `schemas/<domain>.py` | web | Pydantic-модели |
| `routers/<domain>.py` | web | HTTP-маршруты |
| `I*` | domain | Protocol/интерфейс |
| `Application*` | application | локальный port, если он не является cross-layer контрактом |

Правила:

- имя модуля отражает одну ответственность;
- `Tqr*` — TQR-домен;
- `DocumentRelation*` — family/AS/FD/TQR-связи;
- не добавлять `*_utils` для бизнес-логики;
- private helpers — с `_`, если не являются контрактом;
- cross-layer Protocol — только в `dds_core/domain`;
- application-local Protocol — в `application/ports.py` или
  `application/<domain>/ports.py`;
- web-only Protocol — в `dds_web/context.py`/`dds_web/protocols.py`;
- новый Protocol вне domain допустим только через явный whitelist
  в `tests/test_architecture_rules.py`.

---

## 6. База данных и миграции

- Схема меняется **только** через `DatabaseManager` и
  `CURRENT_SCHEMA_VERSION`.
- Ручные `ALTER/DROP/UPDATE schema_version` запрещены.
- Перед миграцией — backup.
- Preflight:
  - `new/current` — запуск;
  - `migratable` — подтверждение/миграция;
  - `future/too_old` — остановка и сообщение о переиндексации.
- После миграции проверяется `index_status`; пустой FTS/`page_text`
  требует повторной индексации.
- `TQR registry` имеет приоритет над `page_text`/PDF.
- `tqr_affects` auto/unresolved пересобираются; manual/confirmed
  сохраняются.

---

## 7. Тесты и приёмка

Минимальный набор после изменений:

```bash
ruff check dds_core dds_web tests tools run.py
mypy dds_core dds_web tools run.py
lint-imports
pytest tests --ignore=tests/smoke --ignore=tests/benchmarks -q
pytest tests/smoke/ -q
node --test tests/js/*.test.mjs
.venv/bin/python tools/check_quality_gates.py  # ruff + mypy + imports + JS
coverage report --fail-under=80
python tools/check_coverage_gate.py --line 80 --branch 68
python tools/verify_docs_consistency.py
```

Правила:

- каждый этап рефакторинга сопровождается полным прогоном;
- protocol contract tests — для новых интерфейсов;
- smoke — для изменений API/UI;
- миграции — на копии БД, не на боевой;
- не удалять тесты ради coverage-числа.

---

## 8. ADR и исключения

- Архитектурное решение фиксируется в
  `docs/architecture-decisions/`.
- Исключение import-linter — только через `exceptions.yaml`, затем
  `python tools/generate_importlinter_config.py`.
- Legacy SQL allowlist не расширяется без ADR.
- `tools/` и `tests/` могут использовать infra напрямую.
- `dds_core/subprocess_tasks` — особая зона; не импортируется
  из application/domain/infrastructure.

---

## 9. Доверие, состояние и события

- Все `/api/*`, кроме `/api/healthz` и `/api/readyz`, требуют
  валидную сессию. Публичность — только через явный allowlist.
- Bootstrap/admin mutations требуют action token; loopback не
  является аутентификацией за reverse proxy.
- `scan_state` — авторитетный источник; события не могут
  переопределить состояние без совпадения `scan_id` и живого
  heartbeat.
- Терминальные scan-события не теряются при переполнении очередей.
- Один активный primary scan; новый старт запрещён до terminal и
  drain.
- Cancel кооперативный; API не делает hard `task.cancel()` без
  ожидания писателей.
- Каждое правило имеет тест: `test_api_auth.py`,
  `test_supervisor_auth.py`, `test_scan_state_v29.py`,
  `test_scan_command_store.py`, `test_event_bus_terminal.py`.

## 10. Architecture guardrails

- SQL-литералы в application запрещены вне legacy-allowlist;
  проверка `test_architecture_rules.py::test_no_new_sql_literals_in_application`.
- Бюджеты модулей: `system.py` ≤ 300, `settings.py` ≤ 250,
  `logs.py` ≤ 250, `imports.py` ≤ 350, `supervisor.py` ≤ 500,
  `supervisor_http.py` ≤ 500, `supervisor_maintenance.py` ≤ 550,
  `scan_pipeline.py` ≤ 900, `scan_pipeline_phases.py` ≤ 300,
  `database.py` ≤ 2206, `sqlite_tag_repository.py` ≤ 1064,
  `models.py` ≤ 1135, `events.py` ≤ 1001, `config.py` ≤ 939,
  `auth_service.py` ≤ 846, `document_pages.py` ≤ 608,
  `document_preview.py` ≤ 539;
  проверка `test_architecture_rules.py::test_module_size_budgets_do_not_grow`.
- Compatibility-wrapper-ы: 0; production не импортирует их. Все старые пути удалены.
- SQL-проверка application рекурсивна (`rglob`), включая подпакеты.
- Database routes вынесены в `dds_web/routers/database.py`.
- CI запускает ruff/mypy/lint-imports/unit/bundle check.
- Build hash статики — по содержимому JS/CSS.

## 11. Definition of Done для архитектурного изменения

- [ ] `lint-imports` — 0 broken;
- [ ] `mypy` — без ошибок;
- [ ] `ruff` — без ошибок;
- [ ] unit — зелёные;
- [ ] smoke — зелёные;
- [ ] docs consistency — 0 errors;
- [ ] публичные URL/API не сломаны;
- [ ] схема БД не изменена вне migration;
- [ ] legacy-долг не расширен;
- [ ] ADR/документ обновлён, если решение архитектурное.


## 12. Process ownership (ADR-028)

- Startup resources регистрируются в `ResourceStack`; исключение
  на любой фазе вызывает rollback.
- Scan-worker запускается только после components, в process group,
  с reaper/SIGTERM.
- `--workers>1` запрещён; один web-worker + отдельный scan-worker.
- Effective DB path передаётся worker-у и используется для sidecar.
- Secondary phase выполняется только под
  `<db>.secondary.lock`.
- Фоновые задачи создаются через `BackgroundTaskRegistry`.


## 13. Scan cancel and event delivery (ADR-029)

- Cancel активного scan — cooperative; cancel без active сохраняется
  как pending для следующего старта.
- Очередь не подтверждает cancel без active; pending start
  переводится в `cancelled`.
- Terminal-события идемпотентны по `(scan_id, kind)`.
- Overflow подписчика публикует `event.gap`.
- SSE reconnect передаёт `lastEventId`; replay пакетный.
- `ScanEventJournal.stop()` дренирует очередь.
- LoggingSubscriber подписан на все event types.


## 14. Data performance (ADR-030)

- FTS page query ограничен candidate-cap до GROUP BY.
- `tags_only` использует `tag_evidence`, не `page_text LIKE`.
- Tag rebuild читает `page_text` через `iter_rows`.
- `index_status()` использует presence-probes, не COUNT полного FTS.
- `remove_document` очищает tag_evidence/tag_relation/tag_doc_state.
- Schema v30: `page_text` хранит только оригинальный текст;
  `text_index_fts` и `document_search_fts` — contentless FTS.
- Нормализованный текст передаётся writer'ом прямо в FTS и не
  дублируется в `page_text`.
- Doc-level count/top-N выполняются по `document_search_fts`;
  page-hits и сниппеты — по `page_text` (ADR-032).
- Relevance-пагинация поддерживает keyset `(rank, doc_id)` через
  opaque `cursor`/`next_cursor`; offset остаётся fallback для
  прямых переходов по номеру страницы.


## 15. Reproducibility and legacy (ADR-031)

- CI проверяет clean checkout, coverage, subprocess scan-worker,
  Node SSE, bundle freshness.
- `config.json.example` обязан проходить config-contract test.
- Deployment/systemd используют `/opt/dds`; startup status writable.
- Неиспользуемые auth aliases удалены.
- Event bus metrics содержит `subscriber_gap_total`.

---

## 16. DWG 3D backend: reserved, do not remove

3D DWG backend is reserved functionality for future work. It MUST NOT
be removed, renamed, or disabled merely because the current UI hides
the 3D tab.

Protected surfaces:

- `GET /api/documents/{doc_id}/dwg/mesh`;
- Rust mesh extraction/build code;
- subprocess/container mesh plumbing;
- mesh fixtures and tests;
- mesh artifact fields and formats.

UI changes may hide/disable the 3D entry point, but must not break the
mesh API. Any removal requires a separate explicit decision and an ADR.


---

## 17. Stateful icon controls

An icon-only control that toggles a stable UI state MUST show a distinct
glyph for each state and expose `aria-pressed` or `aria-expanded`.
This includes fullscreen, layer visibility, layer isolation, accordion
expansion, theme and density switches.

A static glyph on a stateful control is a defect. State must also update
when the mode changes programmatically (Escape, tab close, mode switch).
This applies to the PDF reading-mode toggle and the icon forms of the
coordinate-rotation/all-pages controls. The icon-backed controls use
native checkbox `checked` state for accessibility; the reading-mode
button uses `aria-pressed`.

## 15. DWG effective-text subsystem (removed)

The ## DWG effective-text — removed

Контур DWG effective-text удалён: код, API `/dwg/index-text`, флаг
`DDS_DWG_TEXT_INDEXING` и таблицы `dwg_text_*` (миграция v34).
ADR-035/038 — historical superseded.

---

## 18. Frontend source ownership, bundle manifest and state cleanup

Frontend sources are plain IIFEs with a single global facade per module.
The following are normative:

- `tools/build_frontend_bundle.py` is the only source of bundle membership;
  every `.js` source must either be listed in a bundle or be an explicitly
  external page/worker source (`theme_manager.js`, `supervisor.js`,
  `dwg_scene_worker.js`).
- A source file MUST NOT appear in more than one bundle.
- A module owns its global facade; alias-only modules must not re-export
  `window.DocumentUtils` or `window.ViewModeManager`.
- The bundle manifest is checked by `tests/test_frontend_bundle_manifest.py`;
  an unreferenced source or missing listed file fails the test.
- Per-document state is owned by the facade (`DdsWorkspace`, `DdsDwgClient`,
  `DdsEditableFormat`) and MUST be cleared when the document tab closes.
  `DdsWorkspace.destroy` removes controllers, compatibility state and every
  `doc_id:`-keyed rail cache entry, then cancels DWG prefetch. Selecting a
  different native file invalidates compatibility state and overlay caches.
- DWG overlay cache keys MUST include the selected source file key, not only
  `doc_id`, because one PDF document can have several editable natives.
- Do not introduce a new mutable global for per-document state; pass state
  through the facade or a per-instance object.
- A frontend state change that affects the UI MUST have either a JS contract
  test or a smoke assertion; source-only greps are not sufficient for a
  behavioral rule.

---

## 19. DWG table cells, viewports and scene cache

- An `ACAD_TABLE` block-content cell MUST render the referenced block geometry,
  not a `[BLOCK]` placeholder. Expanded cell geometry is normalized into the
  cell and clipped to the cell rectangle.
- Paper-space viewport id `1` is a real viewport and MUST NOT be skipped merely
  by id; only an explicitly off viewport is skipped.
- Changes to table/viewport extraction bump `SCENE_EXTRACTOR_VERSION`; the
  scene cache key and generated contract must be regenerated with the same
  version.
- Overlay compatibility rejects a DWG frame whose dimensions are implausibly
  large for the PDF page, so expanded-block outliers cannot become the crop.
- Tests: Rust `block_cell_emits_geometry_not_placeholder`, Python
  `test_overlay_ignores_expanded_block_outliers`,
  `test_overlay_rejects_implausibly_large_frame`.

### Table block schematic selection

A table cell block can contain a full construction drawing: section
geometry, dimensions, leaders, and nested anonymous blocks. When the
block contains entities on layer `PIC`, `PIC` is the plotted schematic
representation. The extractor MUST:

- keep only `PIC` entities for that cell;
- normalize the `PIC` bbox into `CellContentGeometry` width/height;
- clip the result to the cell rectangle;
- use the table ink colour for the symbol, not the construction layer colour;
- fall back to the block's content scale when no `PIC` layer exists.

Tests: `block_cell_prefers_pic_schematic_geometry` and
`block_cell_emits_geometry_not_placeholder`.


---

## 20. Frontend control state, API channels and cleanup

- A stateful control has exactly one owner of its logical state. DOM
  `aria-pressed`/`aria-expanded`/`checked` is a projection, never a second
  source of truth.
- Control projections MUST use `DdsControlState.setPressed`,
  `setExpanded` or `setChecked`; ad-hoc `aria-*`/title updates are allowed
  only for markup construction before the control is interactive.
- State changes that can be triggered programmatically MUST dispatch or
  expose a synchronization point; updating the control only inside a click
  handler is a defect.
- `PageRenderer.cleanup()` must remove every listener it installed, including
  window-level `pointermove`/`pointerup` capture listeners used by canvas pan.
- Shared document helpers live in `window.DocumentUtils`; do not reintroduce
  local `escapeHtml`/`syncToggleTitle` copies in modules that load it.
- New frontend API calls MUST use the shared `DdsApi` facade
  (`getJson`/`postJson`/`documentUrl`). Direct `fetch` is allowed only for
  binary/streaming endpoints, SSE, static CSS, worker bootstrap, or the
  standalone supervisor/theme pages; such calls must pass an `AbortSignal`
  where the caller owns a lifecycle, use same-origin credentials, and
  normalize errors. The current exception set is documented in
  `docs/frontend-audit-2026-12-10.md`.
- A control state change MUST have a behavioral JS or smoke test; source-only
  grep assertions are not sufficient for state synchronization.
- Audit/plan: `docs/frontend-audit-2026-12-10.md`.

---

## 21. Hardware resource capture, budgets and release

Resource audit: `docs/resource-audit-2026-12-10.md`.

- Expensive work MUST reserve memory and executor/semaphore capacity
  **before** submitting the work. Submitting first and waiting for a slot
  later is a defect: it starts CPU/RAM work without backpressure.
- Every bounded queue must have a finite wait and a deterministic
  `503`/`504` response; no unbounded semaphore waits.
- Every in-memory cache MUST have both an entry cap and a byte cap, or a
  documented reason why byte accounting is impossible. `CacheBudget` is
  shared by preview caches; do not create an independent unbounded cache.
- Frontend JSON caches use `DdsByteLru`; scene caches carry a conservative
  weight and MUST expose cache stats for diagnostics.
- Process concurrency is separate from thread-pool concurrency. The process
  limit is the dominant RAM multiplier and must be explicit; do not derive
  it silently from an unrelated worker count.
- Frontend per-document lifecycle MUST release: blob URLs, window/document
  listeners, `AbortController`s, prefetch state, scene/overlay caches.
- Do not increase a concurrency/limit default without a benchmark and a
  regression test. Do not lower a default solely from a docstring.
- `build_runtime_snapshot()` exposes `resources` (CPU, executor threads,
  effective process concurrency, render concurrency, warnings). This is the
  single operator-facing resource profile; do not duplicate ad-hoc limit
  reporting in routers.
- `DwgViewer` is a retained ADR-036 compatibility/test path; removing it
  requires an ADR and replacement coverage.
- Resource-related changes MUST run `pytest tests -q` and the relevant
  smoke/JS contracts; frontend changes also require bundle freshness.

### Frozen research/eval scripts

`pyproject.toml` содержит явный allowlist одноразовых
research/visual-eval скриптов в `tools/` (например, `dwg_pdf_*`,
`render_ui_*`, `table_*`, `*_probe.py`). Они исключены из `ruff` и
`mypy`, потому что не импортируются runtime и сохраняются только для
воспроизводимости прошлых аудитов.

Это не общий `tools/**`-exclude: production tools (`check_*`,
`dds_release`, `build_frontend_bundle`, `migrate_*`, `target_*`)
остаются под ruff/mypy. Новый research-скрипт нельзя исключать
молча — только добавив его в явный список с обоснованием.


## Aspect analysis

Для полного анализа вертикальных подсистем используйте
[aspect-analysis-method.md](aspect-analysis-method.md) и каталог
`architecture/aspects.yaml`.
