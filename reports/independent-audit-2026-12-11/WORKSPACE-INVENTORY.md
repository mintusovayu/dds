# Workspace inventory — 2026-12-12

## Scope and method

Проверен рабочий каталог `/home/amin/workspace/dds`:

- все элементы верхнего уровня, включая скрытые;
- проектные файлы `dds_core`, `dds_web`, `tests`, `tools`, `docs`,
  `reports`, `deploy`, `schemas`, `scripts`, `utils`, `assets`, `dist`;
- test/research-каталоги `testdata`, `.dwg-samples`, `.dwg-research`;
- статус git: tracked / untracked / ignored.

Полный построчный манифест:

[workspace-inventory.csv](<workspace-inventory.csv>) — 7 666 записей,
поля `path, kind, size_bytes, git_status, top_area`.

Внутренности `.git`, `.venv`, `.rustup`, `.cargo-home`,
`.cargo-target`, `.toolchains`, `.zig-cache` не перечислены построчно:
это окружения/кэши инструментов, их назначение описано на уровне
каталога.

## Top-level

| Путь | Размер | Git | Назначение | Текущее использование / ценность |
|---|---:|---|---|---|
| `architecture/` | 48K | tracked | Aspect catalog и behavior contracts | Активный governance-слой, читается агентами и gate |
| `assets/` | 3.0M | tracked | SHX-шрифты DWG (`fonts/shx`) | Runtime для DWG viewer; `dds_assets` — symlink |
| `.benchmarks/` | 0 | ignored | Пустой pytest-benchmark cache | Не используется; регенерируется |
| `.cargo-home/` | 336M | ignored | Cargo registry для cross-build | Нужен для `.dwg_extract`; не удалять |
| `.cargo-target/` | 7.0G | ignored | Rust build cache | Нужен для cross-build; не удалять |
| `dds_base/` | 16K | ignored | Runtime-данные DDS | Сейчас только `*.scan_events.sqlite`; настроенная БД отсутствует |
| `dds_core/` | 5.3M | tracked | Домен, application, infrastructure, subprocess tasks | Основной runtime |
| `dds_logs/` | 112K | ignored | Логи worker/supervisor | Runtime evidence; регенерируется |
| `dds_web/` | 4.7M | tracked | FastAPI, routers, schemas, static, templates | Runtime веб-слоя |
| `deploy/` | 36K | tracked | systemd/nginx/Windows шаблоны | Deployment и clean-install |
| `dist/` | 228M | ignored | Release zip, target bundle, offline wheels | Текущие релизы + offline install |
| `docs/` | 2.5M | tracked | Нормативные документы, ADR, история | Активные правила + архив решений |
| `.dwg-research/` | 1.0G | ignored | Cargo registry и release sidecar/probe | Release-бинарники используются тестами; debug удалён |
| `.dwg-samples/` | 20M | ignored | DWG/test fixtures | Нужны DWG-тестам; не удалять |
| `.git/` | 247M | — | История VCS | Источник истины |
| `.github/` | 72K | tracked | CI workflows | bench/code-quality/smoke |
| `.import_linter_cache/` | 120K | ignored | Кэш import-linter | Регенерируется |
| `.mypy_cache/` | 34M | ignored | Кэш mypy | Регенерируется |
| `__pycache__/` | 36K | ignored | Python bytecode | Регенерируется |
| `.pytest_cache/` | 156K | ignored | pytest cache | Регенерируется |
| `reports/` | 232M | mixed | Audit/design/evidence | Архивная и текущая evidence-ценность |
| `.ruff_cache/` | 108K | ignored | ruff cache | Регенерируется |
| `.rustup/` | 1.8G | ignored | Rust toolchain | Нужен cross-build; не удалять |
| `schemas/` | 24K | tracked | DWG scene JSON schema | Контракт sidecar/тестов |
| `scripts/` | 28K | tracked | P4/Caddy/preflight/rollback | Deploy-host scripts |
| `testdata/` | 2.4G | ignored | Корпус PDF/DWG/DOCX и test runs | Нужен тестам/бенчмаркам; не в git |
| `tests/` | 56M | tracked | pytest, smoke, JS, benchmarks | Активная проверка |
| `.toolchains/` | 1.3G | ignored | Zig/MinGW/linker | Нужен cross-build; не удалять |
| `tools/` | 9.7M | mixed | CLI, release, проверки, research | Часть runtime/ops, часть архив research |
| `utils/` | 16K | tracked | `excel2json.py` | Генерация reference data; dev/archive |
| `.venv/` | 712M | ignored | Python environment | Локальный runtime/tests |
| `.vscode/` | 40K | tracked | Tasks/launch/settings | Canonical dev commands |
| `.zig-cache/` | 53M | ignored | Zig cache | Нужен cross-build; не удалять |

## Root files

