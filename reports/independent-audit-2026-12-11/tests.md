# Независимый аудит тестов DDS — 2026-12-11

**Объект:** рабочее дерево `/home/amin/workspace/dds` (ветка `agent/dwg-viewer-delivery-2026-12-05`,
HEAD `bd85215`, дерево грязное — 40+ изменённых файлов, в т.ч. `tests/test_architecture_rules.py`,
`tests/test_frontend_static.py`, `tests/smoke/*`).
**Режим:** только чтение; код, тесты и сервер (порт 8790) не изменялись. Полный pytest повторно
не запускался; использованы артефакты уже выполненного baseline и целевые прогоны.
**Источники:** `reports/architecture-unification-audit-2026-12-11/full-v36-ci-final.log`
(полный прогон 2026-12-11 18:44: **1 failed, 1793 passed, 4 skipped, 14 warnings, 263 s**),
`coverage-v11.json` (18:34, 80.02 % line / 68.62 % branch), `coverage-v11.log`,
`tests/`, `pyproject.toml`, `.coveragerc`, `.github/workflows/*.yml`, `.pre-commit-config.yaml`,
`.vscode/tasks.json`, `tools/check_*.py`.

---

## 0. Резюме

| Метрика | Факт | Оценка |
|---|---|---|
| Собрано тестов | **1798** (1629 root + 160 smoke + 9 dwg; benchmarks — **0**) | — |
| Файлов `tests/**/*.py` | 258 (249 с `def test_`) | — |
| `def test_` (статические) | 1523 (параметризация даёт +275 nodeid) | — |
| Маркеры `slow/smoke/benchmark` | **0 применений** при 3 объявленных | P1 |
| Line coverage | 80.02 % (gate 80), запас **0.02 п.п.** | P1 |
| Branch coverage | 68.62 % (gate 68), запас **0.62 п.п.** | P1 |
| Пропуски (baseline) | 4: 3 × `DDS_PERF`, 1 smoke-корпус | P2 |
| Падения (baseline) | 1: `tests/test_release_bundle.py::test_frontend_bundle_is_committed` (грязное дерево) | P1 |
| JS-тесты в дефолтном прогоне | 9 `*.test.mjs` **не запускаются** ни `pytest`, ни pre-commit, ни VS Code; только CI/`check_quality_gates.py` | P2 |
| Тесты, падающие в CI без локальных артефактов | `test_supervisor_playwright` (нет Chromium), `test_release_bundle` (нет `.venv`) | **P0** |
| `scan_worker.py` в покрытии | **0 % (0/153 строк)** при CI-шаге «including scan-worker» | P1 |
| «Статические» проверки исходников | 213 мест `read_text` / `"in source"`; `test_frontend_static.py` — 164 | P2 |

Общий вывод: объём тестов большой, но **тип теста не выражен** (unit/integration/e2e/smoke —
один котёл), значительная часть «тестов» — grep по исходникам, а не проверка поведения.
Guardrails архитектуры существуют, но имеют задокументированные ниже слепые зоны и
«мягкие» allowlist-бюджеты. Coverage-гейт проходит на границе округления, а заявленное
покрытие subprocess-воркеров фактически не подтверждено. CI-job `quality` в текущем виде
не может быть зелёным на чистом runner.

---

## 1. Инвентаризация по каталогам и типам

### 1.1. Раскладка

| Каталог | Файлов | Nodeid | Тип фактически |
|---|---|---|---|
| `tests/*.py` | 234 | 1629 | смесь unit + integration + e2e (subprocess, uvicorn, Chromium) |
| `tests/smoke/` | 13 | 160 | Playwright E2E + UI/визуальные |
| `tests/dwg/` | 8 (6 тестовых) | 9 | контрактные тесты Rust-probe/sidecar, все под `skipif` |
| `tests/benchmarks/` | 3 | **0** через каталог | pytest-benchmark |
| `tests/js/` | 17 | 0 в pytest | 9 `*.test.mjs` (Node), 6 `check_*.js` (обёрнуты pytest), 2 прочих |

`tests/dwg` в CI всегда скипается: probe (`dds-dwg-probe`) не собирается ни одним workflow
(`tests/dwg/helpers.py::probe_path`, `code-quality.yml` собирает только `dds-dwg-extract`).
В baseline 4 skip — значит локально probe/corpus есть, в CI эти 9 тестов молча исчезнут.

### 1.2. Маркеры и «типы»

- `pyproject.toml` объявляет `slow`, `smoke`, `benchmark`, но `grep "pytest.mark.slow|smoke|benchmark"`
  по `tests` даёт **0**. Фактические маркеры: `parametrize` (54), `skipif` (13),
  `filterwarnings` (7), `asyncio` (3), `skip` (2).
- Следствие: `pytest -m "not slow"` и `-m "not smoke"` **ничего не исключают**; документированный
  «полный прогон» `pytest tests -v` поднимает Chromium, занимает порт 8765 и пишет в рабочее дерево.
