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

Правила:

- имя модуля отражает одну ответственность;
- `Tqr*` — TQR-домен;
- `DocumentRelation*` — family/AS/FD/TQR-связи;
- не добавлять `*_utils` для бизнес-логики;
- private helpers — с `_`, если не являются контрактом.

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
  `scan_pipeline.py` ≤ 900, `scan_pipeline_phases.py` ≤ 300;
  проверка `test_architecture_rules.py::test_module_size_budgets_do_not_grow`.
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

## 15. Known-inactive DWG text subsystem

The DWG effective-text write path is disabled by default
(`DDS_DWG_TEXT_INDEXING=0`) and its tables are retained empty. This is a
**known-inactive** subsystem, not accidental dead code. During every
dead-code cleanup, explicitly ask the user whether to delete, keep or
partially remove its modules, endpoints and `dwg_text_*` tables. Do not act
until the user answers for that cleanup; a previous decision is not
automatic permission. Dropping tables requires a separate schema/migration
decision. See [`dead-code-known-inactive.md`](dead-code-known-inactive.md).