| Файл | Размер | Git | Назначение | Статус |
|---|---:|---|---|---|
| `AGENTS.md` | 20K | tracked | Инструкции агентам, команды, Aspect Agent Protocol | Активен |
| `.audit-config.json` | 12K | ignored | Локальный audit-config с `auth` | Секретный; не публиковать |
| `config.json` | 12K | ignored | Локальный runtime config | Активен локально; содержит секреты |
| `config.json.example` | 8K | tracked | Шаблон конфигурации | Активен |
| `.coverage` | 1.2M | ignored | Coverage data | Регенерируется |
| `.coveragerc` | 4K | tracked | Coverage config | Активен |
| `dds.code-workspace` | 4K | tracked | VS Code workspace | Dev |
| `DDS-Mekhanobr-Author-Supervision*.pdf/.pptx` | ~8.6M | ignored | Презентация/экспорт авторского надзора | Архивная ценность |
| `dds-startup-events.jsonl` | 3.1K | ignored | Runtime startup telemetry | Evidence; регенерируется |
| `dds-startup-status.json` | 261B | ignored | Startup status | Runtime evidence |
| `.gitignore` | 4K | tracked | Игнорируемые данные/секреты | Активен |
| `.importlinter` | 4K | tracked | Архитектурные контракты | Автогенерируется |
| `.pre-commit-config.yaml` | 16K | tracked | Pre-commit hooks | Активен |
| `pyproject.toml` | 12K | tracked | Project, pytest, ruff, mypy config | Активен |
| `RB_DocCard.xlsx` | 5.9M | ignored | Исходная Excel-выгрузка RB_DocCard | Archive/data source |
| `README.md` | 4K | tracked | Human README | Активен |
| `requirements.txt` | 8K | tracked | Runtime deps | Активен |
| `requirements-dev.txt` | 8K | tracked | Dev/test deps | Активен |
| `run.py` | 28K | tracked | Entrypoint/startup/recovery | Runtime |
| `dds_assets` | symlink | ignored | `assets/` | Runtime layout |
| `dds_tools` | symlink | ignored | `tools/` | Runtime layout |

## Detailed subdirectories

### `architecture/`

- `aspects.yaml` — 15 аспектов, ownership, entrypoints, invariants,
  tests, dependencies/influences.
- `behavior/*.yaml` — behavior contracts для backup/restore, startup,
  supervisor access, scan.
- `behavior/README.md` — схема контракта.
- `behavior/required.yaml` — обязательные контракты.

Это активный governance-слой, не runtime.

### `dds_core/`

- `domain/` — модели, Protocol-контракты, события, config, чистые
  helpers; не импортирует application/infrastructure.
- `application/` — сценарии search/scan/documents/dwg, maintenance,
  progress, backup-сервис.
- `infrastructure/` — SQLite, FTS5, PyMuPDF, backup/recovery,
  maintenance lock, repositories, event bus.
- `subprocess_tasks/` — изолированные worker-функции; импорт только
  composition root.

Активный runtime; менять через тесты/миграции.

### `dds_web/`

- `bootstrap/` — сборка компонентов, startup, supervisor, release,
  scan worker, config.
- `routers/` — system, search, documents, scan, database, auth, tags...
- `schemas/` — Pydantic API contracts.
- `static/css/js` — интерфейс, включая supervisor и bundled frontend.
- `templates/` — main, login, supervisor maintenance.

Активный runtime и UI.

### `tests/`

- `test_*.py` — unit/integration contracts.
- `smoke/` — Playwright/Chromium E2E.
- `benchmarks/` — performance checks.
- `dwg/` — real DWG/sidecar contracts.
- `js/` — Node contract tests.

Активная проверка; `testdata` и `.dwg-samples` — внешние fixtures.

### `tools/`

Категории:

- runtime/ops: `dds_release.py`, `dds_backup_job.py`, `dds_cutover.py`,
  `dds_soak.py`, `dds_hypercare.py`, `deploy_gate.py`, `dr_drill.py`;
- build: `build_frontend_bundle.py`, `build_*_index.py`,
  `generate_scene_contract.py`;
- quality: `check_checks`, `check_coverage_gate`, `check_quality_gates`,
  `check_aspects`, `check_behavior`, `agent_context`;
- DWG research: `dwg_*`, `render_*`, `table_*`, `font_*`,
  `prepare_pilot_batch.py`, `build_target_sample.py`;
- sidecar source: `tools/dwg_extract/` (Rust + release `.exe`);
- untracked research: 50 files (`eval_*`, `render_*`, `table_*`,
  `ole_dump`, `table_dump`, benchmarks) — активны только вручную,
  требуют triage/архивации.

### `docs/`

- normative: `architecture-rules.md`, `deployment.md`,
  `backup-restore-policy.md`, `security.md`, `release-archive-policy.md`,
  `aspect-analysis-method.md`, `aspect-agent-protocol.md`;