- В дефолтном unit-прогоне находятся интеграционные тесты: `test_scan_worker_live.py`,
  `test_scan_worker_e2e.py`, `test_scan_crash_resume.py`, `test_process_runner_timeout.py`,
  `test_telemetry_sse_load.py` (реальный uvicorn), `test_hypercare.py`, `test_supervisor*.py`,
  `test_supervisor_playwright.py` (Chromium). Целевой замер: 14 тестов из 5 subprocess-файлов —
  13.9 s, самый долгий 1.52 s; маркер `slow` не проставлен.

### 1.3. Benchmarks не собираются

`tests/benchmarks/bench_fast.py` и `bench_slow.py` не соответствуют `python_files = test_*.py`,
поэтому `pytest tests` и `pytest tests/benchmarks` дают **«no tests collected»**; собираются
только при явном указании файла (`pytest tests/benchmarks/bench_fast.py`). Утверждение AGENTS
«`pytest tests -v` включает smoke и бенчмарки» **неверно для benchmarks**. Маркер `benchmark`
не используется. `bench.yml` запускается только на PR по путям и на self-hosted runner;
`bench-slow.yml` — по метке/вручную.

### 1.4. Дублирование и пересечения

- Точный дубль имени: `test_fullscreen_keeps_initial_last_and_pinned_tabs` —
  `tests/test_fullscreen_viewer.py:29` (проверяет наличие строк `fullscreenSession`,
  `_closeTransientFullscreenTab` в `app.js`) и
  `tests/smoke/test_smoke_playwright.py:1449` (реально проверяет поведение вкладок).
  Unit-версия перекрывается smoke-версией и не проверяет поведение.
- Дубль проверки bundle: `tests/test_frontend_static.py:106 test_frontend_bundle_is_up_to_date`
  и `tests/test_release_bundle.py:20 test_frontend_bundle_generation_is_current` запускают
  одну и ту же команду `build_frontend_bundle.py --check`.
- `tests/test_filter_panel_design.py`, `test_design_system.py`, `test_css_structure.py`,
  `test_document_tree_design.py`, `test_fullscreen_viewer.py` — один и тот же класс проверок
  «подстрока в CSS/JS/template»; пересекаются с `test_frontend_static.py`.

### 1.5. Хрупкие/тавтологичные утверждения

- `tests/test_frontend_static.py:155`:
  `assert template.index('id="filter-file-name"') < template.index('</aside>') if '</aside>' in template else True`
  — при отсутствии `</aside>` условие **всегда истинно** (вакуумный тест).
- `tests/test_frontend_static.py:246-251` (`test_filter_only_fetch_headroom_is_fixed`):
  две подряд одинаковые строки `assert "SearchRequestState.pageSize" in source` — дубль-тавтология.
- 213 мест `read_text` + `"... " in source`; 99 из них — параметризованный
  `test_javascript_syntax` (`node --check` всех `*.js`, включая бандлы). Такие тесты проходят,
  если символ присутствует в комментарии/мёртвой ветке, и ломаются от любого рефакторинга.
  Примеры точных литералов: `test_document_viewer_uses_interactive_dpi` (`'render_rev=2'`),
  `test_main_uses_split_js_bundles` (header-строки бандлов), `test_search_panel_styles_contract`
  (CSS-селекторы и hex-цвета), `test_dead_legacy_search_code_is_removed`.
- `tests/test_phaseF_reproducibility.py::test_deployment_docs_use_single_root` проверяет
  наличие строки `/opt/dds/.venv/bin/python` в `docs/deployment.md` — тавтология про документацию,
  привязанная к площадке.
- Слабые утверждения: `tests/test_api_auth.py:54` (`assert response.status_code != 401` — 500 пройдёт),
  `test_api_auth.py:44` (`readyz != 401`), `tests/test_resource_benchmark.py` (`speedup is not None`,
  `rss_mb is None or rss_mb > 0`), `tests/test_preview_load.py` (`peak <= 4` пройдёт и при
  полностью последовательном выполнении, т.е. при сломанном семафоре).
- Условные/«мягкие» allowlist-бюджеты — см. §5.

### 1.6. Sleeps и временные допущения

- 74 вхождения `sleep(`. Явные нарушения декларации smoke («никаких `time.sleep` для ожиданий»):
  `tests/smoke/test_smoke_playwright.py:260` (`time.sleep(0.5)` в polling),
  `tests/smoke/test_dwg_viewer.py:1492` (`time.sleep(0.45)` внутри route handler — гонка
  с фронтовым таймаутом), `tests/smoke/conftest.py:543` (polling).
- 183 `wait_for_timeout` в smoke; фиксированные 800 мс перед скриншот-сравнением
  (`test_dwg_viewer.py:238`, `:316`, `:377`, `:432`).
- `tests/test_scan_worker_live.py:23` — `_wait_for_file` спит 1.0 s **после** появления файла.
- `tests/test_process_runner_timeout.py` строит проверку на 0.5 s timeout и допущении
  «forkserver стартует за 50–200 мс» — чувствительно к загруженному CI.
- `tests/test_telemetry_sse_load.py` стартует реальный uvicorn в потоке и ждёт `server.started`
  максимум 2 s (`time.sleep(0.02)` ×100), без ожидания остановки потока.

### 1.7. Скрытые последовательные зависимости

- `tests/conftest.py:23-48`: глобальный monkeypatch `asyncio.run` и `asyncio.Runner.run`
  (перехват `RuntimeError: running event loop` → запуск в отдельном потоке). Это **маскирует**
  неправильную работу с event loop; baseline-лог подтверждает скрытую проблему:
  `pytest_asyncio ... RuntimeError: Cannot run the event loop while another loop is running`
  (teardown-ошибки в `test_background_registry.py`, `test_scan_status_concurrency.py`,
  `test_telemetry_sse_load.py`).
- `tests/smoke/conftest.py:972` (autouse, package scope) `_release_playwright_event_loop`
  останавливает loop и делает `policy.set_event_loop(None)`; порядок «smoke → async-тесты»
  влияет на результат, а root-conftest патч это скрывает.
- `tests/test_supervisor_playwright.py:33` без `monkeypatch` пишет
  `os.environ["PLAYWRIGHT_BROWSERS_PATH"]` (утечка в последующие smoke-тесты), `:39` —
  `_Handler.supervisor = state` (класс-атрибут не восстанавливается).
- Smoke: один сервер и одна БД на всю сессию; session-scoped `seeded_document`/`seeded_documents`
  (`test_smoke_playwright.py:331`, `:392`) сканируют PDF в общий `rd_directory` и БД, после чего
  105 тестов файла работают с накопленным состоянием. `test_page_size_keeps_pagination_visible`
  (`:3160`) скипается при «single results page» (`:3166`) — результат зависит от порядка/данных.
- `tests/smoke/smoke-config.json` (артефакт в дереве) содержит **устаревшие** пути
  `/tmp/pytest-of-amin/pytest-0/...`; файл перезаписывается при каждом прогоне
  (`tests/smoke/conftest.py:430`) и передаётся приложению, т.е. smoke пишет в рабочее дерево.

---

## 2. Покрытие: конфигурация, слои, пробелы

### 2.1. Конфигурация

`.coveragerc`: `source = dds_core,dds_web`, `branch = True`, `parallel = True`,
omit `tests/*`, `tools/*`, `dds_core/domain/repositories.py`. `fail_under` нет;
`[tool.coverage]` в `pyproject.toml` отсутствует. Гейт задаётся только в CI:
`coverage report --fail-under=80` + `tools/check_coverage_gate.py --line 80 --branch 68`.
Локальный `tools/check_quality_gates.py --coverage` использует `pytest-cov` **без branch и без
fail-under** — локальная и CI-проверки расходятся. При `parallel = True` `coverage report`
без `coverage combine` может читать устаревший `.coverage` (в корне лежит файл от 18:34).

### 2.2. Покрытие по слоям (`coverage-v11.json`)

| Слой | Файлов | Line | Branch |
|---|---|---|---|
| `dds_core/application` | 91 | 85.6 % | 73.8 % |
| `dds_core/domain` | 38 | 90.2 % | 63.0 % |
| `dds_core/infrastructure` | 68 | 83.0 % | 69.5 % |
| `dds_web/bootstrap` | 29 | 73.6 % | 64.7 % |
| `dds_web/routers` | 21 | **72.2 %** | **52.4 %** |
| прочее web | 33 | 91.3 % | 73.7 % |

### 2.3. Нулевое и низкое покрытие (кандидаты на remediation)

| Модуль | Line / Branch | Непокрытые функции (missing lines) |
|---|---|---|
| `dds_web/bootstrap/scan_worker.py` | **0 / 0** (153 стр.) | весь worker |
| `dds_web/app_factory.py` | 0 / 100 (4 стр.) | импорт-сайд-эффект uvicorn-точки |
| `dds_web/bootstrap/supervisor_maintenance.py` | 20.9 / 0 | `_fast_backup_candidates` (22) |
| `dds_web/routers/index.py` | 30.0 / 0 | `get_index_status` (17) |
| `dds_core/infrastructure/sqlite_reference_repository.py` | 33.3 / 0 | — |
| `dds_web/bootstrap/render_worker.py` | 35.0 / 50 | — |
| `dds_web/routers/modules.py` | 47.8 / 0 | `get_module_status`, `list_modules` |
| `dds_core/application/module_loader.py` | 49.2 / 36 | `load_module` (21), `_apply_migrations` (15), `unload_module` (8) |
| `dds_core/infrastructure/libreoffice_converter.py` | 49.4 / 40 | `convert` (16), `_kill_tree` (21), `version` (19) |
| `dds_core/application/tag_lookup_service.py` | 54.0 / 38 | `refresh_incremental` (13) |
| `dds_web/routers/search.py` | 56.2 / 23 | `search` (22), `_search_bundle` (18) |
| `dds_web/routers/scan.py` | 57.1 / 45 | `scan_progress_sse` (44), `event_generator` (44), `start_scan` (19) |
| `dds_core/infrastructure/archive_readers.py` | 57.1 / 50 | `extract` (29), `_bounded_command` (29) |
| `dds_core/infrastructure/pymupdf_text_extractor.py` | 66.8 / 63 | `get_page_words` (12), `render_page` (11), `get_page_text` (10), `build_word_index` (7) |
| `dds_web/routers/dwg.py` | 60.9 / 26.7 | — |
| `dds_web/routers/document_preview.py` | 62.9 / 51.7 | — |
| `dds_web/routers/document_pages.py` | 64.1 / 57.5 | — |