- ADR journal: `architecture-decisions/ADR-000..041`;
- reference data: `default_references.json`, `equipment-type-dictionary.json`;
- history/audit: architecture audits, plans, forensic reports.

Нормативные документы активны; исторические — архив.

### `reports/`

232M, 1 500 файлов. Содержит:

- текущий `independent-audit-2026-12-11`;
- architecture/design/UI/DWG/Office audits;
- acceptance/verification logs;
- screenshots, mockups, diagrams, research outputs;
- policy `README.md`, `archive/README.md`.

`reports/` — evidence, не runtime. Многие старые отчёты не перемещены
в `reports/archive/YYYY`; это архивная ценность и потенциальный шум.
`reports/cookies-*.txt` — игнорируемые локальные cookie-артефакты;
их следует удалить и не публиковать.

### `testdata/`

808 файлов, 2.4G:

- `target-sample-300/` — PDF/DWG/DOCX/XLSX/архивы для сканирования,
  DWG/Office/TQR;
- `sample300-run/`, `stage7-run/`, `stage7-red/` — результаты прогонов,
  кэши, backups, logs;
- используется тестами/бенчмарками/ручными target-проверками.

Не входит в git и release; хранить как test corpus или архивировать
по политике.

### `.dwg-research/`, `.dwg-samples/`

- `.dwg-research/target/release/` — `dds-dwg-extract` и `dds-dwg-probe`,
  используются тестами и schema generation;
- `.dwg-research/cargo/` — registry, нужен для сборки;
- `.dwg-samples/` — 40 DWG и исходники для corpus-тестов.

Не удалять без замены; release-бинарники — часть тестового контура.

### `dist/`

- `dds-1.4.15`, `dds-1.4.16` release/target zip + manifest/sha;
- `offline-native`, `offline-runtime` — wheels и install scripts для
  offline target.

Активен текущий `1.4.16`; старые версии — архив.

### `deploy/`, `scripts/p4/`, `schemas/`, `utils/`

- `deploy/` — systemd, nginx, Windows service/install/backup;
- `scripts/p4/` — P4 Caddy/preflight/rollback/verify (deploy host);
- `schemas/` — DWG scene JSON schema;
- `utils/excel2json.py` — генерация reference data.

Все — deployment/data tooling, не основной runtime.

### `.github/`, `.vscode/`

- CI workflows: code quality, smoke, benchmarks;
- VS Code tasks/launch/settings — canonical dev commands.

## Generated and regenerable

Не имеют архивной ценности, можно удалять в любой момент:

```text
.benchmarks/
__pycache__/
.pytest_cache/
.mypy_cache/
.ruff_cache/
.import_linter_cache/
.coverage
dds-startup-status.json
dds-startup-events.jsonl
```

Не удалять без отдельного решения:

```text
.venv/
.rustup/
.cargo-home/
.cargo-target/
.toolchains/
.zig-cache/
testdata/
.dwg-samples/
.dwg-research/target/release/
```

## Findings and risks

1. **Cleanup incident:** `.local-corpus/` был удалён как generated cache.
   По `.audit-config.json` там находился `dds_compact.db`; локальная
   audit-БД не восстановлена. `.audit-config.json` теперь ссылается на
   несуществующий путь. Нужно либо пересоздать корпус/БД, либо
   перенастроить audit-config.
2. **Main DB missing:** `config.json` указывает на
   `dds_base/dds_database.db`, но в `dds_base` только scan-events
   sidecar. Локальный runtime стартует с новой БД.
3. **Untracked project files:** 929 записей, в т.ч. 50 research-скриптов,
   415+ testdata, 266+ reports, 9 tests, 3 web, 1 core.
   Их нужно разделить на commit / archive / delete.
4. **Ignored files:** 5 595 записей, преимущественно reports/testdata
   и toolchains. Не все являются мусором.
5. **Secret hygiene:** `config.json`, `.audit-config.json`,
   `reports/cookies-*.txt` и старые logs не должны попадать в
   публичные артефакты.
6. **Report archive:** политика `reports/archive/YYYY` не применена;
   старые отчёты занимают 232M и могут ломать ссылки при перемещении.
7. **Old release artifacts:** в `dist` остаются 1.4.15; текущий 1.4.16.
8. **Root presentation files** (`DDS-Mekhanobr...`, `RB_DocCard.xlsx`)
   не в git; это архивные/исходные документы, не runtime.

## Current state after approved cleanup

```text
было:  ~60 ГБ
стало: ~16 ГБ
```

Удалены `.target-test`, `.target-deploy`, debug target, тяжёлые
research reports, кэши/coverage/логи. Toolchains, testdata,
`.dwg-samples`, `.dwg-research/target/release`, текущий release и
runtime-данные сохранены.