### 2.4. Subprocess/scan-worker coverage

CI-шаг называется «Unit tests with coverage (including scan-worker)» и выставляет
`COVERAGE_PROCESS_START` + `PYTHONPATH=.../tools/coverage_sitecustomize`
(`.github/workflows/code-quality.yml`, job `quality`). Однако:
- в актуальных данных `scan_worker.py` — **0 %**, `render_worker.py` — 35 %, т.е. дочерние
  процессы в измерение не попали; `pdf_workers.py` 91 % объясняется импортом в родителе, а не
  исполнением в worker;
- локальный прогон (`coverage-v11.log`) выполнен без этих переменных, а `coverage-v11.json` —
  единственное свежее доказательство;
- проверка «scan-worker покрыт» нигде не утверждается тестом: гейт глобальный (80 %),
  деградация worker-кода до 0 % проходит незамеченной.

### 2.5. Пропуски

13 `skipif` + 2 `skip`:
- `DDS_PERF=1` — 3 теста `tests/smoke/test_dwg_perf_smoke.py` (в CI никогда не запускаются);
- `tests/dwg/*` — 6+ тестов (probe/corpus не собираются в CI);
- `tests/test_libreoffice_converter.py::test_convert_docx_to_pdf_with_real_libreoffice`
  (`skipif` нет `soffice`; в CI не ставится);
- `tests/test_frontend_static.py` — 6 тестов скипаются при отсутствии `node`;
- `tests/test_process_control.py` — POSIX-only;
- `tests/smoke/test_smoke_playwright.py:3166` — data-dependent skip (см. §1.7).

---

## 3. Контрактное покрытие

| Контракт | Есть | Пробелы (severity) |
|---|---|---|
| API/OpenAPI | `tests/test_openapi_contract.py` (2 теста), `test_api_auth.py` (интроспекция зависимостей всех 82 маршрутов), `test_documents_api_contracts.py` | OpenAPI проверяется на **игрушечном** app из 2 путей, не на реальном приложении: нет проверки security для всех 82 операций, схем/response_model, стабильности путей. 9 маршрутов не упомянуты в тестах: `/api/debug/filter-events`, `/api/dwg/metrics`, `/api/modules`, `/api/modules/{module_name}`, `/api/runtime/snapshot`, `/api/scan/refresh-metadata`, `/api/system/office-renderer`, `/api/telemetry/events` (модули/index: 48 %/30 % line). **P2** |
| Repository/schema migrations | `test_migration_atomicity.py` (v12→current, откат при `execute_write_many`), `test_database_schema_status.py`, `test_page_text_migration.py`, `test_external_fts_migration.py`, `test_tqr_resolutions_migration.py`, `test_stage3_migration.py`, `test_runtime_layout_migration.py`, `test_scan_state_v29.py` | Нет пошагового апгрейда 35→36→…; атомарность v36 (DDL) отдельно не проверяется; нет downgrade/идемпотентности каждого шага. **P1/P2** |
| Native/editable v36 view | `tests/test_schema_v36_editable_sync.py` (2 теста: миграция v35-таблицы в view, write-through INSERT/UPDATE/DELETE), `tests/test_native_editable_parity.py` | `test_v36_migrates_table_to_view_and_backfills_native_rows` утверждает `== CURRENT_SCHEMA_VERSION`, а не `== 36`: после будущего v37 тест перестанет проверять v36. Нет: идемпотентности повторного `migrate()`, отката при сбое DDL, конфликта «editable primary уже есть + legacy native» (сейчас `INSERT OR IGNORE` молча теряет legacy-строку), формы view (7 колонок), ветки «уже view, но version<36» (`database.py:2047-2066`), multi-file editable с переключением primary. **P2** |
| PDF pipeline | `test_pdf_page_pipeline.py` (cache/encrypted/queue full), `test_pdf_render_limits.py`, `test_pdf_textless_warning.py`, `test_pdf_worker_annotations.py`, `test_pymupdf_*`, `test_office_pdf_*` | Нет: timeout рендера, освобождения семафора при исключении, дедупликации одновременных запросов одной страницы, eviction/ttl кэша, событий телеметрии рендера. `pymupdf_text_extractor` 67 %, `libreoffice_converter` 49 % (реальная конвертация в CI скипается). **P2** |
| JS/Python native switch | `tests/js/native_switch_contract.test.mjs` (2 regex), `test_native_editable_parity.py`, smoke DWG | JS-контракт — только два регулярных выражения по исходнику (`document_workspace.js`, `editable_format.js`), поведение не исполняется; нет проверки скрытия/показа кнопки Native по наличию editable, `aria-pressed`, запроса при переключении. Файл **не запускается** `pytest`/pre-commit/VS Code. **P2** |
| Error taxonomy | `test_api_error_codes.py` (1 тест: PATH_FORBIDDEN), `test_api_scan_errors.py` (scan-ошибки), `test_api_scan_errors.py` | Для `ErrorCode` из 14 значений проверено **одно**; нет проверки уникальности/стабильности/достижимости всех кодов, обязательного `code`+`correlation_id` во всех ошибках. **P2** |
| Auth/security | `test_api_auth.py` (перебор всех маршрутов на `require_api_session`/`require_admin` — сильный guard), `test_auth_lifecycle.py` (54 теста), `test_origin_guard.py`, `test_security.py`, `test_auto_login_security.py`, `test_supervisor_auth.py` | `!= 401` вместо точного кода (500 пройдёт); CSRF только по Origin (нет токена/тестов на отсутствие заголовка у браузерных форм?); нет проверки cookie `HttpOnly/SameSite/Secure` на реальном ответе логина. **P2** |
| Path security | `test_documents_helpers.py` (symlink escape, absolute вне root, `DDS_RD_TRUSTED_PREFIXES`), `test_security.py` (`../secret`), `test_system_api.py` (symlink логов) | Нет encoded traversal (`..%2f`, `%2e%2e`), Windows-разделителей, NUL, symlink внутри root→внутрь root, абсолютного пути с trusted-prefix. **P2/P3** |
| Concurrency/timeout/queue | `test_process_runner_timeout.py`, `test_scan_queue_api.py`, `test_index_status_concurrency.py`, `test_search_cache_concurrency.py`, `test_scan_status_concurrency.py`, `test_word_index_singleflight.py`, `test_leader_lease.py`, `test_secondary_lease.py`, `test_preview_load.py`, `test_telemetry_sse_load.py` | Слабые утверждения семафоров (`peak <= 4`); нет latency/throughput-бюджетов; нет `pytest-timeout` — зависший тест держит job до workflow-timeout. **P2** |
| API errors/SSE | `test_scan_sse.py`, `test_telemetry_sse_load.py`, smoke `test_sse_status.py` | HTTP-обработчик `/api/scan/progress` (`scan_progress_sse`, `event_generator`, 88 непокрытых строк) не тестируется на уровне ASGI; заголовки/Last-Event-ID/heartbeat — только через smoke. **P2** |

---

## 4. Guardrails `tests/test_architecture_rules.py`

### 4.1. Сильные стороны
- 8 AST-проверок направления импортов, SQL-литералов, sqlite3, composition root.
- Динамические бюджеты **точно на пределе** (свежий расчёт): `Any` 441/441, `getattr` 203/203,
  `type: ignore` 11/11 (`:307`) — рост невозможен.
- Whitelist протоколов актуален: ровно 6 не-доменных Protocol, все 6 в
  `_LOCAL_PROTOCOL_WHITELIST` (`:251`); сторонних нет.
- `test_production_does_not_import_compatibility_wrappers` сейчас не находит нарушений
  (проверено рекурсивно, 0 неотловленных).

### 4.2. Слепые зоны и слабые места

| # | Место | Проблема | Severity |
|---|---|---|---|
| A1 | `:14-24`, `:161` | SQL-детектор видит только `execute/execute_write/execute_write_many` и литералы, начинающиеся с `SELECT/INSERT/UPDATE/DELETE/CREATE/DROP/ALTER`; **не видит** `WITH … AS`, `PRAGMA`, `REPLACE INTO`, `EXPLAIN`, `executemany/executescript`; сканирует только `dds_core/application`, а правило 2 `docs/architecture-rules.md` запрещает SQL и в routers/schemas/domain. Сейчас там SQL нет, но guard отсутствует. | P2 |
| A2 | `:168` | Бюджеты размеров: 29 файлов, 5 ровно на пределе (`database.py` 2206, `sqlite_tag_repository.py` 1064, `domain/models.py` 1135, `domain/events.py` 1001, `domain/config.py` 939, `auth_service.py` 846), но 22 файла с запасом до 494 строк (`supervisor_maintenance.py` 56/550); не бюджетированы `routers/documents.py`, `api.py`, `schemas/*`; `splitlines()` считает пустые строки; нет требования уменьшать бюджет. | P2 |
| A3 | `:223` | `assert len(wrappers) <= 31` при факте **29** — два «бесплатных» слота; детектор по точному префиксу `"""Compatibility wrapper`, иная формулировка docstring обходит бюджет. | P2 |
| A4 | `:226` | Набор wrapper-модулей строится только из `dds_core/application/*.py` (не рекурсивно); форма `from dds_core.application import <wrapper>` не детектируется (сейчас таких импортов 0, но обход существует). | P3 |
| A5 | `:261` | Protocol-детектор смотрит только прямые базовые классы, чьё `ast.unparse` содержит «Protocol»: косвенные наследники Protocol, `abc.ABC`-порты, порты в `tools/` не проверяются; whitelist не требует обоснования, хотя сообщение об этом говорит. | P3 |
| A6 | `:135` | `test_models_import_event_bus_contract_directly` — проверка точной строки импорта; строка в docstring/комментарии даст ложный зелёный, переформатирование — ложный красный. | P3 |
| A7 | `:208` | `test_startup_uses_background_task_registry` — `assert "asyncio.create_task" not in source`; обходится `from asyncio import create_task`, `loop.create_task`, алиасом. | P3 |
| A8 | `:53`, `:101`, `:123` | Пропускаются `from dds_core import infrastructure`, `import aiosqlite`, `from sqlite3 import connect`, динамические `importlib.import_module`. | P3 |
| A9 | `:286` | `Any` считается только как `ast.Name == "Any"`: `typing.Any`, `Any as A`, `__dict__`, `vars()`, `attrgetter` не учитываются; `type: ignore` считается по подстроке, включая комментарии. | P3 |
| A10 | весь файл | Нет guardrail-проверок: суффиксы/нейминг (§5 правил), `api.py` остаётся агрегатором, Pydantic-схемы только в `dds_web/schemas`, `bootstrap/components.py` без HTTP-логики, «`routers` без бизнес-логики» (только импорты). | P2 |

---

## 5. CI-гейты

### 5.1. `.github/workflows/code-quality.yml`

| Шаг | Факт | Проблема |
|---|---|---|
| Vulture + markdown links + perf gate | job `dead-code-and-links` | ок |
| Rust: fmt/test/build + `check_scene_schema.py` | ок | — |
| Ruff | `ruff check dds_core dds_web tests tools run.py` | ок (scope совпадает с pyproject) |
| mypy | `mypy dds_core dds_web tools` | **не покрывает `tests`, `run.py`, `dds_base`**; pre-commit mypy — свой scope (`:165`), расхождение с CI не проверяется |
| Architecture contracts | `lint-imports`, `generate_importlinter_config.py --check`, `check_import_linter_exceptions.py` | **не запускаются** `check_no_sql_in_contracts.py`, `check_deprecations.py`, `check_module_compatibility.py`, `verify_docs_consistency.py` — grep по `.github/workflows` для них пуст; они есть только в pre-commit (и то не все). **P2** |
| Unit + coverage | `coverage run -m pytest tests --ignore=smoke --ignore=benchmarks`; gate 80/68 | маржа 0.02/0.62 п.п. — любой несмежный рефакторинг ломает гейт; «including scan-worker» не подтверждено (0 %); нет `--strict-markers`, `-p no:randomly` и т.п. **P1** |
| Frontend (Node) | `node --test tests/js/*.test.mjs` | 9 файлов; `check_*.js` запускаются только через `test_frontend_static.py` (при наличии node). **P2** |
| Frontend bundle | build + `--check` | ок, но дублируется git-зависимым тестом |
| Smoke job | ставит Chromium, собирает **только** DWG sidecar | probe не собирается → `tests/dwg` skip; `test_supervisor_playwright.py` в unit-job без Chromium |

**Блокеры зелёного CI (P0):**
1. `tests/test_supervisor_playwright.py::test_supervisor_ui_e2e` — реальный Chromium, без `skipif`;
   в job `quality` нет `playwright install`, кэш `~/.cache/ms-playwright` на чистом runner пуст →
   `Error: Executable doesn't exist`. Дополнительно тест пишет `PLAYWRIGHT_BROWSERS_PATH` в
   `os.environ` (`:33`) и `_Handler.supervisor` (`:39`) без восстановления.
2. `tests/test_release_bundle.py::test_frontend_bundle_generation_is_current` — жёстко
   `[".venv/bin/python", ...]` (`:22`); в CI venv нет → `FileNotFoundError`. Портативная версия
   уже есть в `tests/test_frontend_static.py:106` (`sys.executable`).

**Baseline-факт:** `test_frontend_bundle_is_committed` (`:11`) падает на грязном дереве
(`git diff --quiet HEAD -- dds_web/static/js/dds-core.bundle.js`), т.е. «полный прогон»
зелен только на закоммиченном бандле; это release-gate, а не unit-тест.

### 5.2. Локальные «канонические» проверки
- `AGENTS.md` и `docs/architecture-rules.md §7` перечисляют `pytest tests -v` и
  `node --test tests/js/*.test.mjs`; фактически `pytest tests` JS-тесты не запускает,
  а `.vscode/tasks.json` «Quality: full check» (`:198-215`) JS не запускает тоже.
- `tools/check_quality_gates.py` **единственный** локальный агрегатор, который запускает
  Node-тесты (`_commands`, `js_tests`), но он не входит ни в CI, ни в pre-commit, ни в VS Code task.
- `.pre-commit-config.yaml` не содержит ни pytest, ни node-тестов, ни `vulture`
  (vulture только в CI) — «зелёный pre-commit» ничего не говорит о тестах.
- `check_no_sql_in_contracts.py` в pre-commit имеет `files: ^dds_core/domain/interfaces\.py$`
  и `pass_filenames: false` → проверяет один файл, не routers/schemas.

---

## 6. Фикстуры, изоляция, воспроизводимость

- `tests/conftest.py` (48 строк) — минимальный, но импортирует `tests.dwg.helpers.make_scene`
  (любая поломка DWG-домена ломает сбор **всех** тестов) и глобально патчит asyncio (см. §1.7).
  Нет фабрик БД/контекста — каждый тест собирает `SQLiteAdapter`/`DatabaseManager` вручную
  (дублирование), нет единого `db`/`ctx` fixture.
- Изоляция БД: `tmp_path` используется корректно; обращений к боевому `dds_database.db` в тестах
  нет (grep чистый). Плюс.
- Smoke: фиксированный порт **8765** без проверки занятости (`tests/smoke/conftest.py:147`,
  `:691`), session-scoped сервер и БД, запись `tests/smoke/smoke-config.json`, `app.log`,
  `artifacts/` в рабочее дерево (gitignored, но 49 МБ уже накоплено, очистки в начале сессии нет).
- `tests/test_scan_worker_live.py` зависит от CWD: `Path("docs/default_references.json").resolve()`
  (`:35`, `:153`, `:209`) и `cwd=Path.cwd()` (`:77`) — при запуске pytest не из корня репозитория
  конфиг/импорт не найдутся.
- `tests/testdata/` — **2.4 ГБ**, `git ls-files testdata` = **0**: содержит БД, WAL/SHM,
  `.instance.lock`, логи, 274 PDF; тестами не используется, только `tools/build_target_sample.py`,
  `tools/office_preview_audit.py` и docs. Воспроизводимость нулевая, в git не попадает.
- `tests/smoke/baselines/*.png` — 4 файла в git, сравнение по порогу 1 % изменённых пикселей
  после фиксированных 800 мс; зависит от шрифтов/AA/GPU-рендера, не пиннится — классический
  источник флаки.
- `.dwg-samples/` (41 файл, 20 МБ) — внешний локальный корпус, в git нет; без него `tests/dwg`
  молча скипается.

---

## 7. Производительность/лимиты

- `tests/benchmarks/*` не собираются дефолтным прогоном (см. §1.3), baseline `baseline.json`
  (151 КБ) не проверяется ни одним pytest-тестом; сравнение — только в `bench.yml` на
  self-hosted runner с отключённым push.
- `tools/perf_smoke_gate.py` запускается в CI (`dead-code-and-links`), но не покрыт тестами.
- Лимиты памяти/семафоров: `test_memory_guard.py`, `test_preview_load.py`,
  `test_pdf_render_limits.py`, `test_dwg_asset_renderer_limits.py`, `test_resource_stack.py` —
  есть, но утверждения слабые (`peak <= 4`, `rss_mb is None or > 0`), нет проверки, что лимит
  **достигается** при параллелизме (при последовательном выполнении тест всегда зелёный).
- Нет ни одного теста с бюджетом latency/throughput; `test_telemetry_load.py`/
  `test_telemetry_sse_load.py` проверяют только отсутствие ошибок, не время.
- Нет `pytest-timeout`: зависший `test_telemetry_sse_load`/`test_scan_worker_live` держит job
  до `timeout-minutes: 25`.

---

## 8. Приоритетный план устранения

| # | Sev | Действие | Файлы/точки | Критерий готово |
|---|---|---|---|---|
| 1 | **P0** | Убрать Chromium-E2E из unit-job: перенести `test_supervisor_playwright.py` в `tests/smoke/` (или `skipif` нет браузера + восстановление env/класс-атрибута) | `tests/test_supervisor_playwright.py:33,39` | job `quality` зелёный на чистом runner без `playwright install` |
| 2 | **P0** | Заменить `.venv/bin/python` на `sys.executable`, удалить дубль bundle-проверки | `tests/test_release_bundle.py:20-28` | тест проходит при любом интерпретаторе; CI не требует venv |
| 3 | **P1** | Разделить типы: проставить `slow`/`smoke`/`benchmark`/`integration`, включить `--strict-markers`; smoke — только по пути; e2e-subprocess/integration вынести из дефолтного unit-прогона | `pyproject.toml`, `tests/**`, `tests/smoke/conftest.py` | `pytest -m "not slow and not smoke"` реально исключает; `pytest tests` не поднимает Chromium/порт |
| 4 | **P1** | Поднять и зафиксировать coverage-гейт с запасом: baseline/ratchet (например, текущие значения + запрет снижения), единая конфигурация `.coveragerc` + `[tool.coverage]`, локальный `check_quality_gates --coverage` с branch/fail-under | `.coveragerc`, `pyproject.toml`, `tools/check_quality_gates.py`, CI | гейт не на границе 80.02/68.62; локально и в CI одинаков |
| 5 | **P1** | Доказать покрытие subprocess: тест/скрипт, проверяющий, что `.coverage.*` от `scan_worker`/`render_worker` появляются и combine их учитывает; иначе убрать формулировку «including scan-worker» | CI job `quality`, `tools/coverage_sitecustomize`, `scan_worker_supervisor.py` | `scan_worker.py` > 0 %, проверка автоматизирована |
| 6 | **P1** | Убрать глобальный monkeypatch `asyncio.run`/`Runner.run`, `_release_playwright_event_loop`; починить teardown-ошибки pytest-asyncio; smoke-фикстуры — на `monkeypatch`/локальный policy | `tests/conftest.py:23-48`, `tests/smoke/conftest.py:972` | baseline без `RuntimeError: Cannot run the event loop...`; порядок тестов не влияет |
| 7 | **P1** | v36: утверждать `== 36` (не `CURRENT_SCHEMA_VERSION`), добавить идемпотентность/откат/конфликт legacy-vs-editable, форму view; миграции — пошаговые тесты | `tests/test_schema_v36_editable_sync.py`, `tests/test_migration_atomicity.py` | тесты падают при регрессе именно v36 |
| 8 | **P1** | Smoke: изолировать сессию (порт 0/динамический, отдельная БД на тест или явный reset), убрать session-scoped seeding-зависимости и data-dependent skip; вынести `smoke-config.json`/`app.log`/artifacts за пределы репо | `tests/smoke/conftest.py`, `tests/smoke/test_smoke_playwright.py:3160` | `pytest tests/smoke` параллельно-устойчив, дерево не меняется |
| 9 | **P2** | Заменить «grep-тесты» фронтенда на поведенческие JS-тесты (Node + jsdom/vm), оставить 5–10 статических инвариантов; убрать вакуумный `if ... else True` и дубль-assert | `tests/test_frontend_static.py:155,250`, `test_design_system.py`, `test_filter_panel_design.py`, `tests/js/native_switch_contract.test.mjs` | 0 условно-истинных assert; JS-контракт исполняется |
| 10 | **P2** | API/OpenAPI: генерировать схему **реального** app, проверять security для всех 82 операций, response_model, отсутствие «безымянных» маршрутов; покрыть 8 маршрутов из §3 | `tests/test_openapi_contract.py`, `test_system_api.py`, `test_runtime_snapshot.py` | 100 % маршрутов присутствуют в контрактных тестах |
| 11 | **P2** | Error taxonomy: параметризовать все `ErrorCode`, проверить уникальность/стабильность value, `code`+`correlation_id` в ответах | `tests/test_api_error_codes.py`, `dds_web/api_errors.py` | каждый код имеет тест |
| 12 | **P2** | Guardrails: SQL-детектор для `WITH/PRAGMA/REPLACE/executemany` и для routers/schemas/domain; бюджеты с ratchet; убрать «бесплатные» 2 wrapper-слота; проверки суффиксов/`api.py`/схем | `tests/test_architecture_rules.py` | новые обходы закрыты тестами-guard |
| 13 | **P2** | CI: добавить `check_no_sql_in_contracts`, `check_deprecations`, `check_module_compatibility`, `verify_docs_consistency`; включить JS-тесты в pre-commit/VS Code; `check_quality_gates.py` — в CI | `.github/workflows/code-quality.yml`, `.pre-commit-config.yaml`, `.vscode/tasks.json` | все архитектурные инструменты исполняются в CI |
| 14 | **P2** | Сделать бенчмарки коллекционируемыми (`test_bench_*.py` или `python_files`), маркер `benchmark`, отдельный job; не обещать их в `pytest tests` | `tests/benchmarks/`, `pyproject.toml` | `pytest tests/benchmarks` собирает 7 тестов |
| 15 | **P2** | Навести порядок в testdata: убрать 2.4 ГБ БД/WAL/локов/логов из `testdata/`, зафиксировать генератор и хэши; вынести корпуса в явные внешние тома с `skipif` + документированным provisioning | `testdata/`, `tests/dwg/*`, `tests/smoke/baselines` | `git ls-files testdata` непустой и воспроизводим; skip не скрывает контракт |
| 16 | **P3** | Убрать sleeps 0.45/0.5, polling-константы; заменить фиксированные 800 мс на `wait_for`/`expect`; cleanup `artifacts/` в начале сессии | `tests/smoke/test_dwg_viewer.py:1492`, `test_smoke_playwright.py:260`, `conftest.py` | 0 `time.sleep` в ожиданиях UI |
| 17 | **P3** | Переписать `test_phaseF_reproducibility::test_deployment_docs_use_single_root` и `test_models_import_event_bus_contract_directly` с проверки текста на проверку поведения/структуры | указанные тесты | нет тавтологий по документации/строкам |
| 18 | **P3** | Усилить path-security: encoded traversal, `\`, NUL, symlink внутри root | `tests/test_documents_helpers.py`, `test_security.py` | новые кейсы покрывают `document_paths.py` ветки |

---

## 9. Ограничения аудита

- Полный pytest повторно не запускался (по указанию); цифры прогона — из
  `full-v36-ci-final.log` (2026-12-11 18:44), coverage — из `coverage-v11.json` (18:34).
- CI на GitHub в этой сессии не запускался: выводы о падении `test_supervisor_playwright`
  и `test_release_bundle` в CI сделаны по конфигурации workflow (нет `playwright install`,
  нет `.venv`), а не по фактическому логу GitHub Actions.
- `test_architecture_rules.py` и `test_frontend_static.py` изменены в рабочем дереве; аудит —
  по текущей (authoritative) версии.
- Coverage «по слоям» посчитан по `coverage-v11.json`; файлы, отсутствующие в отчёте
  (`app_factory.py` и др.), учтены как 0 %.
